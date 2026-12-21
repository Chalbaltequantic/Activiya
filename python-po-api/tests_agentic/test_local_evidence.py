import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from agentic_validation.local_evidence import (
    date_candidates, reference_evidence, inspect_scan, signature_regions
)
from agentic_validation import pipeline
import test_pipeline


def line(text, score=.98, x=20, y=20):
    return {"text":text, "score":score, "polygon":[[x,y],[x+120,y],[x+120,y+32],[x,y+32]]}


class LocalEvidenceTests(unittest.TestCase):
    def test_repeated_date_is_only_candidate(self):
        result = date_candidates([line("14/9/26"),line("14/9/26", y=150)],.90)
        self.assertEqual(result["date_candidate"],"2026-09-14")
        self.assertEqual(result["date_candidate_status"],"unlabelled_candidate")
        self.assertNotIn("receiving_date",result)

    def test_conflicting_date_and_invalid_date(self):
        result = date_candidates([line("14/9/26"),line("15/9/26"),line("31/2/26")],.90)
        self.assertIsNone(result["date_candidate"])
        self.assertEqual(result["date_candidate_status"],"ambiguous")

    def test_low_confidence_reference_not_promoted(self):
        crop=lambda b: Image.new("RGB",(200,80),"white")
        result=reference_evidence([line("Out -12/91/26",.7953)],.90,crop,lambda i,p:[line("Out-1291/26")])
        self.assertIsNone(result["reference_candidate"])
        self.assertEqual(result["reference_candidate_status"],"ambiguous")

    def test_consensus_reference(self):
        crop=lambda b: Image.new("RGB",(200,80),"white")
        result=reference_evidence([line("Out-1234/26")],.90,crop,lambda i,p:[line("Out-1234/26")])
        self.assertEqual(result["reference_candidate"],"1234/26")
        self.assertEqual(result["reference_candidate_status"],"ocr_consensus")

    def test_blank_page_and_signature_label_not_signature(self):
        image=Image.new("RGB",(800,600),"white")
        def no_ocr(i,p):
            self.fail("Blank scan should not run extra OCR")
        result=inspect_scan(image,[line("Signature",x=200,y=430)],.90,image.crop,no_ocr)
        self.assertEqual(result["stamp_visible"],"not_confirmed")
        self.assertEqual(result["signature_visible"],"not_confirmed")
        self.assertEqual(result["signature_candidate_regions"],[])
        self.assertEqual(result["stamp_candidate_regions"],[])

    def test_colored_region_does_not_confirm_stamp(self):
        image=Image.new("RGB",(800,600),"white")
        draw=ImageDraw.Draw(image)
        draw.ellipse((400,340,570,470),outline="blue",width=8)
        result=inspect_scan(image,[],.90,image.crop,lambda i,p:[line("CITY")])
        self.assertTrue(result["stamp_candidate_regions"])
        self.assertTrue(result["stamp_text_candidates"])
        self.assertEqual(result["stamp_visible"],"not_confirmed")
        self.assertEqual(result["signature_visible"],"not_confirmed")

    def test_black_ink_near_label_is_candidate(self):
        image=Image.new("RGB",(800,600),"white")
        draw=ImageDraw.Draw(image)
        draw.line([(250,395),(270,370),(280,395),(300,370),(340,395)],fill="black",width=4)
        result=signature_regions(image,[line("Signature",x=220,y=430)],[])
        self.assertTrue(any(r["kind"]=="non_text_ink_near_signature_label" for r in result))

    def test_enabled_pipeline_keeps_unlabelled_date_separate(self):
        fixture=test_pipeline.PilotTests()
        fixture.setUp()
        try:
            lr=[line("Lorry Receipt"),line("LR No.: 1237890")]
            third=[line("14/9/26"),line("Out-1234/26",.79)]
            retry=[line("Out-1234/26",.98)]
            with patch.object(pipeline.config,"LOCAL_EVIDENCE",True), patch.object(pipeline,"recognize",side_effect=[lr,lr,third,retry]):
                result=pipeline.extract(fixture.path,"receiving")
            receipt=result["receiving_document"]
            self.assertTrue(result["lr_number_match"]["exact_match"])
            self.assertEqual(receipt["receiving_date_candidate"],"2026-09-14")
            self.assertIsNone(receipt["receiving_date"])
            self.assertIsNone(receipt["reference_candidate"])
            self.assertEqual(receipt["reference_candidate_status"],"unconfirmed")
            self.assertEqual(result["supporting_document_type"],"unknown")
        finally:
            fixture.tearDown()

    def test_optional_evidence_error_preserves_lr(self):
        fixture=test_pipeline.PilotTests()
        fixture.setUp()
        try:
            lr=[line("Lorry Receipt"),line("LR No.: 1237890")]
            third=[line("14/9/26")]
            with patch.object(pipeline.config,"LOCAL_EVIDENCE",True), patch.object(pipeline,"inspect_scan",side_effect=RuntimeError("synthetic")), patch.object(pipeline,"recognize",side_effect=[lr,lr,third]):
                result=pipeline.extract(fixture.path,"receiving")
            self.assertTrue(result["lr_number_match"]["exact_match"])
            self.assertEqual(result["page_details"]["combined_file"][2]["visual_evidence"]["status"],"unavailable")
            self.assertEqual(result["checks"]["receiving_signature"],"not_confirmed")
        finally:
            fixture.tearDown()


if __name__=="__main__":
    unittest.main()
