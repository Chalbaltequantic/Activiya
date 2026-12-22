<?php
// Standalone decision tests: run with PHP CLI; no Laravel database needed.
namespace App\Models {
    class Billdata
    {
        public $freight_invoice_no = 'INV-001';
        public $ref2 = '00012345';
        public $lr_no = '0012345';
        public $freight_amount = '13954.00';
        public $a_amount = '13954.00';
        public function getAttributes(): array
        {
            return get_object_vars($this);
        }
        public $custom = 'FTL';
        public $freight_type = 'RC';
        public $vendor_code = 'ABC';
        public $consignee_code = 'SITE';
        public $freight_invoice_file = 'uploads/invoice/sample.pdf';
        public $freight_invoice_date = '2026-11-19';
        public $approval_file = null;
    }
}
namespace {
    require __DIR__ . '/../app/Services/FreightGstinValidator.php';
    require __DIR__ . '/../app/Services/FreightOcrValidator.php';
    require __DIR__ . '/../app/Services/FreightAgenticService.php';
    use App\Models\Billdata;
    use App\Services\FreightOcrValidator;
    use App\Services\FreightGstinValidator;
    use App\Services\FreightAgenticService;

    $master = new class extends FreightGstinValidator {
        public $vendorRows;
        public $siteRows;
        protected function vendors(string $code): array
        {
            return $this->vendorRows;
        }
        protected function sites(string $gstin): array
        {
            return $this->siteRows[$gstin] ?? [];
        }
    };
    $master->vendorRows = [(object) ['vendor_name' => 'Test Vendor', 'gstin_number' => '09ABCDE1234F1Z5']];
    $master->siteRows = ['07ABCDE1234F1Z6' => [(object) ['plant_site_name' => 'Test Bill-to Site', 'plant_site_code' => 'ANOTHER',
        'gstin_number' => '07ABCDE1234F1Z6']]];
    $validator = new class extends FreightOcrValidator {
        public $master;
        public $gstRequired = true;
        protected function gstValidationRequired(): bool
        {
            return $this->gstRequired;
        }
        protected function gstinValidator(): FreightGstinValidator
        {
            return $this->master;
        }
        public $duplicateMessage = null;
        public function duplicate($entry): ?string
        {
            return $this->duplicateMessage;
        }
    };
    $validator->master = $master;
    $bill = new Billdata();
    $data = [
        'success' => true,
        'invoice' => [
            'invoice_number' => 'INV-001', 'po_number' => '00012345',
            'lr_number' => '0012345', 'amount' => '13,954.00', 'amount_basis' => 'taxable_value',
            'gross_amount' => '16465.72', 'tax_evidence' => ['values' => ['igst_amount' => '2511.72'], 'conflicts' => []], 'gstins_found' => ['09ABCDE1234F1Z5', '07ABCDE1234F1Z6'],
        ],
        'lr' => ['lr_number' => '0012345'],
        'lr_number_match' => ['exact_match' => true],
        'invoice_digital_signature' => ['signature_present' => true],
        'signature_integrity' => ['status' => 'disabled', 'certificate_trust' => 'not_verified'],
        'field_validation' => ['status' => 'valid'],
        'lr_stamp_status' => 'not_detected',
        'evidence' => ['stamp_exists' => null, 'stamp_candidate_detected' => false]
    ];
    $tests = 0;
    function checkDecision($validator, $bill, $data, $wanted, $message = '') {
        global $tests;
        [$status, $reasons] = $validator->check($bill, $data);
        if ($status !== $wanted || ($message !== '' && !str_contains(implode('; ', $reasons), $message))) {
            throw new \RuntimeException('Test failed: ' . $wanted . ' / ' . $message . ' / ' . implode('; ', $reasons));
        }
        $tests++;
    }
    checkDecision($validator, $bill, $data, 'valid', 'LR stamp not detected');
    $candidate = $data; $candidate['lr_stamp_status'] = 'candidate_detected';
    checkDecision($validator, $bill, $candidate, 'valid', 'Possible LR stamp detected');
    $bad = $data; $bad['invoice_digital_signature']['signature_present'] = false;
    checkDecision($validator, $bill, $bad, 'valid', 'Signature not confirmed');
    $bad = $data; $bad['signature_integrity']['status'] = 'integrity_failed';
    checkDecision($validator, $bill, $bad, 'valid', 'PDF integrity failed');
    $bad = $data; $bad['lr']['lr_number'] = '12345';
    checkDecision($validator, $bill, $bad, 'invalid', 'LR No. mismatch on LR copy');
    $bad = $data; $bad['invoice']['po_number'] = '12345';
    checkDecision($validator, $bill, $bad, 'invalid', 'Freight PO mismatch');
    $bad = $data; $bad['invoice']['amount'] = '13954.01';
    checkDecision($validator, $bill, $bad, 'invalid', 'Taxable amount mismatch');
    $bad = $data; $bad['invoice']['gstins_found'] = [];
    checkDecision($validator, $bill, $bad, 'invalid', 'One or both GSTINs unreadable');
    checkDecision($validator, $bill, $data, 'valid', 'Test Bill-to Site');
    $bad = $data; $bad['invoice']['gstins_found'] = ['08ABCDE1234F1Z1', '07ABCDE1234F1Z6'];
    checkDecision($validator, $bill, $bad, 'invalid', 'Vendor GSTIN mismatch');
    $bad = $data; $bad['invoice']['gstins_found'] = ['09ABCDE1234F1Z5', '07ABCDE1234F1Z9'];
    checkDecision($validator, $bill, $bad, 'invalid', 'absent in site master');
    $bad = $data; $bad['invoice']['gstins_found'][] = '08ABCDE1234F1Z1';
    checkDecision($validator, $bill, $bad, 'invalid', 'Customer GSTIN not identified');
    $bad['invoice']['customer_gstin'] = '07ABCDE1234F1Z6';
    checkDecision($validator, $bill, $bad, 'valid', 'Customer GSTIN matched');
    $bad = $data; $bad['invoice']['vendor_gstin'] = '07ABCDE1234F1Z6';
    checkDecision($validator, $bill, $bad, 'invalid', 'Vendor GSTIN party conflict');
    $bad = $data; $bad['invoice']['gstin_role_conflicts'] = ['customer_gstin'];
    checkDecision($validator, $bill, $bad, 'invalid', 'Conflicting vendor/customer GSTINs');
    $vendorRows = $master->vendorRows;
    $master->vendorRows = [(object) ['vendor_name' => 'Test Vendor', 'gstin_number' => null]];
    checkDecision($validator, $bill, $data, 'invalid', 'Vendor GSTIN missing in master');
    $master->vendorRows = $vendorRows;
    $siteRows = $master->siteRows;
    $master->siteRows = [];
    checkDecision($validator, $bill, $data, 'invalid', 'absent in site master');
    $master->siteRows = $siteRows;
    $master->siteRows['07ABCDE1234F1Z6'][] = $master->siteRows['07ABCDE1234F1Z6'][0];
    checkDecision($validator, $bill, $data, 'invalid', 'Duplicate customer GSTIN');
    $master->siteRows = $siteRows;
    $bad = $data; $bad['invoice']['gross_amount'] = '16466.01';
    checkDecision($validator, $bill, $bad, 'valid');
    $bad = $data; unset($bad['invoice']['gross_amount']);
    checkDecision($validator, $bill, $bad, 'valid');
    $bad = $data; unset($bad['invoice']['tax_evidence']);
    checkDecision($validator, $bill, $bad, 'valid');
    $bad = $data; $bad['invoice']['conflicting_fields'] = ['gross_amount'];
    checkDecision($validator, $bill, $bad, 'valid');
    $bad = $data; $bad['invoice']['tax_evidence']['conflicts'] = ['igst_amount'];
    checkDecision($validator, $bill, $bad, 'valid');
    $bad = $data; $bad['invoice']['amount_basis'] = 'gross_total';
    checkDecision($validator, $bill, $bad, 'invalid', 'Taxable amount unreadable/unconfirmed');
    $bad = $data; unset($bad['invoice']['amount']);
    $bad['invoice']['gross_amount'] = '13954.00';
    checkDecision($validator, $bill, $bad, 'invalid', 'Taxable amount unreadable/unconfirmed');
    $changed = clone $bill; $changed->a_amount = '13955.00';
    checkDecision($validator, $changed, $data, 'invalid', 'Taxable amount mismatch');
    $changed = clone $bill; $changed->a_amount = null;
    checkDecision($validator, $changed, $data, 'invalid', 'Taxable amount missing/invalid in database');
    $changed = clone $bill; $changed->a_amount = 'not available';
    checkDecision($validator, $changed, $data, 'invalid', 'Taxable amount missing/invalid in database');
    $changed = clone $bill; $changed->freight_amount = '16466.00';
    checkDecision($validator, $changed, $data, 'valid');
    $changed->freight_amount = null;
    checkDecision($validator, $changed, $data, 'valid');
    $certificate = $data; $certificate['signature_integrity'] = ['status' => 'integrity_valid', 'certificate_trust' => 'locally_trusted'];
    checkDecision($validator, $bill, $certificate, 'valid', 'Signature valid locally');
    $certificate['signature_integrity']['certificate_trust'] = 'invalid';
    checkDecision($validator, $bill, $certificate, 'valid', 'certificate invalid');
    $bad = $data; $bad['invoice']['conflicting_fields'] = ['po_number'];
    checkDecision($validator, $bill, $bad, 'invalid', 'Conflicting invoice');
    $bad = $data; $bad['field_validation']['status'] = 'review_required';
    checkDecision($validator, $bill, $bad, 'review_required', 'manual review');
    $bad = $data; unset($bad['field_validation']);
    checkDecision($validator, $bill, $bad, 'invalid', 'extraction not confirmed');
    $duplicate = $validator; $duplicate->duplicateMessage = 'Duplicate invoice';
    checkDecision($duplicate, $bill, $data, 'invalid', 'Duplicate invoice');
    $validator->duplicateMessage = null;
    $adhoc = clone $bill; $adhoc->freight_type = 'ADHOC';
    checkDecision($validator, $adhoc, $data, 'invalid', 'FTL ADHOC approval missing');
    // GSTIN detection and master matching remain active in warning-only mode.
    $validator->gstRequired = false;
    checkDecision($validator, $bill, $data, 'valid', 'Vendor GSTIN matched');
    checkDecision($validator, $bill, $data, 'valid', 'Customer GSTIN matched');
    $master->vendorRows = [(object) ['vendor_name' => 'Test Vendor', 'gstin_number' => null]];
    checkDecision($validator, $bill, $data, 'valid', 'Warning: Vendor GSTIN missing in master');
    $possible = $data;
    $possible['invoice']['vendor_gstin_candidate'] = '09ABCDE1234F1Z5';
    $possible['invoice']['customer_gstin_candidate'] = '07ABCDE1234F1Z6';
    checkDecision($validator, $bill, $possible, 'valid', 'Possible vendor GSTIN');
    checkDecision($validator, $bill, $possible, 'valid', 'Possible customer GSTIN');
    $validator->gstRequired = true;
    checkDecision($validator, $bill, $possible, 'invalid', 'Customer GSTIN not identified');
    $validator->gstRequired = false;
    $master->vendorRows = $vendorRows;
    $bad = $data; $bad['invoice']['gstins_found'] = ['08ABCDE1234F1Z1', '07ABCDE1234F1Z6'];
    checkDecision($validator, $bill, $bad, 'valid', 'Warning: Vendor GSTIN mismatch');
    $master->siteRows = [];
    checkDecision($validator, $bill, $data, 'valid', 'absent in site master');
    $master->siteRows = $siteRows;
    $bad = $data; $bad['invoice']['gstin_role_conflicts'] = ['customer_gstin'];
    checkDecision($validator, $bill, $bad, 'valid', 'Warning: Conflicting vendor/customer GSTINs');
    $bad = $data; $bad['invoice']['conflicting_fields'] = ['customer_gstin'];
    checkDecision($validator, $bill, $bad, 'valid', 'Warning: Conflicting invoice GSTINs');
    $bad = $data; $bad['invoice']['gstins_found'] = [];
    $gstReason = 'Vendor and customer GSTINs must both be readable on invoice.';
    $bad['field_validation'] = ['status' => 'invalid', 'reasons' => [$gstReason]];
    checkDecision($validator, $bill, $bad, 'valid', 'Warning: One or both GSTINs unreadable');
    $bad['lr']['delivery_exception_candidates'] = ['Short received'];
    checkDecision($validator, $bill, $bad, 'review_required', 'manual review');
    unset($bad['lr']['delivery_exception_candidates']);
    $bad['field_validation']['reasons'][] = 'Freight detail: annexure could not be linked unambiguously.';
    checkDecision($validator, $bill, $bad, 'invalid', 'annexure could not be linked');
    $bad['field_validation']['reasons'] = [$gstReason, null];
    checkDecision($validator, $bill, $bad, 'invalid', 'extraction not confirmed');
    $bad['field_validation']['reasons'] = [];
    checkDecision($validator, $bill, $bad, 'invalid', 'extraction not confirmed');
    $bad['field_validation']['reasons'] = [$gstReason];
    foreach (['invoice_number', 'po_number', 'lr_number', 'amount'] as $key) {
        $missing = $bad; unset($missing['invoice'][$key]);
        checkDecision($validator, $bill, $missing, 'invalid');
    }
    $bad['invoice']['conflicting_fields'] = ['customer_gstin', 'amount'];
    checkDecision($validator, $bill, $bad, 'invalid', 'Conflicting invoice readings');
    unset($bad['invoice']['conflicting_fields']);
    $bad['lr_number_match']['exact_match'] = false;
    checkDecision($validator, $bill, $bad, 'invalid', 'LR No. match unconfirmed on LR copy');
    checkDecision($validator, $adhoc, $data, 'invalid', 'FTL ADHOC approval missing');
    $validator->duplicateMessage = 'Duplicate invoice';
    checkDecision($validator, $bill, $data, 'invalid', 'Duplicate invoice');
    $validator->duplicateMessage = null;
    $validator->gstRequired = true;
    $bad = $data; $bad['invoice']['gstins_found'] = [];
    $bad['field_validation'] = ['status' => 'invalid', 'reasons' => [$gstReason]];
    checkDecision($validator, $bill, $bad, 'invalid', 'One or both GSTINs unreadable');
    $validator->gstRequired = false;
    $bad = $data;
    $bad['invoice_digital_signature'] = ['signature_present' => false, 'visible_signature_text' => true, 'signer_name' => 'Example Person'];
    checkDecision($validator, $bill, $bad, 'valid', 'Signature visible: Example Person (certificate unverified)');
    [$status, $remarks] = $validator->check($bill, $bad);
    if (str_contains(implode('; ', $remarks), 'Taxable amount matched') ||
        str_contains(implode('; ', $remarks), 'Signature valid locally')) {
        throw new \RuntimeException('Unexpected successful amount or trusted certificate message.');
    }
    $tests++;
    $master->vendorRows = [(object) ['vendor_name' => 'Test Vendor', 'gstin_number' => null]];
    $bad['invoice']['vendor_gstin'] = '09ABCDE1234F1Z5';
    $bad['invoice']['customer_gstin'] = '07ABCDE1234F1Z6';
    checkDecision($validator, $bill, $bad, 'valid', 'Vendor GSTIN extracted: 09ABCDE1234F1Z5');
    checkDecision($validator, $bill, $bad, 'valid', 'Customer GSTIN matched');
    $master->siteRows = [];
    checkDecision($validator, $bill, $bad, 'valid', 'Customer GSTIN 07ABCDE1234F1Z6 absent in site master');
    $master->vendorRows = $vendorRows;
    $master->siteRows = $siteRows;
    $validator->gstRequired = true;
    $bad = $data; $bad['lr']['lr_number'] = null;
    checkDecision($validator, $bill, $bad, 'invalid', 'LR No. unreadable on LR copy');
    $bad = $data; $bad['lr']['lr_number'] = '0009999';
    checkDecision($validator, $bill, $bad, 'invalid', 'Expected 0012345, Found 0009999');
    $bad = $data; $bad['lr_number_match']['exact_match'] = false;
    checkDecision($validator, $bill, $bad, 'invalid', 'LR No. match unconfirmed on LR copy');
    $master->vendorRows = [(object) ['vendor_name' => 'Test Vendor', 'gstin_number' => 'INVALID']];
    checkDecision($validator, $bill, $data, 'invalid', 'Vendor GSTIN invalid in master');
    $master->vendorRows = $vendorRows;
    $bad = $data; $bad['lr']['lr_number'] = null;
    $bad['field_validation'] = ['status' => 'invalid', 'reasons' => [$gstReason, 'Independent scanned LR number not read or does not exactly match.']];
    $validator->gstRequired = false;
    [$status, $remarks] = $validator->check($bill, $bad);
    if ($status !== 'invalid' || count(array_keys($remarks, 'LR No. unreadable on LR copy', true)) !== 1 ||
        str_contains(implode('; ', $remarks), 'Independent scanned LR')) {
        throw new \RuntimeException('Duplicate or technical LR message.');
    }
    $tests++;
    $validator->gstRequired = true;
    $service = new FreightAgenticService();
    $a = $service->fingerprint($bill, str_repeat('a', 64));
    $changed = clone $bill; $changed->a_amount = '13954.01';
    $changedFreight = clone $bill; $changedFreight->freight_amount = '16466.00';
    if ($service->expected($changedFreight)['freight_amount'] !== '13954.00' ||
        $service->expected($changed)['freight_amount'] !== '13954.01' ||
        $a === $service->fingerprint($changed, str_repeat('a', 64)) ||
        $a === $service->fingerprint($changedFreight, str_repeat('a', 64)) ||
        $a === $service->fingerprint($bill, str_repeat('b', 64))) {
        throw new \RuntimeException('Fingerprint failed to detect changes.');
    }
    $tests++;
    echo "$tests decision/fingerprint tests passed.\n";
}
