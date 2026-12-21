<?php

namespace App\Jobs;

use App\Models\Billdata;
use App\Models\FreightOcrBatch;
use App\Models\FreightOcrResult;
use App\Services\FreightOcrValidator;
use App\Services\FreightAgenticService;

use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Bus\Dispatchable;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;

class ProcessFreightOcr implements ShouldQueue
{
    use Dispatchable, InteractsWithQueue, Queueable, SerializesModels;

    // Maximum number of attempts if the job fails.
    public $tries = 3;

    // Maximum time allowed for one attempt (seconds).
    public $timeout = 600;

    public $failOnTimeout = true;

    // Wait 60 seconds before retrying a failed attempt.
    public $backoff = 60;

    // Store the OCR result ID.
    public $resultId;

    /**
     * Create the OCR job.
     */
    public function __construct(int $resultId)
    {
        $this->resultId = $resultId;

        // Use a separate queue for freight OCR jobs.
        $this->onConnection('freight_ocr');
        $this->onQueue('freight-ocr');
    }

    /**
     * Process and validate the uploaded freight invoice.
     */
    public function handle(FreightOcrValidator $validator, FreightAgenticService $agentic): void
    {
        // Step 1: Find the OCR result.
        $result = FreightOcrResult::findOrFail($this->resultId);

        // Do not process an invoice that is already verified.
        if (
            $result->status == 'valid' ||
            $result->status == 'invalid' ||
            $result->status == 'review_required' ||
            $result->status == 'failed'
        ) {
            return;
        }

        // Mark the invoice as being processed.
        $result->update([
            'status' => 'processing'
        ]);

        // Step 2: Find the related freight bill.
        $bill = Billdata::findOrFail($result->billdata_id);

        // Do not process submitted or returned freight bills.
        if ($bill->submit || $bill->f_return) {

            $message = 'Freight bill is already submitted or returned.';

            $this->saveResult($result->id, 'invalid', [$message]);

            return;
        }

        // Step 4: Find the uploaded invoice file.
        $invoicePath = $agentic->invoicePath($bill->freight_invoice_file);

        if (!$invoicePath) {

            $message = 'Invoice file is missing or cannot be accessed.';

            $this->saveResult($result->id, 'invalid', [$message]);

            return;
        }

        // Step 5: Validate the file and required database values.
        if (strtolower(pathinfo($invoicePath, PATHINFO_EXTENSION)) !== 'pdf' ||
            filesize($invoicePath) > 20 * 1024 * 1024) {
            $this->saveResult($result->id, 'invalid', ['Invoice must be a PDF document of up to 20 MB.']);
            return;
        }
        foreach (['invoice_number', 'po_number', 'lr_number', 'freight_amount'] as $field) {
            if ($agentic->expected($bill)[$field] === '') {
                $this->saveResult($result->id, 'invalid', ['Required database invoice field missing: ' . ($field === 'freight_amount' ? 'a_amount (taxable freight amount)' : $field) . '.']);
                return;
            }
        }
        $fileHash = hash_file('sha256', $invoicePath);
        if (!$fileHash) {
            $this->saveResult($result->id, 'invalid', ['Unable to read the uploaded invoice file.']);
            return;
        }
        $fingerprint = $agentic->fingerprint($bill, $fileHash);

        // Step 7: Send the document once to the local V3.0.2 assessment API.
        $extractedData = $agentic->request($bill, $invoicePath);
        if (!empty($extractedData['document_error'])) {
            $this->saveResult($result->id, 'invalid', ['Invoice document is unsupported or could not be read by the OCR service.']);
            return;
        }
        if (!hash_equals($fileHash, (string) ($extractedData['source_pdf_sha256'] ?? ''))) {
            $this->saveResult($result->id, 'invalid', ['Invoice file changed while being sent for OCR. Please validate again.']);
            return;
        }
        $agentic->saveEvidence($result->id, $extractedData);
        $extractedData['validation_engine'] = FreightAgenticService::ENGINE;
        $extractedData['input_fingerprint'] = $fingerprint;

        // Step 9: Validate extracted invoice details.
        // The validator compares extracted data with freight bill data.
        list($status, $reasons) = $validator->check(
            $bill,
            $extractedData
        );

        // Only a positive validator result may pass.
        $status = in_array($status, ['valid', 'review_required'], true) ? $status : 'invalid';

        // Save the OCR result and freight validation audit together.
        $this->saveResult($result->id, $status, $reasons, $extractedData, $bill);
    }

    private function saveResult(int $resultId, string $status, array $reasons, ?array $extracted = null, ?Billdata $snapshot = null): void
    {
        DB::transaction(function () use ($resultId, $status, $reasons, $extracted, $snapshot) {
            // Match the bill-first lock order used when starting or submitting a batch.
            $record = FreightOcrResult::find($resultId);
            if (!$record) {
                return;
            }
            $bill = Billdata::whereKey($record->billdata_id)->lockForUpdate()->first();
            $result = FreightOcrResult::whereKey($resultId)->lockForUpdate()->first();
            if (!$result || !in_array($result->status, ['queued', 'processing'], true)) {
                return;
            }
            $batch = FreightOcrBatch::findOrFail($result->batch_id);
            if ($bill && $snapshot && $extracted) {
                $agentic = app(FreightAgenticService::class);
                $path = $agentic->invoicePath($bill->freight_invoice_file);
                $hash = $path ? hash_file('sha256', $path) : false;
                if (!$hash || !hash_equals((string) ($extracted['input_fingerprint'] ?? ''), $agentic->fingerprint($bill, $hash))) {
                    $status = 'invalid';
                    $reasons = ['Freight invoice details changed during OCR validation. Please validate again.'];
                }
            }
            if (!$bill || $bill->submit || $bill->f_return) {
                $status = 'invalid';
                $reasons = ['Freight bill is missing, already submitted or returned.'];
            }
            $remarks = implode('; ', $reasons);
            $result->update([
                'status' => $status,
                'reasons' => $reasons,
                'remarks' => $remarks,
                'extracted' => $extracted
            ]);
            if (!FreightOcrResult::where('batch_id', $batch->id)->whereIn('status', ['queued', 'processing'])->exists()) {
                $batch->update(['status' => 'completed']);
            }
            if (!$bill || $bill->submit || $bill->f_return) {
                return;
            }
            // Older OCR batches must not overwrite newer validation audit data.
            if (FreightOcrResult::where('billdata_id', $bill->id)->where('id', '>', $result->id)->exists()) {
                return;
            }
            if ($bill->validated_at && $batch->created_at &&
                \Illuminate\Support\Carbon::parse($bill->validated_at)->gt($batch->created_at)) {
                return;
            }
            $bill->validated_at = now();
            $bill->validated_by = $batch->created_by;
            $bill->validation_remark = $remarks;
            $bill->save();
        });
    }

    /**
     * Handle a job that has failed after all retry attempts.
     */
    public function failed(\Throwable $exception): void
    {
        // Record the actual error in Laravel logs.
        Log::error('Freight OCR processing failed', [
            'result_id' => $this->resultId,
            'error'     => get_class($exception)
        ]);

        $this->saveResult($this->resultId, 'failed', [
            'Invoice verification failed. Please retry.'
        ]);
    }
}
