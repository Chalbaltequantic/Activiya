import tempfile
import unittest
from pathlib import Path
import pymupdf
from agentic_validation.gstin_roles import resolve_linked_roles
from agentic_validation.signature_checker import inspect_pdf_signature, merge_visible_ocr, visible_signature_details
from agentic_validation.freight_detail import link_invoice


VENDOR = "07ABCDE1234F1Z5"
CUSTOMER = "07PQRST5678K1Z6"


def example():
    return {"invoice_number": "INV-01", "po_number": "5000001234", "amount": "8045.00",
            "amount_basis": "spatial_taxable_value", "gstins_found": [CUSTOMER, VENDOR],
            "vendor_gstin": None, "customer_gstin": None,
            "additional_fields": {"pan_number": "ABCDE1234F"}}


def linked(data):
    row = {"po_number": "5000001234", "lr_number": "0001234", "lr_date": "2026-11-19",
           "customer_gstin": CUSTOMER, "amount": "8045.00", "table_row": 3}
    return link_invoice(data, [{"page": 2, "data": {"tables": [{"table": 1, "status": "read", "rows": [row]}]}}], [])


class LiveRefinementTests(unittest.TestCase):
    def test_linked_role_evidence_independent_of_master(self):
        result = resolve_linked_roles(linked(example()))
        self.assertEqual(result["customer_gstin"], CUSTOMER)
        self.assertEqual(result["vendor_gstin"], VENDOR)
        self.assertEqual(result["lr_number"], "0001234")
        self.assertEqual(result["amount"], "8045.00")
        self.assertEqual(result["freight_detail_evidence"]["status"], "linked")

    def test_no_pan_does_not_guess_vendor(self):
        data = example()
        data["additional_fields"] = {}
        result = resolve_linked_roles(linked(data))
        self.assertEqual(result["customer_gstin"], CUSTOMER)
        self.assertIsNone(result["vendor_gstin"])

    def test_multiple_remaining_gstins_not_assigned(self):
        data = example()
        data["gstins_found"].append("09ABCDE1234F1ZX")
        result = resolve_linked_roles(linked(data))
        self.assertIsNone(result["vendor_gstin"])
        self.assertEqual(result["customer_gstin"], CUSTOMER)

    def test_conflicting_customer_candidate_not_replaced(self):
        data = example()
        data["customer_gstin_candidate"] = VENDOR
        result = resolve_linked_roles(linked(data))
        self.assertIsNone(result["customer_gstin"])

    def test_unlinked_or_conflicting_document_not_assigned(self):
        data = linked(example())
        data["freight_detail_evidence"]["status"] = "unlinked"
        self.assertIsNone(resolve_linked_roles(data)["customer_gstin"])
        data = linked(example())
        data["conflicting_fields"] = ["vendor_gstin"]
        self.assertIsNone(resolve_linked_roles(data)["customer_gstin"])

    def test_visible_native_signature_is_not_embedded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invoice.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((20, 30), "Digitally signed by Example Person")
                doc.save(path)
            result = inspect_pdf_signature(path, [1])
            self.assertTrue(result["visible_signature_text"])
            self.assertFalse(result["signature_present"])
            self.assertEqual(result["signer_name"], "Example Person")

    def test_scanned_visible_signature(self):
        lines = [{"text": "Digitally signed by", "score": .96},
                 {"text": "EXAMPLE PERSON", "score": .95},
                 {"text": "Authorised Signatory", "score": .95}]
        result = merge_visible_ocr({"signature_present": False}, [(1, lines, "invoice_ocr")])
        self.assertTrue(result["visible_signature_text"])
        self.assertFalse(result["signature_present"])
        self.assertEqual(result["signer_name"], "EXAMPLE PERSON")
        self.assertEqual(result["visible_signature_page"], 1)

    def test_negative_and_generic_or_low_confidence_text(self):
        for text in ("Authorised Signatory", "Digital Signature", "Not digitally signed by Example Person"):
            self.assertFalse(visible_signature_details(text)["visible_signature_text"])
        result = merge_visible_ocr({}, [(1, [{"text":"Digitally signed by Example Person", "score": .4}], "ocr")])
        self.assertFalse(result.get("visible_signature_text", False))

    def test_support_signature_does_not_transfer_to_invoice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bundle.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((20, 30), "Invoice")
                doc.new_page().insert_text((20, 30), "Digitally signed by Other Person")
                doc.save(path)
            self.assertFalse(inspect_pdf_signature(path, [1])["visible_signature_text"])


if __name__ == "__main__":
    unittest.main()
