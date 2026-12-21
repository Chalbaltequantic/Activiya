import unittest
from unittest.mock import patch
from agentic_validation import fields, pipeline
from agentic_validation.receiving import read_receiving
from agentic_validation.validation import Expected, validate
import test_pipeline


class ReceivingTests(unittest.TestCase):
    def test_register_candidate_is_not_proof(self):
        text = "Out-1234/26\n1234/26\nCITY"
        result = read_receiving(text, {"status": "disabled"})
        self.assertEqual(result["outward_reference_candidate"], "1234/26")
        self.assertIsNone(result["lr_number"])
        self.assertIsNone(result["receiving_date"])
        self.assertEqual(fields.classify(text), "unknown")

    def test_explicit_fields(self):
        text = "Goods Received\nLR No.: 9876543\nReceived on: 13/09/26\nReceived by: Test Receiver"
        result = read_receiving(text, {"status": "disabled"})
        self.assertEqual(result["lr_number"], "9876543")
        self.assertEqual(result["receiving_date"], "2026-09-13")
        self.assertEqual(result["receiver_name_candidate"], "Test Receiver")
        self.assertEqual(fields.classify(text), "receiving")

    def test_receiving_policy_does_not_require_email(self):
        expected = Expected(invoice_number="TEST-1", po_number="123456", lr_number="9876543",
                            freight_amount="100.00", supporting_document_type="receiving")
        data = {"warnings": [], "invoice": {"invoice_number":"TEST-1","po_number":"123456","lr_number":"9876543",
                                             "amount":"100", "gstins_found":["07AAAAA0000A1Z0"]},
                "lr":{"lr_number":"9876543"}, "lr_number_match":{"exact_match":True},
                "checks":{"invoice_signature":"present","lr_stamp":"present","lr_signature":"present"},
                "confirmation_email":{}, "supporting_document_type":"receiving",
                "receiving_document":{"lr_number":"9876543","stamp_visible":"present","signature_visible":"present"}}
        result = validate(data, expected)
        self.assertEqual(result["candidate_status"],"valid")
        self.assertFalse(result["approval_allowed"])
        data["receiving_document"]["lr_number"] = None
        data["receiving_document"]["outward_reference_candidate"] = "1234/26"
        result = validate(data, expected)
        self.assertEqual(result["status"],"invalid")
        self.assertFalse(any("sender" in reason.lower() for reason in result["reasons"]))

    def test_receiving_pipeline_unknown_keeps_candidate(self):
        fixture = test_pipeline.PilotTests()
        fixture.setUp()
        try:
            def lines(*values):
                return [{"text": x, "score": .99, "polygon": [[0,0],[1,0],[1,1],[0,1]]} for x in values]
            scan = lines("Lorry Receipt","LR No.: 1237890")
            third = lines("Out-1234/26","1234/26","CITY")
            with patch.object(pipeline,"recognize",side_effect=[scan,scan,third]), patch.object(pipeline.config,"VISION",False):
                result = pipeline.extract(fixture.path, "receiving")
            self.assertEqual(result["supporting_document_type"],"receiving_candidate")
            self.assertEqual(result["receiving_document"]["outward_reference_candidate"],"1234/26")
            self.assertEqual(result["confirmation_email"],{})
            self.assertEqual(result["receiving_pages"],[3])
            self.assertTrue(any("page type not confirmed" in warning for warning in result["warnings"]))
        finally:
            fixture.tearDown()


if __name__ == "__main__":
    unittest.main()
