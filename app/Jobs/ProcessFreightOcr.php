<?php

namespace App\Jobs;

use App\Models\Billdata;
use App\Models\FreightOcrBatch;
use App\Models\FreightOcrResult;
use App\Services\FreightOcrValidator;

use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Bus\Dispatchable;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Log;

class ProcessFreightOcr implements ShouldQueue
{
    use Dispatchable, InteractsWithQueue, Queueable, SerializesModels;

    // Maximum number of attempts if the job fails.
    public $tries = 3;

    // Maximum time allowed for one attempt (seconds).
    public $timeout = 180;

    // Wait 15 seconds before retrying a failed attempt.
    public $backoff = 15;

    // Store the OCR result ID.
    public $resultId;

    /**
     * Create the OCR job.
     */
    public function __construct(int $resultId)
    {
        $this->resultId = $resultId;

        // Use a separate queue for freight OCR jobs.
        $this->onQueue('freight-ocr');
    }

    /**
     * Process and validate the uploaded freight invoice.
     */
    public function handle(FreightOcrValidator $validator): void
    {
        // Step 1: Find the OCR result.
        $result = FreightOcrResult::findOrFail($this->resultId);

        // Do not process an invoice that is already verified.
        if (
            $result->status == 'valid' ||
            $result->status == 'invalid' ||
            $result->status == 'review_required'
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
        $invoicePath = $this->resolveFile($bill->freight_invoice_file);

        if (!$invoicePath) {

            $message = 'Invoice file is missing or cannot be accessed.';

            $this->saveResult($result->id, 'invalid', [$message]);

            return;
        }

        // Step 5: Get OCR API configuration.
        $apiUrl = config('services.freight_ocr.url');
        $apiKey = config('services.freight_ocr.api_key');

        if (empty($apiUrl) || empty($apiKey)) {
            throw new \RuntimeException(
                'Freight OCR service is not configured.'
            );
        }

        // Prepare OCR API endpoint.
        $apiUrl = rtrim($apiUrl, '/') . '/api/freight/extract';

        // Step 6: Open the invoice document.
        $invoiceFile = fopen($invoicePath, 'rb');

        if ($invoiceFile === false) {
            throw new \RuntimeException(
                'Unable to open the uploaded invoice file.'
            );
        }

        // Step 7: Send the invoice document to OCR API.
        try {

            $response = Http::withHeaders([
                'X-API-Key' => $apiKey
            ])
            ->timeout(150)
            ->connectTimeout(10)
            ->attach(
                'invoice',
                $invoiceFile,
                basename($invoicePath)
            )
            ->post($apiUrl);

        } finally {

            // Always close the file after sending the request.
            fclose($invoiceFile);
        }

        // Step 8: Check OCR API response.
        if (!$response->successful()) {

            throw new \RuntimeException(
                'OCR API request failed. HTTP status: ' .
                $response->status()
            );
        }

        // Convert the OCR response into an array.
        $extractedData = $response->json();

        if (!is_array($extractedData)) {
            throw new \RuntimeException(
                'Invalid response received from OCR service.'
            );
        }

        // Step 9: Validate extracted invoice details.
        // The validator compares extracted data with freight bill data.
        list($status, $reasons) = $validator->check(
            $bill,
            $extractedData
        );

        // Only a positive validator result may pass.
        $status = $status === 'valid' ? 'valid' : 'invalid';

        // Save the OCR result and freight validation audit together.
        $this->saveResult($result->id, $status, $reasons, $extractedData, $bill);
    }

    private function saveResult(int $resultId, string $status, array $reasons, ?array $extracted = null, ?Billdata $snapshot = null): void
    {
        DB::transaction(function () use ($resultId, $status, $reasons, $extracted, $snapshot) {
            $result = FreightOcrResult::whereKey($resultId)->lockForUpdate()->first();
            if (!$result || !in_array($result->status, ['queued', 'processing'], true)) {
                return;
            }
            $bill = Billdata::whereKey($result->billdata_id)->lockForUpdate()->first();
            $batch = FreightOcrBatch::findOrFail($result->batch_id);
            $remarks = implode('; ', $reasons);
            $result->update([
                'status' => $status,
                'reasons' => $reasons,
                'remarks' => $remarks,
                'extracted' => $extracted
            ]);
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
            if ($snapshot) {
                foreach (['freight_invoice_file', 'freight_invoice_no', 'freight_amount', 'ref2', 'lr_no'] as $field) {
                    if ((string) $bill->$field !== (string) $snapshot->$field) {
                        $message = 'Freight invoice details changed during OCR validation. Please validate again.';
                        $result->update(['status' => 'invalid', 'remarks' => $message, 'reasons' => [$message]]);
                        return;
                    }
                }
            }
            $bill->validated_at = now();
            $bill->validated_by = $batch->created_by;
            $bill->validation_remark = $remarks;
            $bill->save();
        });
    }

    /**
     * Find the uploaded invoice file.
     *
     * Invoice documents are stored inside:
     * public/uploads/invoice/
     */
    private function resolveFile($filename): ?string
    {
        // Return if the invoice filename is empty.
        if (empty($filename)) {
            return null;
        }

        // Convert Windows-style paths into normal paths.
        $relativePath = str_replace('\\', '/', $filename);

        // Remove any slash at the beginning.
        $relativePath = ltrim($relativePath, '/');

        // Prevent access to files outside the invoice folder.
        if (str_contains($relativePath, '..')) {
            return null;
        }

        // Only allow files from the invoice upload folder.
        if (!str_starts_with($relativePath, 'uploads/invoice/')) {
            return null;
        }

        // Build the complete file path.
        $fullPath = public_path($relativePath);

        // Check whether the file exists.
        if (!is_file($fullPath)) {
            return null;
        }

        // Check whether the file is readable.
        if (!is_readable($fullPath)) {
            return null;
        }

        return $fullPath;
    }

    /**
     * Handle a job that has failed after all retry attempts.
     */
    public function failed(\Throwable $exception): void
    {
        // Record the actual error in Laravel logs.
        Log::error('Freight OCR processing failed', [
            'result_id' => $this->resultId,
            'error'     => $exception->getMessage()
        ]);

        $this->saveResult($this->resultId, 'failed', [
            'Invoice verification failed. Please retry.'
        ]);
    }
}
