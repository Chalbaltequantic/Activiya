import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from agentic_validation import freight_detail as annex, pipeline
from agentic_validation.native_layout_probe import native_invoice_report

GST = "07AAAAA0000A1Z0"
HEADER = ["Transporter Name", "Source Name", "Destination Name", "LR/CN No",
          "LR Date", "Invoice No", "Amount", "Bill To GST No", "PO No"]
ROW = ["Example Logistics", "Delhi", "Pune", "000123", "19-Nov-26",
       "GOODS-900", "1,234.50", GST, "5000001234"]


def main_invoice(**changes):
    return {"invoice_number": "FREIGHT-100", "po_number": "5000001234",
            "amount": "1234.50", "amount_basis": "spatial_taxable_value",
            "gstins_found": [GST], "lr_number": None, "lr_date": None, **changes}


def parsed_records(rows):
    return [{"page": 2, "data": {"tables": [{"table": 1, **annex.parse_table(rows)}]}}]


def draw_table(page, rows):
    width = 97
    height = 27
    for i in range(len(rows)+1):
        page.draw_line((20, 40+i*height), (20+len(rows[0])*width, 40+i*height))
    for j in range(len(rows[0])+1):
        page.draw_line((20+j*width, 40), (20+j*width, 40+len(rows)*height))
    for i,row in enumerate(rows):
        for j,value in enumerate(row):
            if value:
                page.insert_text((24+j*width, 57+i*height), value, fontsize=8)


