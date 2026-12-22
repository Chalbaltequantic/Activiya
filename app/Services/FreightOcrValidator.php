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

    protected function gstValidationRequired(): bool
    {
        return config('freight_agentic.gst_validation_required', true) !== false;
    }

    private function remarks(array $messages): array
    {
        return array_values(array_unique(array_map(static function ($message) {
            return rtrim(trim($message), '.; ');
        }, $messages)));
    }

    public function check(Billdata $bill, array $data): array
    {
        $errors = [];
        $invoice = is_array($data['invoice'] ?? null) ? $data['invoice'] : [];
        if (($data['success'] ?? false) !== true) {
            $errors[] = 'Invoice unreadable';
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
            $errors[] = 'Taxable amount missing/invalid in database';
        } elseif ($actualAmount === null || !in_array($invoice['amount_basis'] ?? null, $amountBases, true)) {
            $errors[] = 'Taxable amount unreadable/unconfirmed';
        } elseif ($expectedAmount !== $actualAmount) {
            $errors[] = "Taxable amount mismatch: Expected $expectedAmount, Found $actualAmount.";
        }
        [$gstErrors, $gstNotes] = $this->gstinValidator()->check($bill, $invoice);
        $gstRequired = $this->gstValidationRequired();
        if ($gstRequired) {
            $errors = array_merge($errors, $gstErrors);
        } else {
            foreach ($gstErrors as $message) {
                $gstNotes[] = 'Warning: ' . $message;
            }
        }
        $lrCopyNo = $this->value($data['lr']['lr_number'] ?? null);
        $expectedLrNo = $this->value($bill->lr_no);
        $lrCopyError = 'LR No. match unconfirmed on LR copy';
        if (($data['lr_number_match']['exact_match'] ?? false) !== true || $lrCopyNo !== $expectedLrNo) {
            if ($expectedLrNo === '') {
                $lrCopyError = 'LR No. missing in database';
            } elseif ($lrCopyNo === '') {
                $lrCopyError = 'LR No. unreadable on LR copy';
            } elseif ($lrCopyNo !== $expectedLrNo) {
                $lrCopyError = "LR No. mismatch on LR copy: Expected $expectedLrNo, Found $lrCopyNo";
            }
            $errors[] = $lrCopyError;
        }
        // Preserve the existing FTL ADHOC approval-file requirement in AI mode too.
        if (strtolower(trim((string) $bill->custom)) === 'ftl' &&
            $bill->freight_type === 'ADHOC' && empty($bill->approval_file)) {
            $errors[] = 'FTL ADHOC approval missing';
        }
        $conflicts = is_array($invoice['conflicting_fields'] ?? null) ? $invoice['conflicting_fields'] : [];
        $mandatoryFields = ['invoice_number', 'po_number', 'lr_number', 'amount'];
        $gstConflicts = array_intersect($conflicts, ['vendor_gstin', 'customer_gstin']);
        if ($gstRequired) {
            $mandatoryFields = array_merge($mandatoryFields, ['vendor_gstin', 'customer_gstin']);
        } elseif ($gstConflicts) {
            $gstNotes[] = 'Warning: Conflicting invoice GSTINs';
        }
        if (array_intersect($conflicts, $mandatoryFields)) {
            $errors[] = 'Conflicting invoice readings';
        }
        $fieldStatus = $data['field_validation']['status'] ?? null;
        // The Python engine still reports GSTIN presence. Only its exact GSTIN
        // failure may be downgraded; all other extraction failures remain blocking.
        if (!$gstRequired && $fieldStatus === 'invalid') {
            $reasons = $data['field_validation']['reasons'] ?? null;
            $gstReason = 'Vendor and customer GSTINs must both be readable on invoice.';
            if (is_array($reasons) && in_array($gstReason, $reasons, true)) {
                $gstNotes[] = 'Warning: One or both GSTINs unreadable';
                $remaining = array_values(array_filter($reasons, static function ($reason) use ($gstReason) {
                    return $reason !== $gstReason;
                }));
                if (!$remaining) {
                    $fieldStatus = !empty($data['lr']['delivery_exception_candidates']) ? 'review_required' : 'valid';
                } else {
                    // Do not allow an unknown, empty or malformed reason to pass.
                    $messages = array_filter($remaining, static function ($reason) {
                        return is_string($reason) && trim($reason) !== '';
                    });
                    $errors = array_merge($errors, $messages ?: ['Invoice extraction not confirmed']);
                }
            }
        }
        if ($fieldStatus !== 'valid' && $fieldStatus !== 'review_required' && !$errors) {
            $reasons = array_filter((array) ($data['field_validation']['reasons'] ?? []), 'is_string');
            $errors = $reasons ? array_values($reasons) : ['Invoice extraction not confirmed'];
        }
        $notes = array_values(array_unique($gstNotes));
        $stampStatus = $data['lr_stamp_status'] ?? 'unavailable';
        if ($stampStatus === 'candidate_detected') {
            $notes[] = 'Possible LR stamp detected';
        } elseif ($stampStatus === 'not_detected') {
            $notes[] = 'LR stamp not detected';
        } else {
            $notes[] = 'LR stamp check unavailable';
        }
        $integrity = $data['signature_integrity'] ?? [];
        $signatureStatus = $integrity['status'] ?? 'unavailable';
        $certificateStatus = $integrity['certificate_trust'] ?? 'not_verified';
        $signature = $data['invoice_digital_signature'] ?? [];
        if (($signature['signature_present'] ?? false) !== true) {
            if (($signature['visible_signature_text'] ?? false) === true) {
                $signer = $this->value($signature['signer_name'] ?? null);
                $notes[] = 'Signature visible' . ($signer !== '' ? ': ' . $signer : '') .
                    ' (certificate unverified)';
            } else {
                $notes[] = 'Signature not confirmed';
            }
        } elseif ($signatureStatus === 'integrity_failed') {
            $notes[] = 'Signature invalid (PDF integrity failed)';
        } elseif ($certificateStatus === 'invalid') {
            $notes[] = 'Signature certificate invalid';
        } elseif ($certificateStatus === 'untrusted') {
            $notes[] = 'Signature certificate untrusted';
        } elseif ($signatureStatus === 'integrity_valid' && $certificateStatus === 'locally_trusted') {
            $notes[] = 'Signature valid locally (revocation unchecked)';
        } elseif ($signatureStatus === 'integrity_valid') {
            $notes[] = 'Signature valid (certificate unverified)';
        } else {
            $notes[] = 'Signature present (unverified)';
        }
        if ($errors) {
            // Python may report the same LR failure alongside other errors.
            $errors = array_map(static function ($message) use ($lrCopyError) {
                return $message === 'Independent scanned LR number not read or does not exactly match.'
                    ? $lrCopyError : $message;
            }, $errors);
            return ['invalid', $this->remarks(array_merge($errors, $notes))];
        }
        if ($fieldStatus === 'review_required') {
            return ['review_required', $this->remarks(array_merge(['Delivery discrepancy: manual review'], $notes))];
        }
        return ['valid', $this->remarks(array_merge(['Mandatory checks passed'], $notes))];
    }
}
