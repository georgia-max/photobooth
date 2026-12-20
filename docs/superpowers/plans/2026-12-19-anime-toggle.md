# Anime Toggle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Four quick presses of the physical button switches every photo in the current strip between normal and AnimeGANv2 anime style, running offline on the Pi Zero 2 W.

**Architecture:** A new `anime.py` module hides model loading, resizing, padding and tensor conversion behind `AnimeStyler.stylize(img) -> img`. The model is exported once to ONNX on a laptop (`tools/export_onnx.py`) and run on the Pi with `onnxruntime`. `photobooth.py` keeps the on/off flag and a cache of converted photos, and wires the 4-press action.

**Tech Stack:** Python 3, Pillow, numpy, onnxruntime (Pi), torch + onnx (laptop export only), pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-anime-toggle-design.md`

## Global Constraints

- Hardware: Raspberry Pi Zero 2 W, 512MB RAM, 64-bit Raspberry Pi OS (`uname -m` prints `aarch64`).
- The Pi never imports `torch`. `anime.py` imports `onnxruntime` lazily, on the first `stylize` call, never at module import.
- Model file on the Pi: `~/photobooth/models/face_paint_512_v2.onnx`. Not committed to git.
- `AnimeStyler` interface is fixed: `__init__(self, generator=None, max_side=384)`, `stylize(self, img) -> PIL.Image.Image`, raises `AnimeUnavailable`.
- Raw captures in `~/photobooth/captures/` are never modified.
- The physical button is the only control. The touch screen is not used.
- Work on a branch `feat/anime-toggle`, not `main`.

## Review Focus

1. **Odd or tiny photo sizes** (1×1, 1281×721): `stylize` returns exactly the input size. → Task 1 `test_odd_sizes`.
2. **Non-RGB input** (RGBA, grayscale): output is RGB, same size. → Task 1 `test_non_rgb_input`.
3. **Corrupt or wrong model file**: booth shows `ANIME UNAVAILABLE` and keeps working, rather than crashing. → Task 2 `test_corrupt_model_raises`.
4. **Four presses with no photos taken yet**: anime turns on with nothing to convert, and the next photos are converted as they're taken. → Task 5 manual check 2.
5. **Running out of memory during a real strip** with the camera and screen live: the service must not be killed. → Task 5 manual check 6 (watch `free -m`).

---

### Task 1: `AnimeStyler` core with an injected generator

**Files:**
- Create: `anime.py`
- Create: `tests/test_anime.py`
- Create: `requirements-dev.txt` (`pillow`, `numpy`, `pytest`)
- Create: `.gitignore` (`.venv/`, `.venv-export/`, `models/`, `__pycache__/`)

**Interfaces:**
- Produces:
  - `class AnimeUnavailable(Exception)`
  - `MODEL_PATH: pathlib.Path = Path.home() / "photobooth" / "models" / "face_paint_512_v2.onnx"`
  - `class AnimeStyler(generator=None, max_side=384)` with `stylize(img: PIL.Image.Image) -> PIL.Image.Image`
  - Generator contract: a callable taking a float32 numpy array of shape `(1, 3, H, W)` with values in [-1, 1], where H and W are multiples of 4. It returns a float32 array of the same shape with values in roughly [-1, 1].

- [ ] **Step 1: Set up the dev environment**

Run: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`
Expected: installs without error.

- [ ] **Step 2: Write the failing tests in `tests/test_anime.py`**

```python
import numpy as np
from PIL import Image
import anime

def invert(x):
    assert x.dtype == np.float32 and x.shape[:2] == (1, 3)
    assert x.shape[2] % 4 == 0 and x.shape[3] % 4 == 0
    assert x.min() >= -1.0 and x.max() <= 1.0
    return -x

class Recorder:
    def __init__(self): self.shapes = []
    def __call__(self, x): self.shapes.append(x.shape); return x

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
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `.venv/bin/pytest tests/test_anime.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'anime'`.

- [ ] **Step 4: Implement `anime.py`**

`stylize` steps:
1. Convert to RGB.
2. If the long side is larger than `max_side`, scale down so the long side equals `max_side`, keeping the aspect ratio (`round`), using LANCZOS. Never scale up.
3. Pad the right and bottom edges to the next multiple of 4, using `np.pad(mode="edge")`.
4. Map pixels to [-1, 1] (`/127.5 - 1`), reorder to NCHW float32, call the generator, crop the padding off, map back with `(y * 0.5 + 0.5).clip(0, 1) * 255`, and convert to uint8.
5. Resize back to the original size with LANCZOS.

When `generator` is `None`, leave a `_load_default_generator()` stub that raises `NotImplementedError`. Task 2 fills it in.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_anime.py -v`
Expected: 6 passed.

