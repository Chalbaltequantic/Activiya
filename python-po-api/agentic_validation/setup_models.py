"""Download only public model weights and verify with generated text."""
import shutil
from time import perf_counter
from pathlib import Path

from PIL import Image, ImageDraw

from . import config
from .ocr_engine import concrete_models, model_exists, build_engine, recognize

if __name__ == "__main__":
    missing = [name for name in concrete_models() if not model_exists(name)]
    print("Recognition profile:", config.REC_PROFILE, flush=True)
    engine = build_engine(download=True) if missing else None
    cache = Path.home() / ".paddlex" / "official_models"
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name in missing:
        source = cache / name
        if not source.is_dir():
            raise SystemExit(f"Model cache not found at {source}. Locate downloaded model and copy to {config.MODEL_DIR / name}")
        shutil.copytree(source, config.MODEL_DIR / name, dirs_exist_ok=True)
    del engine
    image = Image.new("RGB", (1000, 200), "white")
    ImageDraw.Draw(image).text((40, 50), "LR NO: 1234567", fill="black", font_size=52)
    started = perf_counter()
    lines = recognize(image)
    print(lines)
    print(f"Local synthetic recognition (includes initialization): {perf_counter()-started:.2f}s", flush=True)
    if not any("1234567" in line["text"].replace(" ", "") for line in lines):
        raise SystemExit("Model files installed, but the synthetic recognition check did not find the expected digits.")
    print("Local models installed; no customer document used.")
