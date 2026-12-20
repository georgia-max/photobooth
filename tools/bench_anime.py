"""Measure anime conversion time and peak memory for one photo size.

Run once per size, in a fresh process each time, so peak memory is per size:

    python tools/bench_anime.py ~/photobooth/captures/capture_X.jpg 256
    python tools/bench_anime.py ~/photobooth/captures/capture_X.jpg 384
    python tools/bench_anime.py ~/photobooth/captures/capture_X.jpg 512

On the Pi, stop the booth first: sudo systemctl stop photobooth.service
"""

import argparse
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

import anime  # noqa: E402


def peak_rss_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KB, macOS reports bytes.
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("side", type=int)
    parser.add_argument("--model", type=Path, default=None)
    args = parser.parse_args()

    if args.model is not None:
        anime.MODEL_PATH = args.model

    img = Image.open(args.image).convert("RGB")
    styler = anime.AnimeStyler(max_side=args.side)

    t0 = time.monotonic()
    styler.stylize(img)
    first = time.monotonic() - t0

    t0 = time.monotonic()
    out = styler.stylize(img)
    second = time.monotonic() - t0

    out_path = Path(f"out_{args.side}.jpg")
    out.save(out_path, quality=90)
    print(
        f"side={args.side} first={first:.1f}s second={second:.1f}s "
        f"peak_rss={peak_rss_mb():.0f}MB saved={out_path}"
    )


if __name__ == "__main__":
    main()
