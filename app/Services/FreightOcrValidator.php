<?php
namespace App\Services;

use App\Models\Billdata;

class FreightOcrValidator
{
    private function value($value): string
    {
        return is_scalar($value) ? trim((string) $value) : '';
    }

    private function amount($value): ?string
    {
        $value = str_replace(',', '', $this->value($value));
        if (!preg_match('/^([0-9]+)(?:\.([0-9]{1,2})0*)?$/D', $value, $parts)) {
            return null;
        }
        return (ltrim($parts[1], '0') ?: '0') . '.' . str_pad($parts[2] ?? '', 2, '0');
    }

	public function duplicate($entry): ?string
	{
		$vendorCode = trim((string) $entry->vendor_code);
		$invoiceNo = trim((string) $entry->freight_invoice_no);

		if ($vendorCode === '' || $invoiceNo === '') {
			return null;
		}

		$duplicate = \Illuminate\Support\Facades\DB::table('bill_data_upload')
			->where('vendor_code', $vendorCode)
			->where('freight_invoice_no', $invoiceNo)
			->where('id', '!=', $entry->id)
			->first();

		if (!$duplicate) {
			return null;
		}

		return "Duplicate invoice {$invoiceNo} already exists for vendor {$vendorCode} under Bill ID {$duplicate->id}.";
	}

    public function check(Billdata $bill, array $data): array
    {
        $errors = [];
        $invoice = is_array($data['invoice'] ?? null) ? $data['invoice'] : [];
        if (empty($data['success'])) {
            $errors[] = 'Unable to read the uploaded invoice document.';
        }
        $duplicate = $this->duplicate($bill);
        if ($duplicate) {
            $errors[] = $duplicate;
        }
        $checks = [
            ['Invoice No.', $bill->freight_invoice_no, $invoice['invoice_number'] ?? null],
            ['Freight PO', $bill->ref2, $invoice['po_number'] ?? null],
            ['LR No.', $bill->lr_no, $invoice['lr_number'] ?? null],
        ];
        foreach ($checks as [$label, $expected, $actual]) {
            $expected = $this->value($expected);
            $actual = $this->value($actual);
            if ($expected === '') {
                $errors[] = "$label missing in database.";
            } elseif ($actual === '') {
                $errors[] = "$label not found on invoice.";
            } elseif ($expected !== $actual) {
                $errors[] = "$label mismatch: Expected $expected, Found $actual.";
            }
        }
        $expectedAmount = $this->amount($bill->freight_amount);
        $actualAmount = $this->amount($invoice['amount'] ?? null);
        if ($expectedAmount === null) {
            $errors[] = 'Freight amount missing or invalid in database.';
        } elseif ($actualAmount === null) {
            $errors[] = 'Invoice amount not found or unreadable.';
        } elseif ($expectedAmount !== $actualAmount) {
            $errors[] = "Amount mismatch: Expected $expectedAmount, Found $actualAmount.";
        }
        $billAmount = $this->amount($bill->a_amount);
        if ($billAmount !== null && $expectedAmount !== null && $billAmount !== $expectedAmount) {
            $errors[] = 'Freight amount does not match bill amount.';
        }
        $gstins = is_array($invoice['gstins_found'] ?? null) ? $invoice['gstins_found'] : [];
        $gstins[] = $invoice['vendor_gstin'] ?? null;
        $gstins[] = $invoice['customer_gstin'] ?? null;
        $hasGstin = false;
        foreach ($gstins as $gstin) {
            if (preg_match('/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/D', strtoupper($this->value($gstin)))) {
                $hasGstin = true;
                break;
            }
        }
        if (!$hasGstin) {
            $errors[] = 'GST number not found or unreadable on invoice.';
        }
        if (($data['invoice_digital_signature']['signature_present'] ?? false) !== true) {
            $errors[] = 'Signature not found or could not be confirmed on invoice.';
        }
        return [$errors ? 'invalid' : 'valid', $errors ?: ['All mandatory automated checks passed']];
    }
}
