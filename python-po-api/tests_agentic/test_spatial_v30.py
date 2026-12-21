import unittest
from unittest.mock import patch
import pymupdf
from agentic_validation import spatial_extractor as s
from agentic_validation import pipeline, config
from agentic_validation.signature_checker import visible_signature_details


def line(text,x,y,w=None,score=.99,h=16):
    w=w or max(20,len(text)*7)
    return {"text":text,"score":score,"polygon":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}


class SpatialTests(unittest.TestCase):
    def page(self, data):
        doc=pymupdf.open()
        self.addCleanup(doc.close)
        page=doc.new_page(width=840,height=595)
        for x,y,text in data:
            page.insert_text((x,y),text,fontsize=10)
        return page

    def test_dictionary_coverage(self):
        self.assertGreaterEqual(len(s.FIELDS),80)
        self.assertGreaterEqual(sum(len(v["aliases"]) for v in s.FIELDS.values()),900)
        self.assertEqual(s.INDEXES["invoice"]["e way bill no"],"eway_bill_number")
        self.assertEqual(s.INDEXES["invoice"]["customer invoice no"],"customer_invoice_number")

    def test_native_aliases_and_distinct_roles(self):
        page=self.page([(40,40,"Tax Invoice"),(40,70,"Freight Bill Number: INV/0007-A"),
            (420,70,"Invoice Issue Date: 16 Dec 2026"),(40,95,"Customer Invoice No: 882221"),
            (40,120,"SAP Purchase Order No: 5000000023"),(420,120,"Docket Number: 0000123"),
            (40,145,"E-Way Bill Number: 121212121212"),(40,170,"Supplier GSTIN: 07ABCDE1234F1Z5"),
            (420,170,"Recipient GSTIN: 09ABCDE1234F1Z5"),
            (40,200,"Total Taxable Freight Amount: 10,000.00"),
            (40,225,"Grand Total: 11,800.00"),(40,250,"Net Amount Payable: 11,799.00")])
        result=s.parse_native(page)["fields"]
        for key,value in {"invoice_number":"INV/0007-A","invoice_date":"2026-12-16",
            "po_number":"5000000023","lr_number":"0000123","customer_invoice_number":"882221",
            "eway_bill_number":"121212121212","amount":"10000.00","gross_amount":"11800.00",
            "net_payable":"11799.00","vendor_gstin":"07ABCDE1234F1Z5","customer_gstin":"09ABCDE1234F1Z5"}.items():
            self.assertEqual(result.get(key),value,key)

    def test_native_table_columns(self):
        page=self.page([(40,40,"Tax Invoice"),(40,65,"Bill No: INV-25"),
            (40,100,"Sr"),(80,100,"Docket No"),(240,100,"Purchase Order No"),
            (430,100,"Taxable"),(430,112,"Value"),(590,100,"Gross Total"),
            (40,135,"1"),(80,135,"000312"),(240,135,"5000000034"),
            (430,135,"25,116.00"),(590,135,"29,636.88")])
        result=s.parse_native(page)["fields"]
        self.assertEqual(result.get("lr_number"),"000312")
        self.assertEqual(result.get("po_number"),"5000000034")
        self.assertEqual(result.get("amount"),"25116.00")
        self.assertEqual(result.get("gross_amount"),"29636.88")

    def test_total_not_taxable(self):
        page=self.page([(40,40,"Grand Total: 11,800.00"),(40,70,"Net Amount: 11,799.00")])
        result=s.parse_native(page)["fields"]
        self.assertEqual(result.get("gross_amount"),"11800.00")
        self.assertIsNone(result.get("amount"))

    def test_rcm_no_not_yes(self):
        page=self.page([(40,40,"Reverse Charge Applicable: No")])
        self.assertIs(s.parse_native(page)["fields"].get("rcm"),False)

    def test_conflicting_values(self):
        first=s.parse_ocr([line("Docket Number: 000321",40,40),line("Docket Number: 000322",40,80)],.9,"lr")
        self.assertIn("lr_number",first["conflicting_fields"])
        self.assertIsNone(first["fields"]["lr_number"])

    def test_two_pass_exact(self):
        first=s.parse_ocr([line("Consignment Note Number: 000456",40,40)],.9,"lr")
        second=s.parse_ocr([line("Consignment Note Number: 000456",40,40)],.9,"lr")
        different=s.parse_ocr([line("Consignment Note Number: 456",40,40)],.9,"lr")
        self.assertEqual(s.consensus(first,second)["fields"]["lr_number"],"000456")
        self.assertIn("lr_number",s.consensus(first,different)["conflicting_fields"])

    def test_ocr_wrapped_date_and_summary(self):
        raw=[line("Invoice",30,40),line("14/12/2026",200,40),line("Date",30,58),
             line("Taxable Amount",30,100),line("25,116.00",310,100)]
        result=s.parse_ocr(raw,.9)["fields"]
        self.assertEqual(result.get("invoice_date"),"2026-12-14")
        self.assertEqual(result.get("amount"),"25116.00")

    def test_low_score_value_not_promoted(self):
        result=s.parse_ocr([line("Docket Number",20,40),line("00123",150,40,score=.87)],.9,"lr")
        self.assertIsNone(result["fields"].get("lr_number"))

    def test_eway_not_lr(self):
        result=s.parse_ocr([line("E-Way Bill Number: 123456789012",30,40)],.9,"lr")
        self.assertIsNone(result["fields"].get("lr_number"))

    def test_ambiguous_mode_alias_not_used(self):
        result=s.parse_ocr([line("Waybill No: 123456789012",30,40)],.9,"lr")
        self.assertIsNone(result["fields"].get("lr_number"))

    def test_terms_back_not_independent_lr(self):
        text="Terms & Conditions. No claim shall be entertained. Company shall not be liable. 1234567."
        self.assertTrue(s.is_lr_reverse(text,{}))
        self.assertFalse(s.is_lr_reverse(text,{"lr_number":"1234567"}))

    def test_pm_signature_date(self):
        result=visible_signature_details("Digitally signed by Example Person Date: 2026.12.16 02:21:35 PM +05:30")
        self.assertEqual(result["signed_at"],"2026-12-16T14:21:35")

    def test_conflict_does_not_restore_baseline(self):
        data={"invoice_number":"B001","conflicting_fields":["invoice_number"]}
        detail={"page":1}
        spatial={"fields":{"invoice_number":"B001"},"conflicting_fields":[],"evidence":{}}
        self.assertIsNone(s.enrich(data,detail,spatial,[])["invoice_number"])
