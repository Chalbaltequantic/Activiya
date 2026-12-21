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

    protected function gstinValidator(): FreightGstinValidator
    {
        return new FreightGstinValidator();
    }

    public function check(Billdata $bill, array $data): array
    {
        $errors = [];
        $invoice = is_array($data['invoice'] ?? null) ? $data['invoice'] : [];
        if (($data['success'] ?? false) !== true) {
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
        // Compare the approved pre-GST amount only, never the invoice grand total.
        $expectedAmount = $this->amount($bill->a_amount);
        $actualAmount = $this->amount($invoice['amount'] ?? null);
        $amountBases = [
            'taxable_value', 'labelled_freight_or_taxable_value', 'spatial_taxable_value',
            'freight_subtotal_tax_reconciliation', 'rcm_freight_column_and_total',
            'rcm_native_charge_table_reconciliation', 'rcm_native_single_freight_row_reconciliation',
            'rcm_scanned_ruled_row_reconciliation',
        ];
        if ($expectedAmount === null) {
            $errors[] = 'Approved taxable freight amount (a_amount) missing or invalid in database.';
        } elseif ($actualAmount === null || !in_array($invoice['amount_basis'] ?? null, $amountBases, true)) {
            $errors[] = 'Taxable freight amount not found or unreadable; grand total is not substituted.';
        } elseif ($expectedAmount !== $actualAmount) {
            $errors[] = "Taxable amount mismatch: Expected $expectedAmount, Found $actualAmount.";
        } else {
            $amountMatched = "Taxable amount matched: Database $expectedAmount, Invoice $actualAmount.";
        }
        [$gstErrors, $gstNotes] = $this->gstinValidator()->check($bill, $invoice);
        $errors = array_merge($errors, $gstErrors);
        if (($data['lr_number_match']['exact_match'] ?? false) !== true ||
            $this->value($data['lr']['lr_number'] ?? null) !== $this->value($bill->lr_no)) {
            $errors[] = 'Independent scanned LR number not readable or does not exactly match.';
        }
        // Preserve the existing FTL ADHOC approval-file requirement in AI mode too.
        if (strtolower(trim((string) $bill->custom)) === 'ftl' &&
            $bill->freight_type === 'ADHOC' && empty($bill->approval_file)) {
            $errors[] = 'Approval document is mandatory for FTL ADHOC freight.';
        }
        $conflicts = is_array($invoice['conflicting_fields'] ?? null) ? $invoice['conflicting_fields'] : [];
        if (array_intersect($conflicts, ['invoice_number', 'po_number', 'lr_number', 'amount', 'vendor_gstin', 'customer_gstin'])) {
            $errors[] = 'Conflicting invoice extraction readings. Please verify the document.';
        }
        $fieldStatus = $data['field_validation']['status'] ?? null;
        if ($fieldStatus !== 'valid' && $fieldStatus !== 'review_required' && !$errors) {
            $reasons = array_filter((array) ($data['field_validation']['reasons'] ?? []), 'is_string');
            $errors = $reasons ? array_values($reasons) : ['Invoice extraction checks did not pass.'];
        }
        $notes = $gstNotes;
        if (isset($amountMatched) && !in_array('amount', $conflicts, true)) {
            $notes[] = $amountMatched;
        }
        $stampStatus = $data['lr_stamp_status'] ?? 'unavailable';
        if ($stampStatus === 'candidate_detected') {
            $notes[] = 'LR stamp candidate detected; stamp not authenticated.';
        } elseif ($stampStatus === 'not_detected') {
            $notes[] = 'LR stamp not found/readable.';
        } else {
            $notes[] = 'LR stamp not found/readable; inspection unavailable or incomplete.';
        }
        $integrity = $data['signature_integrity'] ?? [];
        $signatureStatus = $integrity['status'] ?? 'unavailable';
        $certificateStatus = $integrity['certificate_trust'] ?? 'not_verified';
        if (($data['invoice_digital_signature']['signature_present'] ?? false) !== true) {
            $notes[] = 'Digital signature not found or could not be confirmed on invoice.';
        } elseif ($signatureStatus === 'integrity_failed') {
            $notes[] = 'Digital signature invalid: PDF integrity verification failed.';
        } elseif ($certificateStatus === 'invalid') {
            $notes[] = 'Digital signature certificate invalid.';
        } elseif ($certificateStatus === 'untrusted') {
            $notes[] = 'Digital signature certificate not trusted by local trust store.';
        } elseif ($signatureStatus === 'integrity_valid' && $certificateStatus === 'locally_trusted') {
            $notes[] = 'Digital signature integrity valid; certificate trusted locally. Online revocation not checked.';
        } elseif ($signatureStatus === 'integrity_valid') {
            $notes[] = 'Digital signature integrity valid; certificate trust not verified.';
        } else {
            $notes[] = 'Digital signature present; certificate validity not verified.';
        }
        if ($errors) {
            return ['invalid', array_merge(array_unique($errors), $notes)];
        }
        if ($fieldStatus === 'review_required') {
            return ['review_required', array_merge(['Possible delivery discrepancy; manual review required.'], $notes)];
        }
        return ['valid', array_merge(['All mandatory automated checks passed'], $notes)];
    }
}
