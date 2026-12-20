"""Turn photos into anime style with AnimeGANv2.

The rest of the booth only needs `AnimeStyler.stylize(img) -> img` and
`AnimeUnavailable`. Model loading, resizing, padding and array conversion stay
in here.
"""

from pathlib import Path

import numpy as np
from PIL import Image

MODEL_PATH = Path.home() / "photobooth" / "models" / "face_paint_512_v2.onnx"

# The generator downsamples twice by 2, so inputs are padded to a multiple of 4,
# and its reflect padding needs each side to be at least 8 px.
_PAD_MULTIPLE = 4
_MIN_SIDE = 8

# Peak extra memory one conversion needs, per working pixel, plus headroom for
# the rest of the booth. Measured on the Pi Zero 2 W with tools/bench_anime.py:
# 192px -> 113MB peak, 256px -> 132MB peak, i.e. ~1.2KB per working pixel.
# A conversion that doesn't fit is refused instead of letting the kernel kill
# the booth.
_BYTES_PER_PIXEL = 1300
_MEMORY_MARGIN_BYTES = 50 * 1024 * 1024


class AnimeUnavailable(Exception):
    """The anime model can't run here (runtime or model file missing/broken)."""


def _available_memory_bytes():
    """MemAvailable from /proc/meminfo, or None where that doesn't exist."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _padded(n):
    return max(_MIN_SIDE, -(-n // _PAD_MULTIPLE) * _PAD_MULTIPLE)


def _load_default_generator():
    """Load the AnimeGANv2 ONNX model as a callable on NCHW float32 arrays."""
    path = MODEL_PATH
    if not path.exists():
        raise AnimeUnavailable(f"anime model not found: {path}")

    try:
        import onnxruntime as ort
    except ImportError as e:
        raise AnimeUnavailable("onnxruntime is not installed") from e

    try:
        options = ort.SessionOptions()
        # Keep memory low on a 512MB Pi Zero 2 W.
        options.enable_cpu_mem_arena = False
        # Memory patterns grow peak memory by ~40% on the second run.
        options.enable_mem_pattern = False
        options.intra_op_num_threads = 4
        session = ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        input_name = session.get_inputs()[0].name
    except Exception as e:
        raise AnimeUnavailable(f"could not load anime model {path}: {e}") from e

    def generator(x):
        return session.run(None, {input_name: x})[0]

    return generator


class AnimeStyler:
    def __init__(self, generator=None, max_side=384):
        self._generator = generator
        self.max_side = max_side

    def stylize(self, img):
        """Return an anime-style RGB copy of `img`, the same size as `img`.

        Blocks for several seconds on a Pi. The first call also loads the
        model. Raises AnimeUnavailable if the model can't be loaded.
        """
        if self._generator is None:
            self._generator = _load_default_generator()

        img = img.convert("RGB")
        orig_size = img.size

        work = img
        long_side = max(img.size)
        if long_side > self.max_side:
            scale = self.max_side / long_side
            work = img.resize(
                (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
                Image.LANCZOS,
            )

        arr = np.asarray(work, dtype=np.float32)
        h, w = arr.shape[:2]
        ph, pw = _padded(h), _padded(w)
        arr = np.pad(arr, ((0, ph - h), (0, pw - w), (0, 0)), mode="edge")

        needed = ph * pw * _BYTES_PER_PIXEL + _MEMORY_MARGIN_BYTES
        available = _available_memory_bytes()
        if available is not None and available < needed:
            raise AnimeUnavailable(
                f"not enough memory: need ~{needed >> 20}MB, have {available >> 20}MB"
            )

        x = (arr / 127.5 - 1.0).transpose(2, 0, 1)[np.newaxis].astype(np.float32)
        try:
            y = np.asarray(self._generator(x), dtype=np.float32)
        except Exception as e:
            raise AnimeUnavailable(f"anime model failed: {e}") from e
        if y.shape != x.shape:
            raise AnimeUnavailable(f"anime model returned {y.shape}, expected {x.shape}")
        y = y[0, :, :h, :w]

        out = ((y * 0.5 + 0.5).clip(0, 1) * 255).round().astype(np.uint8)
        result = Image.fromarray(out.transpose(1, 2, 0), "RGB")
        if result.size != orig_size:
            result = result.resize(orig_size, Image.LANCZOS)
        return result
