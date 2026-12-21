import json
import tempfile
import unittest
from pathlib import Path

import pymupdf

from agentic_validation import tax_reconciliation as tax
from agentic_validation import spatial_extractor as spatial


def ocr(text, y, score=0.99):
    return {"text":text,"score":score,"polygon":[[10,y],[450,y],[450,y+20],[10,y+20]]}


class TaxReconciliationTests(unittest.TestCase):
    def test_shared_arithmetic_cases(self):
        path=Path(__file__).parent/"fixtures"/"tax_reconciliation.json"
        for case in json.loads(path.read_text()):
            with self.subTest(case=case["name"]):
                self.assertEqual(tax.reconcile(case["invoice"], case["base"])[0],case["valid"])

    def test_native_geometry_and_explicit_rounding(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.pdf"
            doc=pymupdf.open()
            page=doc.new_page()
            for i,line in enumerate(["Tax Invoice","Taxable Value 100.00","CGST @ 9% : 9.00",
                    "SGST @ 9% : 9.00","Round Off : -0.20","Grand Total 117.80"]):
                page.insert_text((50,50+i*25),line)
            doc.save(p)
            doc.close()
            data={"invoice":{"amount":"100.00","gross_amount":"117.80","source_pages":[1]},
                  "page_details":{"combined_file":[{"page":1,"classification":"invoice","ocr_method":"native_pdf"}]}}
            inv=tax.collect(data,p)
            self.assertEqual(inv["tax_evidence"]["values"],{"cgst_amount":"9.00","sgst_amount":"9.00","rounding_amount":"-0.20"})
            self.assertTrue(tax.reconcile(inv,"100.00")[0])

    def test_only_selected_invoice_pages(self):
        details=[{"page":1,"classification":"invoice","ocr_method":"native_pdf","native_text":"IGST @ 18% : 18.00"},
                 {"page":2,"classification":"lr","ocr_method":"native_pdf","native_text":"IGST Amount: 99.00"},
                 {"page":3,"classification":"invoice","ocr_method":"native_pdf","native_text":"IGST Amount: 45.00"}]
        inv=tax.collect({"invoice":{"gross_amount":"118.00","source_pages":[1]},
                          "page_details":{"combined_file":details}})
        self.assertTrue(tax.reconcile(inv,"100.00")[0])
        self.assertEqual(inv["tax_evidence"]["source_pages"],[1])

    def test_scan_requires_two_pass_agreement(self):
        detail={"page":1,"classification":"invoice","ocr_method":"paddleocr",
                "ocr_lines":[ocr("IGST @ 18% : 18.00",20)],
                "retry_ocr_lines":[ocr("IGST @ 18% : 18.00",20)]}
        def run():
            inv=tax.collect({"invoice":{"gross_amount":"118.00","source_pages":[1]},
                             "page_details":{"combined_file":[detail]}})
            return tax.reconcile(inv,"100.00")[0]
        self.assertTrue(run())
        detail["retry_ocr_lines"]=[ocr("IGST @ 18% : 19.00",20)]
        self.assertFalse(run())
        detail["retry_ocr_lines"]=[]
        self.assertFalse(run())

    def test_no_rate_only_tax_or_unconfirmed_rcm(self):
        for label in ("IGST @ 18%", "IGST Rate 18%", "Reverse Charge Applicable", "GST Payable Under RCM or Not :- NO"):
            inv=tax.collect({"invoice":{"gross_amount":"100.00","source_pages":[1]},
                "page_details":{"combined_file":[{"page":1,"classification":"invoice","ocr_method":"native_pdf","native_text":label}]}})
            self.assertFalse(tax.reconcile(inv,"100.00")[0],label)

    def test_cross_page_conflict(self):
        inv=tax.collect({"invoice":{"gross_amount":"118.00","source_pages":[1,2]},
            "page_details":{"combined_file":[{"page":i,"classification":"invoice","ocr_method":"native_pdf","native_text":f"IGST Amount: {v}"}
                for i,v in ((1,"18.00"),(2,"19.00"))]}})
        self.assertFalse(tax.reconcile(inv,"100.00")[0])
        self.assertIn("igst_amount",inv["tax_evidence"]["conflicts"])

    def test_native_tax_summary_requires_reconciled_hsn_rows(self):
        def w(value,x,y):
            return spatial.Word(value,(x,y,x+20,y+10))
        rows=[[w("HSN/SAC",10,10),w("Taxable",100,10),w("Total",300,10),w("Tax",324,10),w("Amount",348,10)],
              [w("996791",10,30),w("100.00",100,30),w("18.00",340,30)],
              [w("Total",10,50),w("100.00",100,50),w("18.00",340,50)]]
        reads=tax.read_rows(rows)
        tax.summary_tax(rows,reads)
        self.assertEqual(reads["gst_total"],{"18.00"})
        rows[-1][-1]=w("19.00",340,50)
        reads=tax.read_rows(rows)
        tax.summary_tax(rows,reads)
        self.assertNotIn("gst_total",reads)
