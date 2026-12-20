import importlib
import sys

import numpy as np
import pytest
from PIL import Image

import anime


def invert(x):
    assert x.dtype == np.float32 and x.shape[:2] == (1, 3)
    assert x.shape[2] % 4 == 0 and x.shape[3] % 4 == 0
    assert x.min() >= -1.0 and x.max() <= 1.0
    return -x


class Recorder:
    def __init__(self):
        self.shapes = []

    def __call__(self, x):
        self.shapes.append(x.shape)
        return x


def test_keeps_size_and_mode():
    out = anime.AnimeStyler(invert).stylize(Image.new("RGB", (1280, 720), (10, 20, 30)))
    assert out.size == (1280, 720) and out.mode == "RGB"


def test_applies_generator_and_converts_range():
    out = anime.AnimeStyler(invert).stylize(Image.new("RGB", (64, 48), (200, 50, 0)))
    r, g, b = out.getpixel((32, 24))
    assert abs(r - 55) <= 2 and abs(g - 205) <= 2 and abs(b - 255) <= 2


def test_odd_sizes():
    for size in [(1281, 721), (33, 17), (1, 1)]:
        assert anime.AnimeStyler(invert).stylize(Image.new("RGB", size)).size == size


def test_downscales_long_side_to_max_side():
    rec = Recorder()
    anime.AnimeStyler(rec, max_side=384).stylize(Image.new("RGB", (1280, 720)))
    assert rec.shapes == [(1, 3, 216, 384)]


def test_does_not_upscale_small_images():
    rec = Recorder()
    anime.AnimeStyler(rec, max_side=384).stylize(Image.new("RGB", (100, 60)))
    assert rec.shapes == [(1, 3, 60, 100)]


def test_non_rgb_input():
    for mode in ["RGBA", "L"]:
        out = anime.AnimeStyler(invert).stylize(Image.new(mode, (50, 30)))
        assert out.mode == "RGB" and out.size == (50, 30)


def test_missing_model_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(anime, "MODEL_PATH", tmp_path / "nope.onnx")
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (8, 8)))


def test_missing_onnxruntime_raises(monkeypatch, tmp_path):
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(anime, "MODEL_PATH", model)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (8, 8)))


def test_corrupt_model_raises(monkeypatch, tmp_path):
    pytest.importorskip("onnxruntime")
    model = tmp_path / "m.onnx"
    model.write_bytes(b"not a model")
    monkeypatch.setattr(anime, "MODEL_PATH", model)
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (8, 8)))


def test_import_does_not_load_onnxruntime():
    sys.modules.pop("onnxruntime", None)
    importlib.reload(anime)
    assert "onnxruntime" not in sys.modules


def test_repeat_conversions_do_not_grow_memory():
    # The booth converts many photos in one process, so the second and later
    # conversions must not use more memory than the first.
    pytest.importorskip("onnxruntime")
    model = __import__("pathlib").Path(__file__).resolve().parent.parent / "models" / "face_paint_512_v2.onnx"
    if not model.exists():
        pytest.skip("export the model first: tools/export_onnx.py")
    import subprocess
    script = (
        "import resource, sys; import anime; from pathlib import Path;"
        "from PIL import Image;"
        f"anime.MODEL_PATH = Path({str(model)!r});"
        "s = anime.AnimeStyler(max_side=384); img = Image.new('RGB', (384, 256));"
        "mb = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;"
        "s.stylize(img); first = mb(); s.stylize(img); s.stylize(img);"
        "print(first, mb())"
    )
    out = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True,
        cwd=model.parent.parent,
    ).stdout.split()
    first, after = int(out[0]), int(out[1])
    assert after - first < 0.1 * first


def _real_model_or_skip():
    pytest.importorskip("onnxruntime")
    model = __import__("pathlib").Path(__file__).resolve().parent.parent / "models" / "face_paint_512_v2.onnx"
    if not model.exists():
        pytest.skip("export the model first: tools/export_onnx.py")
    return model


def test_generator_error_raises_unavailable():
    def broken(x):
        raise RuntimeError("Got invalid dimensions for input")
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler(broken).stylize(Image.new("RGB", (64, 48)))


def test_wrong_output_shape_raises_unavailable():
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler(lambda x: x[:, :, :8, :8]).stylize(Image.new("RGB", (64, 48)))


def test_real_model_keeps_tiny_and_thin_sizes(monkeypatch):
    monkeypatch.setattr(anime, "MODEL_PATH", _real_model_or_skip())
    styler = anime.AnimeStyler()
    for size in [(1, 1), (2000, 3), (3, 2000), (1281, 721)]:
        assert styler.stylize(Image.new("RGB", size, (90, 120, 150))).size == size


def test_refuses_when_memory_is_too_low(monkeypatch):
    monkeypatch.setattr(anime, "_available_memory_bytes", lambda: 10 * 1024 * 1024)
    rec = Recorder()
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler(rec).stylize(Image.new("RGB", (1280, 720)))
    assert rec.shapes == []


def test_runs_when_memory_is_unknown(monkeypatch):
    monkeypatch.setattr(anime, "_available_memory_bytes", lambda: None)
    rec = Recorder()
    anime.AnimeStyler(rec).stylize(Image.new("RGB", (1280, 720)))
    assert len(rec.shapes) == 1


def test_256px_photo_fits_in_memory_measured_on_pi(monkeypatch):
    # On the Pi Zero 2 W with the booth running, 136MB was free after the
    # first conversion; tools/bench_anime.py measured ~1.2KB per working pixel.
    monkeypatch.setattr(anime, "_available_memory_bytes", lambda: 136 * 1024 * 1024)
    rec = Recorder()
    anime.AnimeStyler(rec, max_side=256).stylize(Image.new("RGB", (1280, 720)))
    assert rec.shapes == [(1, 3, 144, 256)]
