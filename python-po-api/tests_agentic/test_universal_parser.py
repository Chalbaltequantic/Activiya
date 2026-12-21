import unittest
import pymupdf

from agentic_validation import fields, pipeline
from agentic_validation.layout import extract_layout
from agentic_validation.lr_layout import candidate, confirm_crop


def box(text, x, y, w, h, score=.98):
    return {"text": text, "score": score,
            "polygon": [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]}


class UniversalParserTests(unittest.TestCase):
    def test_common_labels_across_vendor_names(self):
        for name in ("Test Transport A", "Completely Different Carrier", ""):
            text = "\n".join([name, "Tax Invoice", "Invoice Number: INV-0001",
                "Purchase Order Number: PO-100234", "Lorry Receipt No.: LR-000123",
                "Basic Freight: INR 1,234.50", "Grand Total: Rs. 1,456.71"])
            data = fields.invoice_fields(text)
            self.assertEqual(data["invoice_number"], "INV-0001")
            self.assertEqual(data["po_number"], "PO-100234")
            self.assertEqual(data["lr_number"], "LR-000123")
            self.assertEqual(data["amount"], "1234.50")
            self.assertEqual(data["gross_amount"], "1456.71")

    def test_new_layout_with_reordered_columns(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            for x, value in ((30, "Sr"), (60, "Purchase Order No."), (200, "LR No."),
                             (300, "Date"), (400, "Amount")):
                page.insert_text((x, 100), value)
            for x, value in ((30, "1"), (60, "PO-009876"), (200, "LR-12345"),
                             (300, "14/12/26"), (400, "1234.50")):
                page.insert_text((x, 120), value)
            data = extract_layout(page)
            self.assertEqual(data["po_number"], "PO-009876")
            self.assertEqual(data["lr_number"], "LR-12345")

    def test_multiple_table_rows_not_guessed(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            for x, value in ((30, "Sr"), (60, "PO No."), (200, "LR No."), (300, "Date")):
                page.insert_text((x, 100), value)
            for y, serial in ((120, "LR-12345"), (140, "LR-54321")):
                for x, value in ((30, "1"), (60, "PO-009876"), (200, serial), (300, "14/12/26")):
                    page.insert_text((x, y), value)
            data = extract_layout(page)
            self.assertNotIn("lr_number", data)
            self.assertIn("lr_number", data["conflicting_fields"])

    def test_abbreviated_label_without_vendor_name(self):
        data = [box("N.No.:", 70, 180, 150, 45),
                box("9876543", 310, 175, 220, 60),
                box("F.M.No.:", 650, 200, 120, 35),
                box("Description (Said To Contain)", 400, 600, 400, 35)]
        role, parsed = pipeline.classify_scan(data)
        self.assertEqual(role, "lr")
        self.assertEqual(parsed["lr_number"], "9876543")
        self.assertEqual(parsed["method"], "serial_label_geometry")

    def test_unknown_abbreviated_label_without_form_context(self):
        data = [box("N.No.:", 70, 180, 150, 45), box("9876543", 310, 175, 220, 60)]
        role, parsed = pipeline.classify_scan(data)
        self.assertEqual(role, "unknown")
        self.assertIsNone(parsed["lr_number"])

    def test_explicit_split_label_alphanumeric(self):
        data = [box("Consignment Note", 30, 20, 220, 30),
                box("CN No.", 30, 100, 100, 40),
                box("CN-48123", 150, 100, 130, 40)]
        parsed = candidate(data, .90)
        self.assertEqual(parsed["lr_number"], "CN-48123")
        self.assertEqual(parsed["method"], "serial_label_geometry")
        self.assertEqual(confirm_crop([box("CN-48123", 0, 0, 120, 40)], .90, False), "CN-48123")

    def test_conflicting_explicit_lr_labels_not_overridden(self):
        data = [box("Consignment Note", 30, 20, 220, 30),
                box("LR No.: 111111", 30, 100, 200, 30),
                box("CN No.: 222222", 30, 160, 200, 30),
                box("CN No.", 30, 220, 100, 40),
                box("111111", 150, 220, 130, 40)]
        self.assertIsNone(candidate(data, .90)["lr_number"])

    def test_invoice_is_not_independent_lr(self):
        data = [box("Tax Invoice", 30, 20, 220, 30),
                box("LR No.: 111111", 30, 100, 200, 30)]
        self.assertIsNone(candidate(data, .90)["lr_number"])

    def test_conflicting_amounts(self):
        result = fields.invoice_fields("Tax Invoice\nBill No.: INV-123\nTaxable Value: 1234.50\nFreight Amount: 4321.00")
        self.assertIsNone(result["amount"])
        self.assertIn("amount", result["conflicting_fields"])

    def test_continuation_with_lr_column(self):
        text = "\n".join(["Page 2 / 2 - Invoice No: INV-123", "LR No", "LR Date",
                          "Origin", "Destination", "Rate", "Amount", "1234567", "14-12-2026"])
        self.assertEqual(fields.classify(text), "invoice")
        self.assertEqual(fields.invoice_fields(text)["lr_number"], "1234567")

    def test_explicit_serial_beneath_label(self):
        data = [box("Lorry Receipt", 30, 20, 220, 30),
                box("LR No.", 30, 100, 100, 30),
                box("LR-48123", 32, 137, 120, 40)]
        self.assertEqual(candidate(data, .90)["lr_number"], "LR-48123")

    def test_unrelated_number_on_following_ocr_line_not_used(self):
        data = [box("Consignment Note", 30, 20, 220, 30),
                box("CN No.:", 30, 100, 100, 30),
                box("1234567", 500, 650, 130, 40)]
        self.assertIsNone(candidate(data, .90)["lr_number"])

    def test_native_conflict_not_filled_by_geometry(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((30, 100), "Taxable Value: 1234.50")
            page.insert_text((30, 120), "Freight Amount: 4321.00")
            data = pipeline.invoice_data(page, page.get_text(), "", True, {"page": 1}, [])
            self.assertIsNone(data["amount"])
