# Anime toggle for the photobooth strip — design

Date: 2026-12-19 · Size: small change

## Intent

After guests take their photos, they can turn their portraits into anime style
using AnimeGANv2 (`georgia-max/animegan2-pytorch`, a fork of
`bryandlee/animegan2-pytorch`). It is a choice made *after* seeing the normal
photos, and it can be undone.

## Goals

- Pressing the physical button four times quickly (in create mode) switches anime
  on or off for every photo in the current strip. The touch screen is not used.
- Switching back and forth after the first conversion is instant.
- Photos taken while anime is on are converted right after capture.
- Saving the strip saves what is on screen (anime if on).
- Runs entirely on the Pi, offline.

## Non-goals

- Anime in the live camera preview (far too slow on this hardware).
- Converting saved strips in browse mode (frame is already baked into the JPG).
- Per-photo choice.

## Anti-goals

- The booth must not start slower or crash when the anime runtime or model file is missing.
- The booth must not run out of memory: the Pi Zero 2 W has 512MB in total.
- Raw captures in `~/photobooth/captures/` stay untouched originals.

## Constraints

- Hardware (see `CLAUDE.md`): Raspberry Pi Zero 2 W (1GHz quad Cortex-A53, 512MB RAM),
  480×320 HDMI screen, one GPIO button.
- ONNX Runtime publishes Linux wheels for 64-bit ARM (aarch64) only, so the Pi
  must run 64-bit Raspberry Pi OS.

## Approaches considered

How guests use it:

| Option | What | Trade-off |
|---|---|---|
| **A (picked)** | 4 presses toggles the whole strip, originals kept | One wait covering every photo in the strip |
| B | 4 presses converts only the last photo | Harder to explain; mixed strips |
| C | Mode turned on before shooting | Doesn't let guests decide after seeing photos |

Picked A: choice comes after shooting, reversible, one action.

Where the model runs:

| Option | What | Trade-off |
|---|---|---|
| **ONNX Runtime on the Pi (picked)** | Export the model to ONNX once on a laptop; run it with `onnxruntime` on the Pi | One-time export script; ~384 px conversion for memory |
| PyTorch on the Pi | Load the PyTorch model directly | ~150–250MB just to import torch; likely out of memory on 512MB |
| Laptop over Wi-Fi | Pi sends photos to a laptop that converts them | Needs a laptop running nearby; not offline |

Picked ONNX Runtime: smallest memory footprint that still runs on the Pi offline.

## Design

### Step 0: measure on the Pi first

Before wiring the booth, run a throwaway timing script on the Pi: load the ONNX
model, convert one capture at 256, 384 and 512 px, and record seconds per photo
and peak memory (RSS) while the booth service is stopped. Pick `max_side` from
that (default 384). If even 256 px does not fit, stop and revisit the approach.

### `tools/export_onnx.py` (new, runs on a laptop only)

- Loads the generator from the fork with the `face_paint_512_v2` weights
  (needs `torch` on the laptop, never on the Pi).
- Exports to `face_paint_512_v2.onnx` with dynamic height/width so any size
  works.
- The `.onnx` file is copied to the Pi with `scp` into `~/photobooth/models/`.
  It is not committed to git.

### `anime.py` (new module) — interface approved

```python
class AnimeUnavailable(Exception): ...

class AnimeStyler:
    def __init__(self, generator=None, max_side=384): ...
    def stylize(self, img: PIL.Image.Image) -> PIL.Image.Image: ...
```

- In: RGB image. Out: RGB image of the same size. No square crop.
- First call lazy-imports `onnxruntime` and loads
  `~/photobooth/models/face_paint_512_v2.onnx`; later calls block for several
  seconds (measured in step 0).
- Raises `AnimeUnavailable` if `onnxruntime` or the model file is missing.
- Hides: downscale to long side `max_side`, pad to a size the generator accepts,
  [-1,1] in / [0,1] out conversion, NCHW float32 layout, upscale back.
- Seam: `generator`, a callable taking and returning an NCHW float32 numpy array
  in [-1,1]. Adapters: an `onnxruntime.InferenceSession` wrapper (default) and a
  numpy fake in tests. Tests need only Pillow and numpy.

### Changes in `photobooth.py`

- State: `anime_on = False`; `_anime_cache = {id(original): (original, styled)}`
  (holding `original` keeps its `id` from being reused).
- `displayed_photos()` returns `live_photos` mapped through the cache when
  `anime_on`; `compose_single_strip`, the preview and `save_finished_strip` use it.
- `toggle_anime()` on 4 presses in create mode:
  - turning on: convert each taken photo not yet cached, banner `ANIME 1/3…`,
    then redraw; on `AnimeUnavailable` flash `ANIME UNAVAILABLE` and stay off.
  - turning off: redraw with originals, no work.
- `take_next_photo()`: if `anime_on`, convert the new photo before redraw.
- `clear_live_strip()` (new strip): `anime_on = False`, cache cleared.
- Presses queued while converting are discarded, so impatient presses don't
  fire actions afterwards.
- Browse mode: 4 presses ignored (already falls into the "ignoring" branch).
- README: 4-press row in the button table, plus setup steps (64-bit OS,
  `pip install onnxruntime` on the Pi, export + `scp` the model).

### My calls (correct any)

- New strip resets anime to off: each group decides for itself.
- Queued presses during conversion are dropped.
- Default `max_side` is 384 until step 0 says otherwise.
- The `.onnx` model file is not committed to git.

## Testing

- `tests/test_anime.py` (pytest) exercises `AnimeStyler` through its interface
  with a numpy fake generator: size preserved, odd sizes handled, mode RGB,
  `AnimeUnavailable` when the model path is missing. No `onnxruntime` needed.
- Booth wiring is checked by hand on the Pi (photobooth.py initialises hardware
  on import, so it isn't unit-testable today).

## Left to the builder

- Exact padding multiple the generator needs (check the fork's `model.py`).
- ONNX Runtime session settings that keep memory low on the Pi.
- ONNX opset version that exports cleanly.
