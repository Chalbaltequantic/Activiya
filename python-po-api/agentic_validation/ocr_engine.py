"""PP-OCRv5 local inference; model download is a separate setup step."""
import numpy as np
from hashlib import sha256
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import json

from . import config
from .ocr_cache import current_cache

DET = "PP-OCRv5_mobile_det"
REC = "en_PP-OCRv5_mobile_rec" if config.REC_PROFILE == "mobile" else "PP-OCRv5_server_rec"
_engine = None


def concrete_models():
    return (DET, REC)


def model_exists(name):
    path = config.MODEL_DIR / name
    return path.is_dir() and (path / "inference.yml").is_file() and (path / "inference.pdiparams").is_file()


def build_engine(download=False):
    from paddleocr import PaddleOCR

    options = {
        "text_detection_model_name": DET,
        "text_recognition_model_name": REC,
        "use_doc_orientation_classify": False,
        "use_doc_unwarping": False,
        "use_textline_orientation": False,
        "device": "cpu",
        "cpu_threads": config.THREADS,
        "enable_mkldnn": config.MKLDNN,
        "text_recognition_batch_size": config.REC_BATCH,
        "text_det_limit_side_len": 1920,
        "text_det_limit_type": "max",
        "text_rec_score_thresh": 0.0,
    }
    for key, name in (
        ("text_detection_model_dir", DET),
        ("text_recognition_model_dir", REC),
    ):
        if model_exists(name):
            options[key] = str(config.MODEL_DIR / name)
        elif not download:
            raise RuntimeError(f"Missing local model: {name}; run setup_models first")
    return PaddleOCR(**options)


def get_engine():
    global _engine
    if _engine is None:
        _engine = build_engine()
    return _engine


def cache_fingerprint():
    """Invalidate the cache when the local model, OCR options or engine change."""
    digest=sha256(Path(__file__).read_bytes())
    for package in ("paddlepaddle","paddleocr","paddlex","numpy","Pillow"):
        try:
            installed=version(package)
        except PackageNotFoundError:
            installed="missing"
        digest.update(f"{package}={installed}\n".encode())
    digest.update(json.dumps([DET,REC,config.THREADS,config.MKLDNN,config.REC_BATCH]).encode())
    for name in concrete_models():
        if not model_exists(name):
            raise RuntimeError(f"Missing local model: {name}; run setup_models first")
        for path in sorted((config.MODEL_DIR/name).rglob("*")):
            if path.is_file():
                digest.update(str(path.relative_to(config.MODEL_DIR)).encode())
                with path.open("rb") as handle:
                    for block in iter(lambda:handle.read(1024*1024),b""):
                        digest.update(block)
    return digest.hexdigest()


def recognize(image):
    """Return raw OCR lines; cache only inside an explicit local benchmark."""
    cache = current_cache()
    if cache is not None:
        return cache.recognize(image, _recognize)
    return _recognize(image)


def _recognize(image):
    """Run the existing local model on the exact RGB image."""
    rgb = np.asarray(image.convert("RGB"))
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    results = list(get_engine().predict(bgr))
    lines = []
    for result in results:
        data = result
        for value, score, poly in zip(
            data["rec_texts"], data["rec_scores"], data["rec_polys"]
        ):
            value = str(value).strip()
            if value:
                lines.append({
                    "text": value,
                    "score": round(float(score), 4),
                    "polygon": [[int(x), int(y)] for x, y in poly],
                })
    return lines


def text_of(lines, min_score=0):
    return "\n".join(line["text"] for line in lines if line["score"] >= min_score)
