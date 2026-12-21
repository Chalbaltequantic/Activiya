import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agentic_validation import batch_test


class BatchTests(unittest.TestCase):
    def test_sequential_errors_do_not_stop_other_files(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            source=root/"input"
            source.mkdir()
            (source/"a.pdf").write_bytes(b"fixture")
            (source/"b.pdf").write_bytes(b"fixture")
            (source/"notes.txt").write_text("not a pdf")
            with patch.object(batch_test,"extract",side_effect=[RuntimeError(),{"success":True,"status":"review_required","invoice":{}}]):
                report=batch_test.run(source,root/"output")
            self.assertEqual(len(report),2)
            self.assertEqual(report[0]["status"],"execution_error")
            self.assertTrue(report[1]["success"])
            self.assertEqual(json.loads((root/"output"/"summary.json").read_text()),report)
            self.assertTrue((root/"output"/"002_result.json").is_file())
            with self.assertRaises(ValueError):
                batch_test.run(source,root/"output")

    def test_redacted_summary_omits_source_data(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            source=root/"input"
            source.mkdir()
            (source/"PRIVATE_FILENAME.pdf").write_bytes(b"fixture")
            secret="PRIVATE_VALUE"
            result={"success":True,"status":"review_required",
                    "invoice":{"invoice_number":secret,"gstins_found":[secret]},
                    "warnings":[secret],"lr":{"lr_number":secret},
                    "page_details":{"combined_file":[{"page":1,
                    "native_ocr_fallback":{"status":"filled","filled_fields":["lr_number"],
                    "ocr_evidence":secret}}]}}
            with patch.object(batch_test,"extract",return_value=result):
                batch_test.run(source,root/"output",redacted_summary=True)
            raw=(root/"output"/"redacted_summary.json").read_text()
            self.assertNotIn("PRIVATE",raw)
            report=json.loads(raw)[0]
            self.assertTrue(report["fields_present"]["invoice_number"])
            self.assertEqual(report["gstin_count"],1)
            self.assertEqual(report["native_fallback"][0]["filled_fields"],["lr_number"])
