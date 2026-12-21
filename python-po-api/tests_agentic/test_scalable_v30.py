import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
import pymupdf
from agentic_validation import spatial_extractor as s, ocr_engine
from agentic_validation.ocr_cache import benchmark_cache, current_cache


class GenericHeaderTests(unittest.TestCase):
    def test_attached_number_label(self):
        with pymupdf.open() as doc:
            page=doc.new_page()
            page.insert_text((30,40),"PO NO.5000000123",fontsize=12)
            data=s.parse_native(page)["fields"]
            self.assertEqual(data.get("po_number"),"5000000123")

    def test_compound_separator_spaced_header(self):
        with pymupdf.open() as doc:
            page=doc.new_page()
            page.insert_text((300,40),"Invoice No. :-",fontsize=5)
            page.insert_text((369,40),"987654321",fontsize=5)
            page.insert_text((300,52),"Invoice Date :-",fontsize=5)
            page.insert_text((369,52),"19.11.2026",fontsize=5)
            data=s.parse_native(page)["fields"]
            self.assertEqual(data.get("invoice_number"),"987654321")
            self.assertEqual(data.get("invoice_date"),"2026-11-19")

    def test_no_split_of_arbitrary_number(self):
        tokens=list(s.split_word("FRT.12345",(0,0,100,10),1,0))
        self.assertEqual([x.text for x in tokens],["FRT.12345"])


class CacheTests(unittest.TestCase):
    def test_cache_hit_miss_and_model_variation(self):
        with tempfile.TemporaryDirectory() as root:
            image=Image.new("RGB",(20,20),"white")
            inference=Mock(return_value=[{"text":"SYNTHETIC","score":.99,"polygon":[]}])
            with patch.object(ocr_engine,"_recognize",inference):
                with benchmark_cache(root,"model_a") as cache:
                    self.assertEqual(ocr_engine.recognize(image),ocr_engine.recognize(image))
                    self.assertEqual((cache.hits,cache.misses),(1,1))
                    ocr_engine.recognize(Image.new("RGB",(20,20),"black"))
                    self.assertEqual(cache.misses,2)
                self.assertIsNone(current_cache())
                with benchmark_cache(root,"model_a") as cache:
                    ocr_engine.recognize(image)
                    self.assertEqual(cache.hits,1)
                with benchmark_cache(root,"model_b") as cache:
                    ocr_engine.recognize(image)
                    self.assertEqual(cache.misses,1)
                self.assertEqual(inference.call_count,3)

    def test_corrupt_file_recomputes(self):
        with tempfile.TemporaryDirectory() as root:
            image=Image.new("RGB",(20,20),"white")
            infer=Mock(return_value=[])
            with benchmark_cache(root,"model") as cache:
                cache.recognize(image,infer)
                next(Path(root).glob("*.json")).write_text("corrupt")
                cache.recognize(image,infer)
                self.assertEqual(infer.call_count,2)

    def test_no_cache_by_default(self):
        with patch.object(ocr_engine,"_recognize",return_value=[]) as infer:
            ocr_engine.recognize(Image.new("RGB",(1,1)))
            ocr_engine.recognize(Image.new("RGB",(1,1)))
            self.assertEqual(infer.call_count,2)

class GroundTruthTests(unittest.TestCase):
    def test_exact_identifiers_and_no_false_presence(self):
        import csv
        import json
        from agentic_validation import ground_truth as g
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            (root/"Example.pdf").write_bytes(b"test")
            expected=root/"expected.csv"
            g.create_template(root,expected)
            with expected.open("w",encoding="utf-8-sig",newline="") as handle:
                writer=csv.DictWriter(handle,fieldnames=("file",*g.FIELDS))
                writer.writeheader()
                writer.writerow({"file":"Example.pdf","invoice_number":"0001","po_number":"00123",
                    "amount":"1000.00","lr_number":"absent","lr_stamp":"yes","invoice_signature":"no"})
            actual=root/"summary.json"
            actual.write_text(json.dumps([{"file":"Example.pdf","success":True,
                "invoice":{"invoice_number":"1","po_number":"00123","amount":"1000"},
                "checks":{"lr_stamp":"not_confirmed","invoice_signature":"not_confirmed"}}]))
            report=g.compare(expected,actual)
            fields=report["documents"][0]["fields"]
            self.assertEqual(fields["invoice_number"],"mismatch")
            self.assertEqual(fields["po_number"],"match")
            self.assertEqual(fields["amount"],"match")
            self.assertEqual(fields["lr_number"],"not_extracted_expected_absent")
            self.assertEqual(fields["lr_stamp"],"unconfirmed")
            self.assertEqual(fields["invoice_signature"],"unconfirmed")
            self.assertNotIn("Example.pdf",json.dumps(report))
