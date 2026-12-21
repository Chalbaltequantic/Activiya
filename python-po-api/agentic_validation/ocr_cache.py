"""Opt-in private benchmark OCR cache. Never used unless explicitly enabled."""
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

_current = ContextVar("benchmark_ocr_cache", default=None)


class OcrCache:
    def __init__(self, directory, fingerprint):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.fingerprint = fingerprint
        self.hits = 0
        self.misses = 0

    def recognize(self, image, inference):
        rgb = image.convert("RGB")
        digest = sha256()
        digest.update(self.fingerprint.encode("ascii"))
        digest.update(f"|{rgb.width}x{rgb.height}|RGB|".encode("ascii"))
        digest.update(rgb.tobytes())
        key = digest.hexdigest()
        path = self.directory / (key + ".json")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            lines = payload["lines"]
            encoded = json.dumps(lines, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if payload["key"] == key and payload["checksum"] == sha256(encoded).hexdigest() and isinstance(lines,list):
                self.hits += 1
                return lines
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.misses += 1
        lines = inference(rgb)
        encoded = json.dumps(lines, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        payload = {"key": key, "checksum": sha256(encoded).hexdigest(), "lines": lines}
        temporary = None
        try:
            with NamedTemporaryFile(mode="w",encoding="utf-8",dir=self.directory,delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(payload,handle,ensure_ascii=False,separators=(",",":"))
            os.replace(temporary,path)
        except OSError:
            # An unwritable cache must not prevent real OCR.
            pass
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return lines


@contextmanager
def benchmark_cache(directory, fingerprint):
    cache = OcrCache(directory, fingerprint)
    token = _current.set(cache)
    try:
        yield cache
    finally:
        _current.reset(token)


def current_cache():
    return _current.get()
