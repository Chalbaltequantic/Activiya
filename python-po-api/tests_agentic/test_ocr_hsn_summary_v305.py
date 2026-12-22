"""Regression coverage for scanned tax summaries and native freight annexures."""
import unittest
from unittest.mock import patch

import pymupdf
from agentic_validation import freight_detail, pipeline, spatial_extractor as spatial
from agentic_validation.assessment import FreightExpected, assess_fields

GST = "07AAAAA0000A1Z0"
MIN = .85


def line(text, x, y, width, height=19, score=.98):
    return {"text": text, "score": score, "polygon": [
        [x, y], [x+width, y], [x+width, y+height], [x, y+height]]}


def summary(base="6,250.00", total=None):
    total = base if total is None else total
    return [line(t,x,y,w) for t,x,y,w in [
        ("HSN/SAC",230,215,100), ("Taxable",625,215,94),
        ("CGST",840,215,62), ("SGST/UTGST",1050,215,150), ("Total",1300,215,50),
        ("Value",640,247,65), ("Rate",765,247,44), ("Amount",890,247,80),
        ("Rate",1040,247,45), ("Amount",1130,247,80), ("Tax Amount",1270,247,120),
        ("996791",10,272,80), (base,650,272,92), ("9%",805,272,32),
        ("562.50",920,272,76), ("9%",1050,272,32), ("562.50",1170,272,76),
        ("1,125.00",1312,272,92), ("Total",525,303,65), (total,650,303,92),
        ("562.50",920,303,76), ("562.50",1170,303,76), ("1,125.00",1312,303,92)]]


def invoice_lines():
    return [
        line("Tax Invoice",30,15,110),
        line("Invoice No: TEST-100",30,50,250),
        line("PO No: 5000001234",30,80,250),
        line("GST No: "+GST,30,110,300),
        line("GST No: 09BBBBB1111B1Z1",30,140,300),
    ] + summary()


class OcrTaxSummaryTests(unittest.TestCase):
    def parse(self, lines):
        return spatial.parse_ocr(lines, MIN)

    def test_wrapped_taxable_heading_and_reconciled_total(self):
        result = self.parse(summary())
        self.assertEqual(result["fields"]["amount"], "6250.00")
        self.assertTrue(any(r["method"] == "hsn_taxable_summary_total"
                            for r in result["evidence"]["amount"]))

    def test_summary_total_mismatch_rejected(self):
        self.assertIsNone(self.parse(summary(total="6,251.00"))["fields"].get("amount"))

    def test_missing_summary_total_rejected(self):
        self.assertIsNone(self.parse(summary()[:-5])["fields"].get("amount"))

    def test_generic_amount_not_taxable(self):
        lines = [l for l in summary() if l["text"] not in ("Taxable", "Value")]
        lines.append(line("Amount",625,215,94))
        self.assertIsNone(self.parse(lines)["fields"].get("amount"))

    def test_hsn_heading_required(self):
        lines = [l for l in summary() if l["text"] != "HSN/SAC"]
        self.assertFalse(any(r["method"] == "hsn_taxable_summary_total" for r in
                             self.parse(lines)["evidence"].get("amount", [])))

    def test_low_confidence_detail_amount_not_promoted(self):
        lines = summary()
        lines[12]["score"] = .81
        self.assertIsNone(self.parse(lines)["fields"].get("amount"))

    def test_two_pass_different_render_sizes(self):
        lines=summary()
        retry=[dict(l,polygon=[[x*1.5,y*1.5] for x,y in l["polygon"]]) for l in lines]
        result=spatial.consensus(self.parse(lines),self.parse(retry))
        self.assertEqual(result["fields"]["amount"],"6250.00")

    def test_two_pass_disagreement_and_missing_pass(self):
        a = self.parse(summary())
        b = self.parse(summary("6,251.00"))
        self.assertIn("amount", spatial.consensus(a,b)["conflicting_fields"])
        self.assertNotIn("amount", spatial.consensus(a,self.parse([]))["fields"])

    def test_invoice_pipeline_cross_links_independent_annex(self):
        lines = invoice_lines()
        detail = {"page": 1, "ocr_lines": lines}
        warnings = []
        with pymupdf.open() as doc:
            page=doc.new_page(width=1000,height=1200)
            with patch.object(pipeline, "timed_ocr", return_value=lines):
                data=pipeline.invoice_data(page,"","",False,detail,warnings)
        self.assertEqual(data["amount"],"6250.00")
        self.assertEqual(data["amount_basis"],"spatial_taxable_value")
        self.assertIsNone(data.get("lr_number"))
        header = ["Transporter Name","Source Name","Destination Name","LR/CN No.",
                  "LR/CN Date","Invoice No.","Amount","Bill to GST No.","PO No."]
        row = ["Synthetic Logistics","Origin","Destination","008765","19-Nov-26",
               "GOODS-001","6250.00",GST,"5000001234"]
        parsed = freight_detail.parse_table([header,row])
        records=[{"page":2,"data":{"tables":[{"table":1,**parsed}]}}]
        linked=freight_detail.link_invoice(data,records,warnings)
        self.assertEqual(linked["lr_number"],"008765")
        self.assertEqual(linked["freight_detail_evidence"]["status"],"linked")
        self.assertEqual(linked["invoice_number"],"TEST-100")
        expected=FreightExpected(invoice_number="TEST-100",po_number="5000001234",
            lr_number="008765",freight_amount="6250.00")
        result={"success":True,"invoice":linked,"lr":{"lr_number":"008765"},
                "lr_number_match":{"exact_match":True}}
        self.assertEqual(assess_fields(result,expected)["status"],"valid")
        result["lr_number_match"]["exact_match"]=False
        self.assertEqual(assess_fields(result,expected)["status"],"invalid")
        # An amount mismatch cannot be used to link a different annexure.
        row[6]="6251.00"
        parsed=freight_detail.parse_table([header,row])
        linked["lr_number"]=None
        result=freight_detail.link_invoice(linked,[{"page":2,"data":{
            "tables":[{"table":1,**parsed}]}}],[])
        self.assertIsNone(result["lr_number"])
        self.assertEqual(result["freight_detail_evidence"]["status"],"unlinked")
