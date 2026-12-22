import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from agentic_validation import pipeline, spatial_extractor as spatial, release_gate
from agentic_validation.ground_truth import FIELDS


def line(text, box, score=.99):
    x,y,a,b=box
    return {"text":text,"score":score,"polygon":[[x,y],[a,y],[a,b],[x,b]]}


class StabilityTests(unittest.TestCase):
    def test_alias_does_not_override_conflict(self):
        for method in ("ambiguous_split_prefix", "ambiguous_layout", "ambiguous_spatial_alias"):
            baseline = {"lr_number":None,"method":method}
            self.assertIs(spatial.lr_alias_candidate([], .9, baseline, "lr"), baseline)

    def test_spatial_conflict_retained(self):
        with patch.object(spatial, "parse_ocr", return_value={"fields":{},"conflicting_fields":["lr_number"]}):
            read = spatial.lr_alias_candidate([], .9, {}, "lr")
        self.assertTrue(read["method"].startswith("ambiguous"))

    def test_crop_retry_and_rejections(self):
        a = {"lr_number":"0012345","method":"spatial_alias","alias_evidence":[
            {"value":"0012345","method":"right_of_label","label_box":[20,20,80,40],"value_box":[90,20,160,40]}]}
        b = {"lr_number":None,"method":"labelled_text"}
        image = Image.new("RGB",(800,600))
        accepted = [line("G.R. No.: 0012345",(2,2,170,22))]
        detail = {"page":2}
        with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",return_value=accepted) as ocr:
            first, second = pipeline.recover_alias_crop(None,image,a,b,[],[],detail)
            self.assertEqual(second["lr_number"],"0012345")
            self.assertEqual(second["method"],"labelled_alias_crop")
            ocr.assert_called_once()
            for weak in ({"lr_number":"9999999"},{"lr_number":None,"method":"ambiguous_layout"}):
                self.assertEqual(pipeline.recover_alias_crop(None,image,a,weak,[],[],detail),(a,weak))
            conflict=[line("G.R. No.: 9999999",(2,2,170,22),.83)]
            self.assertEqual(pipeline.recover_alias_crop(None,image,a,b,[],conflict,detail),(a,b))
            self.assertEqual(ocr.call_count,1)
        with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",return_value=[line("9999999",(2,2,170,22))]):
            self.assertEqual(pipeline.recover_alias_crop(None,image,a,b,[],[],detail),(a,b))

    def test_number_box_retry_without_vendor_rule(self):
        image = Image.new("RGB",(800,600))
        strong = {"lr_number":"0012345","method":"serial_label_geometry",
                  "number_box":[90,20,160,40],"short_label":True}
        weak = {"lr_number":None,"method":"labelled_text"}
        with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",
                return_value=[line("0012345",(2,2,100,22))]):
            a,b = pipeline.recover_alias_crop(None,image,strong,weak,[],[],{"page":2})
            self.assertEqual(a["lr_number"],b["lr_number"])
        with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",
                return_value=[line("0012345",(2,2,100,22)),line("7654321",(2,30,100,50))]):
            self.assertEqual(pipeline.recover_alias_crop(None,image,strong,weak,[],[],{"page":2}),(strong,weak))

    def test_release_gate_requires_labelled_truth_and_exact_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            truth=root/"truth.csv"
            row={"file":"sample.pdf","invoice_number":"I-100","po_number":"P-100","lr_number":"0012345","independent_lr":"0012345","amount":"100.00"}
            invoice={key:row[key] for key in ("invoice_number","po_number","lr_number","amount")}
            invoice["amount_basis"]="taxable_value"
            summary=[{"file":"sample.pdf","success":True,"invoice":invoice,"independent_lr":"0012345","lr_exact_match":True}]
            full={"success":True,"invoice":invoice,"lr":{"lr_number":"0012345"},"lr_number_match":{"exact_match":True}}
            def save():
                with truth.open("w",newline="") as handle:
                    writer=csv.DictWriter(handle,fieldnames=("file",*FIELDS))
                    writer.writeheader()
                    writer.writerow(row)
                (root/"summary.json").write_text(json.dumps(summary))
                (root/"001_result.json").write_text(json.dumps(full))
            save()
            self.assertTrue(release_gate.verify(truth,root)["release_ready"])
            row["po_number"]=""
            save()
            self.assertFalse(release_gate.verify(truth,root)["release_ready"])
            row["po_number"]="P-100"
            invoice["amount_basis"]="gross_total"
            save()
            self.assertFalse(release_gate.verify(truth,root)["release_ready"])
            invoice["amount_basis"]="taxable_value"
            full["lr_number_match"]["exact_match"]=False
            save()
            self.assertFalse(release_gate.verify(truth,root)["release_ready"])