- [ ] **Step 6: Commit**

```bash
git add anime.py tests/test_anime.py requirements-dev.txt .gitignore
git commit -m "feat: add AnimeStyler core with injectable generator"
```

---

### Task 2: Default ONNX generator and the unavailable cases

**Files:**
- Modify: `anime.py`
- Modify: `tests/test_anime.py`

**Interfaces:**
- Consumes: `AnimeStyler`, `AnimeUnavailable`, `MODEL_PATH` from Task 1.
- Produces: `AnimeStyler()` with no generator loads `MODEL_PATH` with onnxruntime on the first `stylize` call. Any failure to import or load raises `AnimeUnavailable`, and the next call tries again.

- [ ] **Step 1: Write the failing tests**

```python
import sys, pytest

def test_missing_model_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(anime, "MODEL_PATH", tmp_path / "nope.onnx")
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (8, 8)))

def test_missing_onnxruntime_raises(monkeypatch, tmp_path):
    model = tmp_path / "m.onnx"; model.write_bytes(b"x")
    monkeypatch.setattr(anime, "MODEL_PATH", model)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (8, 8)))

def test_corrupt_model_raises(monkeypatch, tmp_path):
    pytest.importorskip("onnxruntime")
    model = tmp_path / "m.onnx"; model.write_bytes(b"not a model")
    monkeypatch.setattr(anime, "MODEL_PATH", model)
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (8, 8)))

def test_import_does_not_load_onnxruntime():
    import importlib
    sys.modules.pop("onnxruntime", None)
    importlib.reload(anime)
    assert "onnxruntime" not in sys.modules
```

- [ ] **Step 2: Run the tests to verify they fail**

Install onnxruntime first: `.venv/bin/pip install onnxruntime`. Add it to `requirements-dev.txt` so `test_corrupt_model_raises` runs instead of skipping.
Run: `.venv/bin/pytest tests/test_anime.py -v`
Expected: the three `*_raises` tests fail with `NotImplementedError` from the stub. `test_import_does_not_load_onnxruntime` already passes.

- [ ] **Step 3: Implement `_load_default_generator() -> Callable[[np.ndarray], np.ndarray]` in `anime.py`**

