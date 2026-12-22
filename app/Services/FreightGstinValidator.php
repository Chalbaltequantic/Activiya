<?php
namespace App\Services;

use App\Models\Billdata;
use Illuminate\Support\Facades\DB;

class FreightGstinValidator
{
    private function gstin($value): ?string
    {
        $value = is_string($value) ? strtoupper(trim($value)) : '';
        return preg_match('/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/D', $value) ? $value : null;
    }

    protected function vendors(string $code): array
    {
        return DB::table('vendors')->where('vendor_code', $code)
            ->limit(2)->get(['vendor_name', 'gstin_number'])->all();
    }

    protected function sites(string $gstin): array
    {
        return DB::table('site_plants')->whereRaw('UPPER(TRIM(gstin_number)) = ?', [$gstin])
            ->limit(2)->get(['plant_site_code', 'plant_site_name', 'gstin_number'])->all();
    }

    public function check(Billdata $bill, array $invoice): array
    {
        $errors = [];
        $notes = [];
        $gstins = [];
        foreach ((array) ($invoice['gstins_found'] ?? []) as $value) {
            $gstin = $this->gstin($value);
            if ($gstin !== null) {
                $gstins[$gstin] = $gstin;
            }
        }
        $gstins = array_values($gstins);
        $code = trim((string) $bill->vendor_code);
        $vendors = $code !== '' ? $this->vendors($code) : [];
        $vendorGstin = null;
        if (count($vendors) !== 1) {
            $errors[] = count($vendors) > 1 ? 'Duplicate vendor code' : 'Vendor missing in master';
        } else {
            $vendorGstin = $this->gstin($vendors[0]->gstin_number);
            if ($vendorGstin === null) {
                $errors[] = trim((string) ($vendors[0]->gstin_number ?? '')) === ''
                    ? 'Vendor GSTIN missing in master'
                    : 'Vendor GSTIN invalid in master';
            }
        }
        if (count($gstins) < 2) {
            $errors[] = 'One or both GSTINs unreadable';
        }
        if (!empty($invoice['gstin_role_conflicts']) || ($invoice['gstin_role_status'] ?? '') === 'ambiguous') {
            $errors[] = 'Conflicting vendor/customer GSTINs';
        }
        $labelledVendor = $this->gstin($invoice['vendor_gstin'] ?? null);
        $labelledCustomer = $this->gstin($invoice['customer_gstin'] ?? null);
        $vendorCandidate = $this->gstin($invoice['vendor_gstin_candidate'] ?? null);
        $customerCandidate = $this->gstin($invoice['customer_gstin_candidate'] ?? null);

        if ($vendorGstin === null && $labelledVendor !== null && in_array($labelledVendor, $gstins, true)) {
            $notes[] = 'Vendor GSTIN extracted: ' . $labelledVendor . '.';
        }
        if ($vendorGstin === null && $labelledVendor === null && $vendorCandidate !== null &&
            $vendorCandidate !== $customerCandidate && in_array($vendorCandidate, $gstins, true)) {
            $notes[] = 'Possible vendor GSTIN: ' . $vendorCandidate;
        }
        if ($vendorGstin !== null) {
            if (!in_array($vendorGstin, $gstins, true)) {
                $errors[] = 'Vendor GSTIN mismatch: ' . $vendorGstin . ' not on invoice';
            } elseif (($labelledVendor !== null && $labelledVendor !== $vendorGstin) ||
                ($vendorCandidate !== null && $vendorCandidate !== $vendorGstin) ||
                $labelledCustomer === $vendorGstin || $customerCandidate === $vendorGstin) {
                $errors[] = 'Vendor GSTIN party conflict';
            } else {
                $notes[] = 'Vendor GSTIN matched: ' . $vendorGstin . ' (' . trim((string) $vendors[0]->vendor_name) . ').';
            }
        }
        // A role is never inferred by copying a database value into OCR.
        // With exactly two distinct GSTINs the other number may be resolved
        // against site master, provided the extracted roles do not contradict it.
        $customerGstin = $labelledCustomer;
        if ($customerGstin === null && $vendorGstin !== null && count($gstins) === 2 &&
            in_array($vendorGstin, $gstins, true)) {
            $customerGstin = array_values(array_diff($gstins, [$vendorGstin]))[0];
        }
        if ($customerGstin === null) {
            if ($customerCandidate !== null && $customerCandidate !== $vendorCandidate &&
                $customerCandidate !== $labelledVendor && in_array($customerCandidate, $gstins, true) &&
                empty($invoice['gstin_role_conflicts']) && ($invoice['gstin_role_status'] ?? '') !== 'ambiguous') {
                $sites = $this->sites($customerCandidate);
                $notes[] = 'Possible customer GSTIN: ' . $customerCandidate .
                    (count($sites) === 0 ? ' (absent in site master)' : ' (party unconfirmed)');
            } elseif ($gstins) {
                $notes[] = 'GSTINs read: ' . implode(', ', $gstins);
            }
            $errors[] = $gstins ? 'Customer GSTIN not identified' : 'Customer GSTIN unreadable';
        } elseif (!in_array($customerGstin, $gstins, true) || $customerGstin === $vendorGstin ||
            $customerGstin === $labelledVendor || $customerGstin === $vendorCandidate ||
            ($customerCandidate !== null && $customerCandidate !== $customerGstin)) {
            $errors[] = 'Customer GSTIN party conflict';
        } else {
            $sites = $this->sites($customerGstin);
            if (count($sites) === 0) {
                $errors[] = 'Customer GSTIN ' . $customerGstin . ' absent in site master';
            } elseif (count($sites) !== 1) {
                $errors[] = 'Duplicate customer GSTIN in site master';
            } elseif ($this->gstin($sites[0]->gstin_number) !== $customerGstin) {
                $errors[] = 'Customer GSTIN mismatch in site master';
            } elseif (trim((string) $sites[0]->plant_site_name) === '') {
                $errors[] = 'Customer site name missing';
            } else {
                $notes[] = 'Customer GSTIN matched: ' . $customerGstin . ' - ' .
                    trim((string) $sites[0]->plant_site_name) . ' (' . trim((string) $sites[0]->plant_site_code) . ').';
            }
        }
        return [$errors, $notes];
    }
}
