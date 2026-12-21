import base64
import io
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pymupdf
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

from agentic_validation import api, config, pipeline
from agentic_validation.assessment import FreightExpected, assess_fields, reference_scores
from agentic_validation.offline_signature import parse_pdfsig
from agentic_validation.stamp_evidence import StampEvidenceArchive
from test_evidence_export import line
import test_pipeline


class AssessmentTests(unittest.TestCase):
    def expected(self):
        return FreightExpected(invoice_number="INV1",po_number="500123",lr_number="00123",
                               freight_amount="100.00",vendor_code="V1",site_code="S1")

    def data(self):
        return {"success":True,"invoice":{"invoice_number":"INV1","po_number":"500123",
                 "lr_number":"00123","amount":"100","amount_basis":"taxable_value","gross_amount":"118","tax_evidence":{"values":{"igst_amount":"18.00"},"conflicts":[]},"gstins_found":["07AAAAA0000A1Z0","09BBBBB0000B1Z0"]},
                "invoice_digital_signature":{"signature_present":True},
                "lr":{"lr_number":"00123"},"lr_number_match":{"exact_match":True}}

    def test_six_fields_pass(self):
        self.assertEqual(assess_fields(self.data(),self.expected())["status"],"valid")

    def test_every_mandatory_check_blocks(self):
        for key,value in (("invoice_number","INV2"),("po_number","500124"),("lr_number","123"),
                          ("amount","100.01"),("amount",None),("amount_basis","gross_total"),("gstins_found",[])):
            with self.subTest(key=key):
                data=self.data()
                data["invoice"][key]=value
                self.assertEqual(assess_fields(data,self.expected())["status"],"invalid")
        data=self.data()
        data["invoice_digital_signature"]["signature_present"]=False
        self.assertEqual(assess_fields(data,self.expected())["status"],"valid")
        data=self.data()
        data["lr"]["lr_number"]="123"
        self.assertEqual(assess_fields(data,self.expected())["status"],"invalid")

    def test_grand_total_and_tax_evidence_are_not_validation_conditions(self):
        for gross in (None, "118.01", "200"):
            with self.subTest(gross=gross):
                data = self.data()
                data["invoice"]["gross_amount"] = gross
                del data["invoice"]["tax_evidence"]
                data["invoice"]["conflicting_fields"] = ["gross_amount"]
                result = assess_fields(data, self.expected())
                self.assertEqual(result["status"], "valid")
                self.assertNotIn("gross_amount", result["checks"])
        data = self.data()
        data["invoice"]["tax_evidence"]["conflicts"] = ["igst_amount"]
        self.assertEqual(assess_fields(data, self.expected())["status"], "valid")

    def test_missing_or_unconfirmed_taxable_amount_fails_even_if_grand_total_matches(self):
        for basis in (None, "gross_total"):
            data = self.data()
            data["invoice"]["amount_basis"] = basis
            data["invoice"]["gross_amount"] = "100"
            self.assertEqual(assess_fields(data, self.expected())["status"], "invalid")
        data = self.data()
        data["invoice"]["amount"] = None
        data["invoice"]["gross_amount"] = "100"
        self.assertEqual(assess_fields(data, self.expected())["status"], "invalid")
        data = self.data()
        data["invoice"]["conflicting_fields"] = ["amount"]
        self.assertEqual(assess_fields(data, self.expected())["status"], "invalid")

    def test_single_gstin_remains_invalid(self):
        data = self.data()
        data["invoice"]["gstins_found"] = ["07AAAAA0000A1Z0"] * 2
        self.assertEqual(assess_fields(data, self.expected())["status"], "invalid")

    def test_reference_ranking_not_authentication(self):
        with tempfile.TemporaryDirectory() as folder:
            ref=Path(folder)/"vendor"/"V1"
            ref.mkdir(parents=True)
            image=Image.new("RGB",(150,150),"white")
            ImageDraw.Draw(image).ellipse((25,25,125,125),outline="blue",width=8)
            image.save(ref/"stamp.png")
            archive=StampEvidenceArchive()
            archive.add_image("stamps/example.png", image,"stamp_candidate")
            with patch.object(config,"STAMP_REFERENCE_DIR",folder):
                scores=reference_scores(archive,self.expected())
            self.assertEqual(scores["status"],"ranked_candidates_only")
            self.assertEqual(scores["matches"][0]["similarity"],1.0)
            self.assertIn("not proof",scores["note"])

    def test_pdfsig_integrity_is_not_certificate_trust(self):
        raw="""Digital Signature Info of: sample.pdf
Signature #1:
  - Signature Field Name: Sig1
  - Total document signed
  - Signature Validation: Signature is Valid.
"""
        outcome=parse_pdfsig(raw,["Sig1"])
        self.assertEqual(outcome["status"],"integrity_valid")
        self.assertEqual(outcome["certificate_trust"],"not_verified")
        self.assertEqual(parse_pdfsig(raw.replace("Total document signed","Not total document signed"),["Sig1"])["status"],"not_verified")
        self.assertEqual(parse_pdfsig(raw.replace("Signature is Valid.","Digest Mismatch."),["Sig1"])["status"],"integrity_failed")
        self.assertEqual(parse_pdfsig(raw,["Other"])["status"],"unavailable")

    def test_local_certificate_status_and_complete_signature_set(self):
        raw = ("Signature #1:\n  - Signature Field Name: Sig1\n"
               "  - Total document signed\n  - Signature Validation: Signature is Valid.\n"
               "  - Certificate Validation: Certificate is Trusted.\n")
        self.assertEqual(parse_pdfsig(raw, ["Sig1"])["certificate_trust"], "locally_trusted")
        self.assertFalse(parse_pdfsig(raw, ["Sig1"])["online_revocation_checked"])
        self.assertEqual(parse_pdfsig(raw, ["Sig1","Sig2"])["status"], "not_verified")
        self.assertEqual(parse_pdfsig(raw, ["Sig1","Sig2"])["certificate_trust"], "not_verified")
        self.assertEqual(parse_pdfsig(raw.replace("Certificate is Trusted.", "Certificate has expired."), ["Sig1"])["certificate_trust"], "invalid")

    def test_api_assessment_runs_once_and_produces_archive(self):
        fixture=test_pipeline.PilotTests()
        fixture.setUp()
        try:
            lr=[line("Lorry Receipt"),line("LR No.: 1237890")]
            email=[line("From: approved@example.test"),line("Subject: Delivery"),
                   line("LR 1237890 delivered and confirmed.")]
            def ocr(image,page,phase):
                return lr if page==2 else email if page==3 else []
            expected={"invoice_number":"987654321","po_number":"5000088899","lr_number":"1237890","freight_amount":"13954.00"}
            with patch.object(api,"initialize_model"),patch.object(config,"API_KEY","test-key"), \
                 patch.object(pipeline,"timed_ocr",side_effect=ocr),patch.object(config,"PDFSIG_ENABLED",False):
                with TestClient(api.app) as client:
                    response=client.post("/api/agentic-freight/assess",
                       files={"invoice":("sample.pdf",fixture.path.read_bytes(),"application/pdf")},
                       data={"expected":json.dumps(expected)},headers={"X-API-Key":"test-key"})
                    self.assertEqual(response.status_code,200)
                    result=response.json()
                    self.assertEqual(result["engine"],"agentic-v3.0.5")
                    self.assertEqual(result["field_validation"]["status"],"invalid")  # one GSTIN in fixture
                    self.assertTrue(result["field_validation"]["checks"]["independent_lr"])
                    zipped=base64.b64decode(result["evidence_archive_base64"])
                    self.assertEqual(sha256(zipped).hexdigest(),result["evidence_archive_sha256"])
                    with ZipFile(io.BytesIO(zipped)) as z:
                        self.assertIn("digital_signature.txt",z.namelist())
                        self.assertIn("manifest.json",z.namelist())
                    self.assertFalse(api.slot.locked())
        finally:
            fixture.tearDown()
