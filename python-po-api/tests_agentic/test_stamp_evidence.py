"""Compact stamp evidence tests using generated, non-client documents."""
import io
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import tempfile
import unittest
from unittest.mock import patch

import pymupdf
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

from agentic_validation import api, pipeline
from agentic_validation.local_evidence import inspect_scan
from agentic_validation.signature_checker import visible_signature_details
from agentic_validation.stamp_evidence import StampEvidenceArchive, page_signature
from agentic_validation.evidence_export import signature_widgets
from test_evidence_export import line
import test_pipeline


class StampEvidenceTests(unittest.TestCase):
    def test_only_stamp_images_saved_and_hash_matches(self):
        image = Image.new("RGB", (800, 600), "white")
        draw = ImageDraw.Draw(image)
        draw.ellipse((400,340,570,470), outline="blue", width=8)
        visual=inspect_scan(image,[],.90,image.crop,lambda *args: [])
        self.assertTrue(visual["stamp_candidate_regions"])
        visual["signature_candidate_regions"] = [{"box":[20,300,150,400]}]
        visual["pdf_signature_widgets"] = [{"box":[20,20,180,80],"field_name":"Signature","signed":True}]
        detail={"page":2,"classification":"lr","visual_evidence":visual,"native_text":"Digitally signed by EXAMPLE\nPERSON\nDate: 2026.12.02\n11:31:27 +05'30'"}
        archive=StampEvidenceArchive(source_hash="test")
        archive.add_page(None,image,detail)
        with ZipFile(io.BytesIO(archive.finish({"page_count":2}))) as z:
            self.assertIsNone(z.testzip())
            meta=json.loads(z.read("manifest.json"))
            self.assertTrue(meta["stamp_candidate_detected"])
            self.assertIsNone(meta["stamp_exists"])
            self.assertTrue(meta["digital_signature_exists"])
            self.assertEqual(meta["digital_signature_authenticity"],"not_verified")
            names=[n for n in z.namelist() if n.endswith(".png")]
            self.assertTrue(names)
            self.assertEqual(set(z.namelist()),set(names+["manifest.json","digital_signature.txt"]))
            self.assertTrue(all(n.startswith("stamps/") for n in names))
            for item in meta["pages"][0]["stamp_images"]:
                value=z.read(item["file"])
                self.assertEqual(item["sha256"],sha256(value).hexdigest())
                with Image.open(io.BytesIO(value)) as crop:
                    self.assertLess(crop.width,image.width)
                    self.assertLess(crop.height,image.height)
                    crop.verify()
            self.assertIn("EXAMPLE PERSON",z.read("digital_signature.txt").decode())

    def test_signature_text_not_signed_widget(self):
        text=visible_signature_details("Digitally signed by EXAMPLE\nPERSON\nDate: 2026.12.02\n11:31:27 +05'30'")
        self.assertEqual(text["signer_name"],"EXAMPLE PERSON")
        self.assertEqual(text["signed_at"],"2026-12-02T11:31:27")
        self.assertIn("+05'30'",text["signature_text"])
        signature=page_signature({"visual_evidence":{"pdf_signature_widgets":[]},"native_text":text["signature_text"]})
        self.assertFalse(signature["digital_signature_exists"])
        self.assertEqual(signature["digital_signature_status"],"visible_text_only")
        self.assertFalse(visible_signature_details("Authorised Signatory")["visible_signature_text"])

    def test_pdf_signature_metadata_from_optional_dictionary(self):
        with pymupdf.open() as doc:
            page=doc.new_page()
            widget=pymupdf.Widget()
            widget.field_name="Signature"
            widget.field_type=pymupdf.PDF_WIDGET_TYPE_SIGNATURE
            widget.rect=pymupdf.Rect(50,100,150,160)
            page.add_widget(widget)
            page=doc.reload_page(page)
            widget=next(page.widgets())
            xref=doc.get_new_xref()
            # This is a synthetic dictionary, not a real cryptographic signature.
            doc.update_object(xref,"<< /Type /Sig /Name (Example Person) /M (D:20261202113127+05'30') >>")
            doc.xref_set_key(widget.xref,"V",f"{xref} 0 R")
            info=signature_widgets(page,pipeline.render(page))[0]
            self.assertEqual(info["declared_signer_name"],"Example Person")
            self.assertEqual(info["declared_signing_time"],"D:20261202113127+05'30'")
            self.assertEqual(info["authenticity"],"not_verified")

    def test_signature_field_crop_not_exported_as_stamp(self):
        image=Image.new("RGB",(800,600),"white")
        visual={"status":"local_candidates","stamp_candidate_regions":[{"box":[100,300,200,400]}],
                "pdf_signature_widgets":[{"box":[90,290,220,420],"signed":True,"field_name":"Signature"}]}
        archive=StampEvidenceArchive()
        archive.add_page(None,image,{"page":1,"classification":"invoice","visual_evidence":visual})
        self.assertFalse(archive.pages[0]["stamp_candidate_detected"])
        self.assertIsNone(archive.pages[0]["stamp_exists"])
        self.assertFalse(archive.files)

    def test_unavailable_page_is_not_negative(self):
        archive=StampEvidenceArchive()
        with ZipFile(io.BytesIO(archive.finish({"page_count":1,"page_details":{"combined_file":[
            {"page":1,"classification":"unknown","visual_evidence":{"status":"unavailable"}}]}}))) as z:
            manifest=json.loads(z.read("manifest.json"))
            self.assertIsNone(manifest["stamp_candidate_detected"])
            self.assertIsNone(manifest["digital_signature_exists"])
            self.assertEqual(manifest["pages"][0]["stamp_status"],"unavailable")

    def test_default_endpoint_stamps_only(self):
        fixture=test_pipeline.PilotTests()
        fixture.setUp()
        try:
            # Draw a coloured candidate on the LR page of a synthetic invoice.
            stamped=Path(fixture.tmp.name)/"stamped.pdf"
            with pymupdf.open(fixture.path) as doc:
                doc[1].draw_oval(pymupdf.Rect(320,450,430,545),color=(0,0,1),width=4)
                doc.save(stamped)
            lr=[line("Lorry Receipt"),line("LR No.: 1237890")]
            email=[line("From: approved@example.test"),line("Subject: Delivery"),
                   line("LR 1237890 delivered and confirmed.")]
            def ocr(image,page,phase):
                if phase=="possible stamp crop":
                    return []
                return lr if page==2 else email if page==3 else []
            with patch.object(api,"initialize_model"), patch.object(pipeline.config,"LOCAL_EVIDENCE",False), \
                 patch.object(api.config,"API_KEY","test-key"),patch.object(pipeline,"timed_ocr",side_effect=ocr):
                with TestClient(api.app) as client:
                    response=client.post("/api/agentic-freight/evidence",
                        files={"invoice":("sample.pdf",stamped.read_bytes(),"application/pdf")},
                        headers={"X-API-Key":"test-key"})
                    self.assertEqual(response.status_code,200)
                    self.assertEqual(response.headers["cache-control"],"no-store")
                with ZipFile(io.BytesIO(response.content)) as z:
                    meta=json.loads(z.read("manifest.json"))
                    self.assertEqual(meta["source_pdf_sha256"],sha256(stamped.read_bytes()).hexdigest())
                    self.assertEqual(meta["page_count"],3)
                    self.assertTrue(meta["stamp_candidate_detected"])
                    self.assertFalse(meta["digital_signature_exists"])
                    self.assertTrue(any(n.startswith("stamps/page_002_lr_candidate") for n in z.namelist()))
                    self.assertNotIn("result.json",z.namelist())
                    self.assertFalse(any(n.endswith(".jpg") for n in z.namelist()))
        finally:
            fixture.tearDown()
