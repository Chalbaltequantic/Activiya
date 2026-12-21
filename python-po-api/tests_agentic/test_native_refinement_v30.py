import json
import unittest
from unittest.mock import patch

import pymupdf
from agentic_validation import spatial_extractor as spatial
from agentic_validation.native_layout_probe import native_invoice_report


def word(text,x,y,w=30,h=8.7):
    return spatial.Word(text,(x,y,x+w,y+h))


class NativeRefinementTests(unittest.TestCase):
    def test_wider_leading_taxable_heading(self):
        # The synthetic geometry reflects the reported 4.3-point
        # inter-line gap, with 8.7-point glyph heights.
        rows=[
            [word("HSN/SAC",98,40,37),word("Taxable",220,40,30),
             word("CGST",307,40,23),word("Total",496,40,19)],
            [word("Value",229,53,21),word("Rate",281,53,18),
             word("Amount",326,53,29),word("Tax Amount",481,53,45)],
            [word("996791",39,67,28),word("1000.00",235,67,32),
             word("9%",295,67,12),word("90.00",344,67,26),word("90.00",501,67,33)],
            [word("Total",184,80,20),word("1000.00",235,80,32),
             word("90.00",344,80,26),word("90.00",501,80,33)],
        ]
        result=spatial.spatial_fields([w for row in rows for w in row],"invoice","native_pdf_points")
        self.assertEqual(result["fields"].get("amount"),"1000.00")
        self.assertEqual(result["evidence"]["amount"][0]["method"],"hsn_taxable_summary_total")

    def make_header(self, label, date_label, x=470, extra=None):
        with pymupdf.open() as d:
            p=d.new_page()
            for a,y,t in [(40,40,"Tax Invoice"),(380,55,label),(x,55,"1234567"),
                          (380,69,date_label),(x,69,"19-Nov-26")]:
                p.insert_text((a,y),t,fontsize=6)
            if extra:
                p.insert_text(extra[0],extra[1],fontsize=6)
            return spatial.parse_native(p)

    def test_small_font_spaced_delimited_header(self):
        result=self.make_header("Invoice No:","Invoice Date:")
        self.assertEqual(result["fields"].get("invoice_number"),"1234567")
        self.assertEqual(result["fields"].get("invoice_date"),"2026-11-19")
        self.assertEqual(result["evidence"]["invoice_number"][0]["method"],"delimited_spaced_header")

    def test_wide_without_delimiter_not_promoted(self):
        result=self.make_header("Invoice No","Invoice Date")
        self.assertIsNone(result["fields"].get("invoice_number"))
        self.assertIsNone(result["fields"].get("invoice_date"))

    def test_other_label_blocks_wide_lookup(self):
        result=self.make_header("Invoice No:","Invoice Date:",extra=((432,55),"PO No:"))
        self.assertIsNone(result["fields"].get("invoice_number"))

    def test_unrelated_text_blocks_wide_lookup(self):
        result=self.make_header("Invoice No:","Invoice Date:",extra=((431,55),"Other"))
        self.assertIsNone(result["fields"].get("invoice_number"))

    def test_redacted_production_native_report(self):
        with pymupdf.open() as doc:
            page=doc.new_page()
            for x,y,text in [(40,30,"Tax Invoice"),(40,50,"Invoice No: PRIVATE-4321"),
                (40,70,"Invoice Date: 19-Nov-26"),(40,90,"PO No: 5000000001"),
                (40,110,"LR No: 1234567"),(40,130,"Taxable Value: 1000.00")]:
                page.insert_text((x,y),text)
            doc.new_page()
            with patch("agentic_validation.pipeline.timed_ocr",side_effect=AssertionError("No OCR allowed")):
                report=native_invoice_report(doc,4)
            self.assertIn("invoice_number",report["filled_fields"])
            self.assertIn("amount",report["filled_fields"])
            self.assertEqual(report["native_invoice_pages"],[1])
            self.assertEqual(report["non_native_invoice_pages"],[2])
            serialized=json.dumps(report)
            for value in ("PRIVATE-4321","5000000001","1234567","1000.00","19-Nov-26"):
                self.assertNotIn(value,serialized)
