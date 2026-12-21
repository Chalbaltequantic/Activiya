import unittest
from unittest.mock import Mock

from agentic_validation import native_rcm as r

HEADER = ["LR No", "LR Date", "Freight", "Loading Charge", "Detention", "SubTot"]
DATA = ["000123", "19-Nov-26", "1000.00", "25.00", "75.00", "1100.00"]
TOTAL = ["Total: 1,100.00\nCGST(0.0 %) : 0.00\nSGST(0.0 %) : 0.00\nNet Payble Amount : 1100 .00", None,None,None,None,None]


class NativeRCMTests(unittest.TestCase):
    def test_charges_reconcile(self):
        data=r.reconcile_table([HEADER,DATA,TOTAL],"000123")
        self.assertEqual(data["amount"],"1100.00")
        self.assertEqual(data["lr_date"],"2026-11-19")

    def test_separate_total_and_empty_cells(self):
        header=["LR No","Loading Date","Rate of Fixed","Green Tax","Detention","Amount"]
        data=["000123","19-Nov-26","1000.00","0","100.00","1100.00\n-\n-"]
        total=["Total",None,None,None,None,"1100.00"]
        self.assertEqual(r.reconcile_table([header,data,total],"000123")["amount"],"1100.00")

    def test_bad_charge_total(self):
        row=DATA.copy()
        row[-1]="1100.01"
        self.assertIsNone(r.reconcile_table([HEADER,row,TOTAL],"000123"))

    def test_tax_and_mismatched_totals(self):
        total=TOTAL.copy()
        total[0]=total[0].replace("SGST(0.0 %) : 0.00","SGST(0.0 %) : 100.00")
        self.assertIsNone(r.reconcile_table([HEADER,DATA,total],"000123"))
        total[0]=TOTAL[0].replace("1100 .00","1100 .01")
        self.assertIsNone(r.reconcile_table([HEADER,DATA,total],"000123"))

    def test_second_lr(self):
        self.assertIsNone(r.reconcile_table([HEADER,DATA,DATA,TOTAL],"000123"))
        self.assertIsNone(r.reconcile_table([HEADER,DATA,TOTAL],"123"))

    def test_rcm_affirmative_only(self):
        self.assertTrue(r.is_rcm("GST Payable Under – RCM"))
        self.assertTrue(r.is_rcm("Reverse charge applicable in GST : YES"))
        for native in ("GST Payable Under RCM No", "Reverse Charge Applicable No",
                       "RCM", "GST Payable Under Forward Charge",
                       "GST Payable Under RCM\nRCM Applicable No"):
            self.assertFalse(r.is_rcm(native))

    def test_existing_amount_not_overwritten(self):
        page=Mock()
        invoice={"amount":"1234.00","lr_number":"000123","invoice_number":"INV1"}
        self.assertEqual(r.enrich(page,"GST Payable Under RCM",invoice,{},[])["amount"],"1234.00")
        page.find_tables.assert_not_called()

    def test_tax_evidence_not_overridden(self):
        page=Mock()
        invoice={"amount":None,"lr_number":"000123","invoice_number":"INV1",
                 "additional_fields":{"cgst_amount":"100.00"}}
        self.assertIsNone(r.enrich(page,"GST Payable Under RCM",invoice,{},[])["amount"])
        page.find_tables.assert_not_called()
