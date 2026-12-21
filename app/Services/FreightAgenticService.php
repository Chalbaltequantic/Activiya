<?php
namespace App\Services;

use App\Models\Billdata;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Storage;

class FreightAgenticService
{
    public const ENGINE = 'activiya-agentic-v3.0.5';

    public function expected(Billdata $bill): array
    {
        return [
            'invoice_number' => trim((string) $bill->freight_invoice_no),
            'po_number' => trim((string) $bill->ref2),
            'lr_number' => trim((string) $bill->lr_no),
            // Keep the API key unchanged; the approved pre-GST amount is a_amount.
            'freight_amount' => trim((string) $bill->a_amount),
            'vendor_code' => trim((string) $bill->vendor_code),
            'site_code' => trim((string) $bill->consignee_code),
        ];
    }

    public function invoicePath($filename): ?string
    {
        $relativePath = ltrim(str_replace('\\', '/', (string) $filename), '/');
        if (!str_starts_with($relativePath, 'uploads/invoice/') || str_contains($relativePath, '..')) {
            return null;
        }
        $root = realpath(public_path('uploads/invoice'));
        $path = realpath(public_path($relativePath));
        if (!$root || !$path || !str_starts_with($path, $root . DIRECTORY_SEPARATOR)) {
            return null;
        }
        return is_file($path) && is_readable($path) ? $path : null;
    }

    public function fingerprint(Billdata $bill, string $fileHash): string
    {
        return hash('sha256', json_encode([
            $this->expected($bill), (string) $bill->freight_invoice_file,
            (string) $bill->freight_amount, (string) $bill->freight_invoice_date,
            (string) $bill->custom, (string) $bill->freight_type,
            (string) $bill->approval_file, $fileHash
        ], JSON_THROW_ON_ERROR));
    }

    public function request(Billdata $bill, string $path): array
    {
        $url = rtrim((string) config('freight_agentic.url'), '/');
        $key = (string) config('freight_agentic.key');
        if (!in_array($url, ['http://127.0.0.1:5003', 'http://localhost:5003'], true) || $key === '') {
            throw new \RuntimeException('Local freight OCR service is not configured.');
        }

        $file = fopen($path, 'rb');
        if ($file === false) {
            throw new \RuntimeException('Unable to open the uploaded invoice file.');
        }

        try {
            $response = Http::withHeaders(['X-API-Key' => $key])
                ->withOptions(['allow_redirects' => false])
                ->connectTimeout(10)
                ->timeout(540)
                ->attach('invoice', $file, basename($path))
                ->post($url . '/api/agentic-freight/assess', [
                    'expected' => json_encode($this->expected($bill), JSON_THROW_ON_ERROR)
                ]);
        } finally {
            fclose($file);
        }

        // Distinguish document rejection from service/model/configuration errors.
        $detail = $response->json('detail');
        if (in_array($response->status(), [413, 415], true) ||
            ($response->status() === 422 && is_string($detail) &&
                (str_contains($detail, 'Password-protected PDF') ||
                 str_starts_with($detail, 'PDF must contain') ||
                 str_starts_with($detail, 'Only PDF documents')))) {
            return ['document_error' => true];
        }
        if (!$response->successful()) {
            \Illuminate\Support\Facades\Log::warning('Local freight OCR API request failed', ['http_status' => $response->status()]);
            throw new \RuntimeException('OCR API request failed. HTTP status: ' . $response->status());
        }

        $data = $response->json();
        if (!is_array($data) || ($data['engine'] ?? null) !== 'agentic-v3.0.5' ||
            !is_array($data['field_validation'] ?? null) || !is_array($data['evidence'] ?? null)) {
            throw new \RuntimeException('Unexpected response from the local freight OCR service.');
        }
        return $data;
    }

    public function saveEvidence(int $resultId, array &$data): void
    {
        $encoded = $data['evidence_archive_base64'] ?? null;
        unset($data['evidence_archive_base64']);
        $bytes = is_string($encoded) && strlen($encoded) <= 5 * 1024 * 1024
            ? base64_decode($encoded, true) : false;
        if ($bytes === false || strlen($bytes) > 3 * 1024 * 1024 ||
            !str_starts_with($bytes, "PK\x03\x04") ||
            !hash_equals(hash('sha256', $bytes), (string) ($data['evidence_archive_sha256'] ?? ''))) {
            throw new \RuntimeException('OCR evidence archive is missing or damaged.');
        }
        // Private Laravel storage only; never publish unverified client documents.
        $path = "private/freight-ocr/{$resultId}/evidence.zip";
        if (!Storage::disk('local')->put($path, $bytes)) {
            throw new \RuntimeException('Unable to save private OCR evidence.');
        }
        $data['evidence_path'] = $path;
    }

    public function verifySubmission(Billdata $bill, $result): void
    {
        $data = $result->extracted;
        if (!is_array($data) || ($data['validation_engine'] ?? null) !== self::ENGINE) {
            throw new \RuntimeException('Please run the current AI validation again for LR No. ' . $bill->lr_no);
        }
        $path = $this->invoicePath($bill->freight_invoice_file);
        $fileHash = $path ? hash_file('sha256', $path) : false;
        if (!$fileHash || !hash_equals((string) ($data['input_fingerprint'] ?? ''), $this->fingerprint($bill, $fileHash)) ||
            !hash_equals((string) ($data['source_pdf_sha256'] ?? ''), $fileHash)) {
            throw new \RuntimeException('Invoice file or freight details changed. Please run AI validation again for LR No. ' . $bill->lr_no);
        }
        [$status, $reasons] = app(FreightOcrValidator::class)->check($bill, $data);
        if ($status !== 'valid') {
            throw new \RuntimeException('Cannot submit LR No. ' . $bill->lr_no . '. ' . implode('; ', $reasons));
        }
    }
}