class FreightDetailTests(unittest.TestCase):
    def link(self, rows, **invoice_changes):
        warnings = []
        result = annex.link_invoice(main_invoice(**invoice_changes), parsed_records(rows), warnings)
        return result, warnings

    def test_exact_annex_link_and_leading_zero(self):
        result,warnings=self.link([HEADER,ROW])
        self.assertEqual(result["lr_number"], "000123")
        self.assertEqual(result["lr_date"], "2026-11-19")
        self.assertEqual(result["invoice_number"], "FREIGHT-100")
        self.assertEqual(result["freight_detail_evidence"]["status"], "linked")
        self.assertEqual(warnings, [])

    def test_repeat_goods_invoice_row_and_footer(self):
        other=ROW.copy()
        other[5]="GOODS-901"
        other[6]=""
        footer=[""]*len(HEADER)
        footer[6]="1234.50"
        result,_=self.link([HEADER,ROW,other,footer])
        self.assertEqual(result["freight_detail_evidence"]["fields_filled"],["lr_number","lr_date"])
        self.assertEqual(result["freight_detail_evidence"]["table_rows"],[2,3])

    def test_po_gstin_amount_mismatches(self):
        for index,value in ((8,"5000001235"),(7,"09BBBBB1111B1Z1"),(6,"1234.51")):
            with self.subTest(index=index):
                row=ROW.copy()
                row[index]=value
                result,warnings=self.link([HEADER,row])
                self.assertIsNone(result["lr_number"])
                self.assertTrue(warnings)

    def test_multiple_lr_not_selected(self):
        other=ROW.copy()
        other[3]="000124"
        other[6]=""
        result,_=self.link([HEADER,ROW,other])
        self.assertEqual(result["freight_detail_evidence"]["status"],"ambiguous")
        self.assertIsNone(result["lr_number"])

    def test_duplicate_priced_rows_not_summed(self):
        result,_=self.link([HEADER,ROW,ROW])
        self.assertIsNone(result["lr_number"])

    def test_footer_mismatch(self):
        footer=[""]*len(HEADER)
        footer[6]="2345.50"
        self.assertEqual(annex.parse_table([HEADER,ROW,footer])["status"],"inconsistent_footer")

    def test_native_conflict_is_not_overwritten(self):
        result,warnings=self.link([HEADER,ROW],lr_number="000124")
        self.assertEqual(result["lr_number"],"000124")
        self.assertEqual(result["freight_detail_evidence"]["status"],"conflict")
        self.assertTrue(warnings)

    def test_native_field_conflicts_not_repaired(self):
        result,_=self.link([HEADER,ROW],conflicting_fields=["lr_number"])
        self.assertIsNone(result["lr_number"])
        self.assertEqual(result["freight_detail_evidence"]["status"],"conflict")

    def test_gstin_role_mismatch(self):
        result,_=self.link([HEADER,ROW],customer_gstin="09BBBBB1111B1Z1")
        self.assertIsNone(result["lr_number"])

    def test_wrong_header(self):
        header=HEADER.copy()
        header[7]="GST"
        self.assertIsNone(annex.parse_table([header,ROW]))

    def test_missing_field_no_link(self):
        result,_=self.link([HEADER,ROW],po_number=None)
        self.assertIsNone(result["lr_number"])

    def test_unconfirmed_amount_basis_no_link(self):
        result,_=self.link([HEADER,ROW],amount_basis=None)
        self.assertIsNone(result["lr_number"])

    def test_assessment_rejects_annex_conflict(self):
        from agentic_validation.assessment import assess_fields, FreightExpected
        expected=FreightExpected(invoice_number="FREIGHT-100", po_number="5000001234",
            lr_number="000123", freight_amount="1234.50", vendor_code="V1", site_code="S1")
        result={"success": True, "invoice": main_invoice(lr_number="000123",
            freight_detail_evidence={"status":"conflict"}),
            "invoice_digital_signature":{"signature_present":True},
            "lr":{"lr_number":"000123"}, "lr_number_match":{"exact_match":True}}
        self.assertEqual(assess_fields(result,expected)["status"],"invalid")

    def test_native_pipeline_and_signature_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"synthetic.pdf"
            with pymupdf.open() as doc:
                p=doc.new_page(width=950,height=600)
                for idx,line in enumerate(["EXAMPLE TRANSPORT - FREIGHT SERVICES", "Tax Invoice", "Invoice No: FREIGHT-100",
                    "Invoice Date: 19-Nov-26", "PO No: 5000001234", "GST No: "+GST,
                    "Taxable Value: 1234.50"]):
                    p.insert_text((30,40+idx*24),line,fontsize=11)
                p=doc.new_page(width=950,height=600)
                draw_table(p,[HEADER,ROW])
                doc.save(path)
                self.assertEqual(native_invoice_report(doc,4)["freight_detail_status"],"linked")
            with patch.object(pipeline.config,"LOCAL_EVIDENCE",False), \
                 patch.object(pipeline.config,"NATIVE_OCR_FALLBACK",False), \
                 patch.object(pipeline,"timed_ocr",side_effect=AssertionError("Native pages must not call OCR")), \
                 patch.object(pipeline,"inspect_pdf_signature",return_value={}) as signature:
                result=pipeline.extract(path)
            self.assertEqual(result["invoice"]["lr_number"],"000123")
            self.assertEqual(result["invoice_pages"],[1])
            self.assertEqual(result["freight_detail_pages"],[2])
            self.assertEqual(result["lr_pages"],[])
            self.assertFalse(result["lr_number_match"]["exact_match"])
            signature.assert_called_once_with(path,[1])

    def test_annex_before_invoice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"reordered.pdf"
            with pymupdf.open() as doc:
                p=doc.new_page(width=950,height=600)
                draw_table(p,[HEADER,ROW])
                p=doc.new_page(width=950,height=600)
                for idx,line in enumerate(["EXAMPLE TRANSPORT - FREIGHT SERVICES","Tax Invoice",
                    "Invoice No: FREIGHT-100","Invoice Date: 19-Nov-26","PO No: 5000001234",
                    "GST No: "+GST,"Taxable Value: 1234.50"]):
                    p.insert_text((30,40+idx*24),line,fontsize=11)
                doc.save(path)
            with patch.object(pipeline.config,"LOCAL_EVIDENCE",False), \
                 patch.object(pipeline.config,"NATIVE_OCR_FALLBACK",False), \
                 patch.object(pipeline,"timed_ocr",side_effect=AssertionError("Unexpected OCR")), \
                 patch.object(pipeline,"inspect_pdf_signature",return_value={}) as signature:
                result=pipeline.extract(path)
            self.assertEqual(result["invoice"]["lr_number"],"000123")
            self.assertEqual(result["invoice_pages"],[2])
            self.assertEqual(result["freight_detail_pages"],[1])
            self.assertFalse(result["lr_number_match"]["exact_match"])
            signature.assert_called_once_with(path,[2])
