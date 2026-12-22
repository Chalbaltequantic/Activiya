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
        }
        [$gstErrors, $gstNotes] = $this->gstinValidator()->check($bill, $invoice);
        $gstRequired = $this->gstValidationRequired();
        if ($gstRequired) {
            $errors = array_merge($errors, $gstErrors);
        } else {
            foreach ($gstErrors as $message) {
                $gstNotes[] = 'GSTIN warning: ' . $message;
            }
        }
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
        $mandatoryFields = ['invoice_number', 'po_number', 'lr_number', 'amount'];
        $gstConflicts = array_intersect($conflicts, ['vendor_gstin', 'customer_gstin']);
        if ($gstRequired) {
            $mandatoryFields = array_merge($mandatoryFields, ['vendor_gstin', 'customer_gstin']);
        } elseif ($gstConflicts) {
            $gstNotes[] = 'GSTIN warning: Conflicting invoice GSTIN extraction readings.';
        }
        if (array_intersect($conflicts, $mandatoryFields)) {
            $errors[] = 'Conflicting invoice extraction readings. Please verify the document.';
        }
        $fieldStatus = $data['field_validation']['status'] ?? null;
        // The Python engine still reports GSTIN presence. Only its exact GSTIN
        // failure may be downgraded; all other extraction failures remain blocking.
        if (!$gstRequired && $fieldStatus === 'invalid') {
            $reasons = $data['field_validation']['reasons'] ?? null;
            $gstReason = 'Vendor and customer GSTINs must both be readable on invoice.';
            if (is_array($reasons) && in_array($gstReason, $reasons, true)) {
                $gstNotes[] = 'GSTIN warning: ' . $gstReason;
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
                    $errors = array_merge($errors, $messages ?: ['Invoice extraction checks did not pass.']);
                }
            }
        }
        if ($fieldStatus !== 'valid' && $fieldStatus !== 'review_required' && !$errors) {
            $reasons = array_filter((array) ($data['field_validation']['reasons'] ?? []), 'is_string');
            $errors = $reasons ? array_values($reasons) : ['Invoice extraction checks did not pass.'];
        }
        $notes = array_values(array_unique($gstNotes));
        $stampStatus = $data['lr_stamp_status'] ?? 'unavailable';
        if ($stampStatus === 'candidate_detected') {
            $notes[] = 'LR stamp detected (visual candidate; authenticity not verified).';
        } elseif ($stampStatus === 'not_detected') {
            $notes[] = 'LR stamp not found/readable.';
        } else {
            $notes[] = 'LR stamp not found/readable; inspection unavailable or incomplete.';
        }
        $integrity = $data['signature_integrity'] ?? [];
        $signatureStatus = $integrity['status'] ?? 'unavailable';
        $certificateStatus = $integrity['certificate_trust'] ?? 'not_verified';
        $signature = $data['invoice_digital_signature'] ?? [];
        if (($signature['signature_present'] ?? false) !== true) {
            if (($signature['visible_signature_text'] ?? false) === true) {
                $signer = $this->value($signature['signer_name'] ?? null);
                $notes[] = 'Digital signature visible' . ($signer !== '' ? ': ' . $signer : '') .
                    '; certificate verification unavailable (no confirmed embedded signature).';
            } else {
                $notes[] = 'Digital signature not found or could not be confirmed on invoice.';
            }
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
