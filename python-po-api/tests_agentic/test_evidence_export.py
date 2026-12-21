"""Synthetic checks for private evidence export; no customer PDFs or model inference."""
import io
import json
import unittest
from zipfile import ZipFile
from unittest.mock import patch

import pymupdf
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

from agentic_validation import api, pipeline
from agentic_validation.evidence_export import EvidenceArchive, pixel_box, signature_widgets
from agentic_validation.local_evidence import inspect_scan, presence_summary, residual_ink_regions
import test_pipeline


def line(text, box=(20,20,140,50)):
    x1,y1,x2,y2 = box
    return {"text":text,"score":.99,"polygon":[[x1,y1],[x2,y1],[x2,y2],[x1,y2]]}


class EvidenceExportTests(unittest.TestCase):
    def test_blank_and_printed_labels_not_presence(self):
        image = Image.new("RGB", (800,600), "white")
        result = inspect_scan(image, [line("Stamp"),line("Signature")], .90, image.crop, lambda *args: [])
        self.assertEqual(presence_summary(result)["stamp"]["status"], "not_detected")
        self.assertEqual(presence_summary(result)["handwritten_signature"]["status"], "not_detected")
        self.assertEqual(residual_ink_regions(image, []), [])
        self.assertEqual(presence_summary({"status":"disabled"})["stamp"]["status"],"not_checked")

    def test_crops_and_manifest(self):
        image = Image.new("RGB", (800,600), "white")
        draw = ImageDraw.Draw(image)
        draw.ellipse((410,340,570,470), outline="blue", width=8)
        draw.line([(220,370),(250,340),(276,380),(320,350)],fill="black",width=5)
        visual = inspect_scan(image, [line("Signature",(220,410,340,440))],
                              .90,image.crop,lambda *args: [line("CITY")])
        self.assertTrue(visual["stamp_candidate_regions"])
        self.assertTrue(visual["signature_candidate_regions"])
        self.assertTrue(visual["unclassified_ink_regions"])
        self.assertEqual(visual["stamp_visible"],"not_confirmed")
        self.assertEqual(visual["signature_visible"],"not_confirmed")
        archive = EvidenceArchive()
        detail = {"page":2,"classification":"lr","visual_evidence":visual}
        names = archive.add_page(None,image,detail)
        self.assertIn("page_002_lr/page.jpg",names)
        self.assertIn("page_002_lr/annotated.jpg",names)
        self.assertIn("page_002_lr/stamp_candidate_01.jpg",names)
        self.assertIn("page_002_lr/signature_candidate_01.jpg",names)
        with ZipFile(io.BytesIO(archive.finish({"success":True}))) as z:
            self.assertIsNone(z.testzip())
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["image_count"],len(names))
            for item in manifest["pages"][0]["images"]:
                with Image.open(io.BytesIO(z.read(item["file"]))) as exported:
                    self.assertEqual(exported.size,(item["width"],item["height"]))
                    exported.verify()

    def test_failed_crop_ocr_keeps_candidate(self):
        image=Image.new("RGB",(800,600),"white")
        ImageDraw.Draw(image).ellipse((410,340,570,470),outline="blue",width=8)
        def fail(*args):
            raise RuntimeError("Synthetic crop OCR failure")
        visual=inspect_scan(image,[],.90,image.crop,fail)
        self.assertTrue(visual["stamp_candidate_regions"])
        self.assertEqual(visual["stamp_crop_ocr_status"],"unavailable")
        self.assertEqual(visual["stamp_visible"],"not_confirmed")

    def test_unsigned_widget_and_rotation(self):
        with pymupdf.open() as doc:
            page=doc.new_page(width=400,height=600)
            widget=pymupdf.Widget()
            widget.field_name="unsigned_signature"
            widget.field_type=pymupdf.PDF_WIDGET_TYPE_SIGNATURE
            widget.rect=pymupdf.Rect(50,100,150,160)
            page.add_widget(widget)
            page.set_rotation(90)
            page=doc.reload_page(page)
            image=pipeline.render(page)
            items=signature_widgets(page,image)
            self.assertEqual(len(items),1)
            self.assertFalse(items[0]["signed"])
            self.assertEqual(items[0]["box"],pixel_box(page,image,(50,100,150,160)))
            self.assertFalse(presence_summary({"pdf_signature_widgets":items})["pdf_signed_field_present"])

    def test_archive_limits_are_reported(self):
        archive=EvidenceArchive(max_bytes=1)
        archive.add_page(None,Image.new("RGB",(200,200),"white"),
                         {"page":1,"classification":"unknown","visual_evidence":{}})
        with ZipFile(io.BytesIO(archive.finish({}))) as z:
            manifest=json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["image_count"],0)
            self.assertEqual(manifest["omitted_images"][0]["reason"],"image_byte_limit")

    def test_api_archive_with_local_analysis_disabled_by_default(self):
        fixture=test_pipeline.PilotTests()
        fixture.setUp()
        try:
            lr=[line("Lorry Receipt"),line("LR No.: 1237890")]
            email=[line("From: approved@example.test"),line("Subject: Delivery"),
                   line("LR 1237890 delivered and confirmed.")]
            def ocr(image,page,phase):
                return lr if page==2 else email if page==3 else []
            with patch.object(api,"initialize_model"), patch.object(pipeline.config,"LOCAL_EVIDENCE",False), \
                 patch.object(api.config,"API_KEY","test-key"), patch.object(pipeline,"timed_ocr",side_effect=ocr):
                with TestClient(api.app) as client:
                    files={"invoice":("sample.pdf",fixture.path.read_bytes(),"application/pdf")}
                    endpoint="/api/agentic-freight/evidence"
                    self.assertEqual(client.post(endpoint,files=files).status_code,401)
                    response=client.post(endpoint,files=files,data={"archive_mode":"full_debug"},headers={"X-API-Key":"test-key"})
                    self.assertEqual(response.status_code,200,response.text[:200] if response.status_code!=200 else "")
                    self.assertEqual(response.headers["content-type"],"application/zip")
                    self.assertEqual(response.headers["cache-control"],"no-store")
                    self.assertFalse(api.slot.locked())
                with ZipFile(io.BytesIO(response.content)) as z:
                    result=json.loads(z.read("result.json"))
                    manifest=json.loads(z.read("manifest.json"))
                    self.assertTrue(result["evidence_settings"]["local_visual_analysis_enabled"])
                    self.assertTrue(result["lr_number_match"]["exact_match"])
                    self.assertEqual(result["checks"]["lr_stamp"],"not_confirmed")
                    self.assertEqual(len(manifest["pages"]),3)
                    self.assertEqual(len(result["visual_presence_by_page"]),3)
                    self.assertEqual(sum(n.endswith("/page.jpg") for n in z.namelist()),3)
        finally:
            fixture.tearDown()
