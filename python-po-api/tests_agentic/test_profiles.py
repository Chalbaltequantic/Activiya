import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from agentic_validation import config, ocr_engine

class ProfileTests(unittest.TestCase):
    def test_local_paths_and_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ocr_engine.concrete_models():
                folder = Path(tmp) / name
                folder.mkdir()
                (folder / "inference.yml").touch()
                (folder / "inference.pdiparams").touch()
            seen = {}
            def fake(**kwargs):
                seen.update(kwargs)
                return object()
            with patch.object(config, "MODEL_DIR", Path(tmp)), patch.dict(sys.modules, {"paddleocr": types.SimpleNamespace(PaddleOCR=fake)}):
                ocr_engine.build_engine()
            self.assertEqual(seen["text_recognition_batch_size"], config.REC_BATCH)
            self.assertEqual(seen["text_recognition_model_dir"], str(Path(tmp) / ocr_engine.REC))
            self.assertEqual(seen["enable_mkldnn"], config.MKLDNN)

    def test_missing_local_models_fail_before_inference(self):
        def fake(**kwargs):
            self.fail("PaddleOCR must not start with missing local weights")
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(config, "MODEL_DIR", Path(tmp)), patch.dict(sys.modules, {"paddleocr": types.SimpleNamespace(PaddleOCR=fake)}):
                with self.assertRaises(RuntimeError):
                    ocr_engine.build_engine()

if __name__ == "__main__":
    unittest.main()
