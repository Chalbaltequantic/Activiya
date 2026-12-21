import json
import unittest
import pymupdf
from agentic_validation.native_layout_probe import inspect_page


class ProbeTests(unittest.TestCase):
    def test_probe_excludes_document_values(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((30,40), "Tax Invoice")
            page.insert_text((30,70), "Invoice No: PRIVATE1234")
            page.insert_text((30,100), "Invoice Date: 19-Nov-26")
            page.insert_text((30,130), "GSTIN: 07ABCDE1234F1Z5")
            page.insert_text((30,160), "Confidential Company")
            data = inspect_page(page,1)
            serialized = json.dumps(data)
            for value in ("PRIVATE1234", "19-Nov-26", "07ABCDE1234F1Z5", "Confidential Company"):
                self.assertNotIn(value, serialized)
            self.assertIn("invoice number" if "invoice number" in serialized else "invoice no", serialized)
            self.assertIn("invoice_number", data["filled_fields"])

    def test_summary_omits_values_and_rows(self):
        with pymupdf.open() as doc:
            page=doc.new_page()
            page.insert_text((30,40),"Invoice No: PRIVATE5678")
            data=inspect_page(page,1,summary_only=True)
            self.assertNotIn("rows",data)
            self.assertNotIn("PRIVATE5678",json.dumps(data))
            self.assertIn("invoice_number",data["filled_fields"])
            self.assertIn("invoice_number",data["field_methods"])
