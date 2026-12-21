"""Synthetic layouts exercise shared native PDF geometry without client data."""
import unittest

import pymupdf

from agentic_validation import spatial_extractor as spatial
from agentic_validation.layout import extract_layout


class NativeGeometryTests(unittest.TestCase):
    def parse(self, lines, rotation=0):
        with pymupdf.open() as doc:
            page = doc.new_page(width=840,height=840)
            for x,y,text in lines:
                if rotation==90:
                    x,y=y,840-x
                elif rotation==180:
                    x,y=840-x,840-y
                elif rotation==270:
                    x,y=840-y,x
                page.insert_text((x,y),text,fontsize=10,rotate=rotation)
            return spatial.parse_native(page)

    def test_rotated_native_cardinal_directions(self):
        for angle in (0,90,180,270):
            with self.subTest(angle=angle):
                result=self.parse([(40,40,"Tax Invoice"),(40,65,"Invoice No: TEST-123"),
                    (400,65,"Invoice Date: 19-Nov-26"),(40,90,"PO No: 5000000001"),
                    (400,90,"LR No: 1234567"),(40,115,"Taxable Value: 1,000.00")],angle)
                self.assertEqual(result["fields"]["invoice_number"],"TEST-123")
                self.assertEqual(result["fields"]["invoice_date"],"2026-11-19")
                self.assertEqual(result["fields"]["lr_number"],"1234567")
                self.assertEqual(result["fields"]["amount"],"1000.00")
                self.assertEqual(result["native_text_rotation_degrees"],(-angle)%360)
                self.assertEqual(result["evidence"]["invoice_number"][0]["source"],
                                 "native_pdf_oriented_points" if angle else "native_pdf_points")

    def test_rotated_page_with_rotated_text(self):
        with pymupdf.open() as doc:
            page=doc.new_page(width=600,height=800)
            page.insert_text((60,700),"Invoice No: SYNTH-123",rotate=90)
            page.insert_text((80,700),"Taxable Amount: 1200.00",rotate=90)
            page.set_rotation(90)
            result=spatial.parse_native(page)
            self.assertEqual(result["fields"].get("invoice_number"),"SYNTH-123")
            self.assertEqual(result["fields"].get("amount"),"1200.00")

    def test_legacy_layout_rotated(self):
        with pymupdf.open() as doc:
            page=doc.new_page(width=600,height=600)
            page.insert_text((70,500),"Total: 1,180.00",rotate=90)
            page.insert_text((90,500),"Taxable Value: 1,000.00",rotate=90)
            self.assertEqual(extract_layout(page).get("amount"),"1000.00")

    def test_boxed_invoice_with_unrelated_labels_on_value_row(self):
        result=self.parse([(30,70,"Address"),(290,70,"Invoice No."),(420,70,"Dated"),
            (30,84,"Building No: 21"),(290,84,"INV/123-26"),(420,84,"19-Nov-26"),
            (290,110,"Buyer's Order No."),(420,110,"Dated"),(290,124,"5000000001"),
            (420,124,"18-Nov-26")])
        self.assertEqual(result["fields"].get("invoice_number"),"INV/123-26")
        self.assertEqual(result["fields"].get("invoice_date"),"2026-11-19")

    def test_numeric_neighbor_label_inside_cell_rejected(self):
        result=self.parse([(30,70,"Invoice No."),(200,70,"Dated"),(30,84,"PO No: 5000000001"),
                           (200,84,"19-Nov-26")])
        self.assertIsNone(result["fields"].get("invoice_number"))
        self.assertIsNone(result["fields"].get("invoice_date"))

    def test_stacked_header_date(self):
        result=self.parse([(30,80,"Customer Name: Demo"),(410,80,"Bill No Invoice No: INV-123"),
                           (30,95,"Origin: Delhi"),(410,95,"Date: 19 Nov 2026"),
                           (410,120,"PO No: 5000000001"),(410,137,"Dated: 18-Nov-26")])
        self.assertEqual(result["fields"].get("invoice_date"),"2026-11-19")

    def test_stacked_order_date_not_invoice_date(self):
        result=self.parse([(410,80,"PO No: 5000000001"),(410,95,"Date: 19 Nov 2026")])
        self.assertIsNone(result["fields"].get("invoice_date"))

    def test_compact_transport_headers(self):
        result=self.parse([(40,40,"Bill No: INV-100"),(40,100,"Sr No"),(95,100,"LRNO"),(200,100,"LRDate"),
                           (350,100,"PONO"),(500,100,"Freight"),(40,120,"1"),(95,120,"1234567"),
                           (200,120,"19/11/26"),(350,120,"5000000001"),(500,120,"1000.00")])
        self.assertEqual(result["fields"].get("lr_number"),"1234567")
        self.assertEqual(result["fields"].get("lr_date"),"2026-11-19")
        self.assertEqual(result["fields"].get("po_number"),"5000000001")
        self.assertIsNone(result["fields"].get("amount"))

    def test_wrapped_taxable_header_with_transport_columns_below(self):
        result=self.parse([(40,40,"Invoice No: INV-100"),(500,90,"Taxable"),(620,90,"CGST"),
                           (40,102,"Sr No"),(90,102,"LR No"),(250,102,"PO No"),
                           (500,102,"Value"),(620,102,"Amount"),(740,102,"Grand Total"),
                           (40,120,"1"),(90,120,"1234567"),(250,120,"5000000001"),
                           (500,120,"1000.00"),(620,120,"90.00"),(740,120,"1180.00")])
        self.assertEqual(result["fields"].get("amount"),"1000.00")
        self.assertEqual(result["fields"].get("po_number"),"5000000001")
        self.assertEqual(result["fields"].get("gross_amount"),"1180.00")

    def tax_rows(self, total="14,000.00"):
        return [(120,40,"HSN/SAC"),(250,40,"Taxable Value"),(445,40,"Total Tax Amount"),
                (320,53,"Rate"),(370,53,"Amount"),
                (120,68,"996791"),(250,68,"14,000.00"),(370,68,"2,520.00"),
                (445,68,"2,520.00"),(200,82,"Total"),(250,82,total),(445,82,"2,520.00")]

    def test_hsn_tax_summary_reconciled(self):
        result=self.parse(self.tax_rows())
        self.assertEqual(result["fields"].get("amount"),"14000.00")
        self.assertTrue(any(x["method"]=="hsn_taxable_summary_total" for x in result["evidence"]["amount"]))

    def test_hsn_tax_summary_mismatch_not_promoted(self):
        result=self.parse(self.tax_rows("14,001.00"))
        self.assertFalse(any(x["method"]=="hsn_taxable_summary_total" for x in result["evidence"].get("amount",[])))
        self.assertIsNone(result["fields"].get("amount"))

    def test_hsn_tax_summary_no_total_not_promoted(self):
        result=self.parse(self.tax_rows()[:-3])
        self.assertIsNone(result["fields"].get("amount"))

    def test_taxable_summary_wrapped_heading(self):
        lines=[(98,40,"HSN/SAC"),(220,40,"Taxable"),(308,40,"CGST"),(485,40,"Total"),
               (229,53,"Value"),(281,53,"Rate"),(326,53,"Amount"),(481,53,"Tax Amount"),
               (40,68,"996791"),(235,68,"1000.00"),(344,68,"90.00"),(501,68,"180.00"),
               (184,82,"Total"),(235,82,"1000.00"),(344,82,"90.00"),(501,82,"180.00")]
        result=self.parse(lines)
        self.assertEqual(result["fields"].get("amount"),"1000.00")

    def test_tax_total_without_taxable_header_not_promoted(self):
        result=self.parse([(120,40,"HSN/SAC"),(250,40,"Amount"),(445,40,"Total Tax Amount"),
                           (120,68,"996791"),(250,68,"14000.00"),(445,68,"2520.00"),
                           (200,82,"Total"),(250,82,"14000.00"),(445,82,"2520.00")])
        self.assertIsNone(result["fields"].get("amount"))