- Check that `MODEL_PATH` exists.
- Run `import onnxruntime` inside the function.
- Build an `InferenceSession` with `providers=["CPUExecutionProvider"]`. Starting point for low memory: `SessionOptions` with `enable_cpu_mem_arena = False` and `intra_op_num_threads = 4`.
- Return a closure that calls `session.run(None, {input_name: x})[0]`.
- Wrap every failure (missing file, `ImportError`, any session error) in `AnimeUnavailable`, with the original as `__cause__`.
- `stylize` caches the loaded generator on the instance.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_anime.py -v`
Expected: 10 passed.

- [ ] **Step 5: Commit**

```bash
git add anime.py tests/test_anime.py requirements-dev.txt
git commit -m "feat: load AnimeGANv2 ONNX model lazily, raise AnimeUnavailable on failure"
```

---

### Task 3: Export the model to ONNX (laptop)

**Files:**
- Create: `tools/export_onnx.py`
- Create: `tools/requirements-export.txt` (`torch`, `onnx`, `onnxruntime`, `numpy`)

**Interfaces:**
- Produces: `models/face_paint_512_v2.onnx` in the repo, which is git-ignored. Input name `input`, output name `output`. Height and width are dynamic.

- [ ] **Step 1: Set up the export environment**

Run: `python3 -m venv .venv-export && .venv-export/bin/pip install -r tools/requirements-export.txt`
Expected: installs without error.

- [ ] **Step 2: Implement `main(out_path: Path = Path("models/face_paint_512_v2.onnx")) -> None` in `tools/export_onnx.py`**

- Load the model with `torch.hub.load("georgia-max/animegan2-pytorch", "generator", pretrained="face_paint_512_v2", trust_repo=True).eval()`.
- Run `torch.onnx.export` with a dummy `(1, 3, 384, 384)` input and `dynamic_axes` on dims 2 and 3 of both input and output. Start with opset 17, which exports GroupNorm cleanly. Pass `dynamo=False` if the installed torch accepts it.
- Then run a parity check. For input shapes `(1,3,384,384)` and `(1,3,288,512)` with random values in [-1, 1], compare the torch output to the onnxruntime output. Fail if `max abs diff >= 1e-3`. Print `parity OK <shape> <diff>` for each.

- [ ] **Step 3: Run the export**

Run: `.venv-export/bin/python tools/export_onnx.py`
Expected: two `parity OK` lines, and `models/face_paint_512_v2.onnx` exists at about 8–9 MB.

- [ ] **Step 4: Commit**

```bash
git add tools/export_onnx.py tools/requirements-export.txt
git commit -m "feat: add laptop script to export AnimeGANv2 to ONNX with parity check"
```

---

### Task 4: Timing and memory check on the Pi (spec "Step 0")

**Files:**
- Create: `tools/bench_anime.py`

**Interfaces:**
- Consumes: `AnimeStyler(max_side=...)` and `anime.MODEL_PATH`.
- Produces: the `max_side` value that Task 5 passes to `AnimeStyler`.

- [ ] **Step 1: Implement `tools/bench_anime.py IMAGE SIDE [--model PATH]`**

- `--model` overrides `anime.MODEL_PATH`.
- Time the first `stylize` call (load plus run) and a second call (run only).
- Report peak RSS from `resource.getrusage(RUSAGE_SELF).ru_maxrss`. That value is in KB on Linux and bytes on macOS, so print MB.
- Save `out_<SIDE>.jpg`.
- Print one line: `side=384 first=…s second=…s peak_rss=…MB`.

- [ ] **Step 2: Sanity-run on the laptop**

Run: `.venv/bin/python tools/bench_anime.py <any portrait.jpg> 384 --model models/face_paint_512_v2.onnx`
Expected: the line prints, and `out_384.jpg` looks anime-styled.

- [ ] **Step 3: Commit**

```bash
git add tools/bench_anime.py
git commit -m "feat: add on-device timing and memory benchmark for anime model"
```

- [ ] **Step 4 (human, on the Pi): Measure**

1. `uname -m` should print `aarch64`.
2. `pip install onnxruntime` into the Python the service uses.
3. Copy `anime.py`, `tools/bench_anime.py` and the model to the Pi. The model goes in `~/photobooth/models/`.
4. Stop the booth with `sudo systemctl stop photobooth.service`.
5. Run the bench once each for SIDE = 256, 384 and 512, on a real capture from `~/photobooth/captures/`.
6. Run `free -m`.

- [ ] **Step 5: Pick `max_side`**

Choose the largest side where:
- `second` is at most 30 s, and
- `peak_rss` is at most `available` (from `free -m` with the booth stopped) minus 150 MB, which is headroom for the camera, screen and strip.

If 256 fails either rule, stop and go back to the spec's approaches. Write the chosen value into Task 5.

---

### Task 5: Wire the 4-press toggle into the booth

**Files:**
- Modify: `photobooth.py` (imports near line 1; state near line 88; `compose_portrait_display` :331; `_live_preview_cache_key` :346; `_ensure_live_preview_base` :373; `save_finished_strip` :573; `clear_live_strip` :584; `take_next_photo` :605; `handle_short_presses` :940)
- Modify: `README.md`

**Interfaces:**
- Consumes: `anime.AnimeStyler(max_side=<value from Task 4>)` and `anime.AnimeUnavailable`.
- Produces: in `photobooth.py`, `anime_on: bool`, `_anime_cache: dict[int, tuple[Image, Image]]`, `displayed_photos() -> list`, `toggle_anime() -> None`.

- [ ] **Step 1: Add state and `displayed_photos()`**

- Add `import anime` and a module-level `styler = anime.AnimeStyler(max_side=<Task 4 value>)`.
- Add `anime_on = False` and `_anime_cache = {}`.
- `displayed_photos()` returns `live_photos`, with each photo swapped for `_anime_cache[id(p)][1]` when `anime_on` is set and the photo is in the cache.
- Use `displayed_photos()` instead of `live_photos` in `compose_portrait_display`, `_ensure_live_preview_base` and `save_finished_strip`.
- Add `anime_on` to the `_live_preview_cache_key` tuple.

- [ ] **Step 2: Add the conversion helpers and `toggle_anime()`**

- `_stylize_into_cache(photo, banner)`: if `id(photo)` is not cached, show `update_lcd(overlay_text=banner)`, run `styler.stylize`, and store `(photo, styled)`.
- `_drop_queued_presses()`: empty `action_queue`, but put any `"shutdown"` action back.
- `toggle_anime()`:
  - **Turning off:** set `anime_on = False`, call `_invalidate_live_preview()` and `save_preview()`, then `flash_message("ANIME OFF", 0.6)`.
  - **Turning on:** convert each taken photo with the banner `f"ANIME {i}/{n}..."`.
    - On `AnimeUnavailable`: print the error, `flash_message("ANIME UNAVAILABLE", 1.0)`, leave anime off, and return.
    - Otherwise: set `anime_on = True`, then `_invalidate_live_preview()`, `save_preview()` and `flash_message("ANIME ON", 0.6)`.
  - **Either way:** call `_drop_queued_presses()` in a `finally`.
- In `handle_short_presses` creation mode, add `elif count == 4: toggle_anime()`. Browse mode already ignores 4 presses.

- [ ] **Step 3: Hook capture and new strip**

- `take_next_photo`: after storing the photo, if `anime_on`, call `_stylize_into_cache(img, "ANIME...")`.
  - On `AnimeUnavailable`: set `anime_on = False` and flash `ANIME UNAVAILABLE`.
  - Then call `_drop_queued_presses()`.
- `clear_live_strip`: set `anime_on = False` and clear `_anime_cache`.

- [ ] **Step 4: Update `README.md`**

- Add a row to the button table: `| 4 short | Anime style on/off for this strip (originals kept) | — |`.
- Add a setup section with these steps:
  1. Check that `uname -m` prints `aarch64`.
  2. `pip install onnxruntime` on the Pi.
  3. On the laptop, run `python tools/export_onnx.py`.
  4. Copy the model to the Pi: `scp models/face_paint_512_v2.onnx username@photobooth.local:~/photobooth/models/`.
  5. Copy the module to the Pi: `scp anime.py username@photobooth.local:~/photobooth/`.

- [ ] **Step 5: Static check and unit tests**

Run: `.venv/bin/python -m py_compile photobooth.py && .venv/bin/pytest tests -v`
Expected: no output from `py_compile`, and 10 passed.

- [ ] **Step 6: Commit**

```bash
git add photobooth.py README.md
git commit -m "feat: four presses toggle anime style for the current strip"
```

- [ ] **Step 7 (human, on the Pi): Manual checks**

Copy `photobooth.py` and `anime.py` to the Pi, run `sudo systemctl restart photobooth.service`, and watch `journalctl -u photobooth.service -f`.

1. **Take 2 photos, then press 4 times.** Expected: `ANIME 1/2...`, then `ANIME 2/2...`, then the strip shows anime with `ANIME ON`.
2. **On a fresh strip, press 4 times before taking any photo.** Expected: `ANIME ON` right away. The next photo shows `ANIME...` and appears in anime style.
3. **Press 4 times again.** Expected: the originals are back instantly with `ANIME OFF`.
4. **Fill the strip with anime on, then press once.** Expected: the strip saved in `strips/archive/` is in anime style. The new strip starts with anime off, and `captures/` holds the unmodified originals.
5. **Press the button repeatedly during a conversion.** Expected: no extra photos or frame changes afterwards.
6. **Watch memory.** In a second SSH session, watch `free -m` during check 4. Expected: the service is not killed, and `journalctl` has no OOM messages.
7. **Missing model.** Rename the model file on the Pi and press 4 times. Expected: `ANIME UNAVAILABLE`, and the booth keeps working. Then rename it back.
