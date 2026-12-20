# Anime via OpenAI image edits — design

Date: 2026-12-19 · Size: small change · Branch: `feat/anime-openai-api`
Builds on: `2026-12-19-anime-toggle-design.md` (the 4-press toggle stays as built).

## Intent

The on-Pi AnimeGANv2 model fits the Pi Zero 2 W's memory only at 256 px, and the
result looked bad (smeared faces, soft). Send each photo over Wi-Fi (the
owner's iPhone hotspot) to OpenAI's image-edit API instead, which produces a
real anime illustration that keeps the person recognisable.

## Goals

- Same button behaviour as before: four quick presses switch the whole strip
  between normal and anime; four more switch back instantly; photos taken while
  anime is on are converted as they're taken; saving saves what's on screen.
- Anime quality matching the spike: `gpt-image-2.6-flare`, quality `medium`.
- A full strip converts in about the time of one photo (~8–10 s) by sending
  all photos at once.
- No new Python packages on the Pi.

## Non-goals

- Working offline. With no internet the booth shows `ANIME UNAVAILABLE`.
- Keeping the on-Pi model as a fallback (removed; PR #1 keeps that version).
- Retrying failed requests automatically (pressing 4 again retries).

## Anti-goals

- The API key never goes into the repo, the logs or the screen.
- A failed or slow request never crashes or freezes the booth for longer than
  the timeout.
- Raw captures in `~/photobooth/captures/` stay untouched originals.

## Approaches considered

Where the anime is made:

| Option | Trade-off |
|---|---|
| On-Pi AnimeGANv2 (PR #1) | Offline, but 256 px max and the result looked bad |
| Laptop on the hotspot running AnimeGANv2 | Free and private, but needs the laptop at every event; same subtle style |
| Hosted AnimeGAN (e.g. Replicate) | Cheap, but still the subtle style |
| **OpenAI image edits (picked)** | Real anime look, ~7–9 s per photo, ~$0.04 per photo; faces go to OpenAI |

Spike on a real booth capture: low zoomed in and changed the framing; medium
kept the framing; high was hard to tell from medium. Picked medium.

On-Pi model as offline fallback: **removed** (owner's call). It looked bad and
it costs onnxruntime, a model file and memory limits on the Pi.

## Design

### `anime.py` — same module, new engine

```python
class AnimeUnavailable(Exception): ...

class AnimeStyler:
    def __init__(self, client=None): ...
    def stylize(self, img: PIL.Image.Image) -> PIL.Image.Image: ...
```

- `stylize` center-crops the input to 3:2, sends it as JPEG, and returns the
  anime image resized to that crop's size (1280×720 in → 1080×720 out).
  The model outputs 1536×1024 (3:2) for any input, so sending 3:2 keeps the
  framing identical. The strip's slot crop (960×690) then shows the same area
  for the original and the anime version.
- Seam: `client`, a callable `(jpeg_bytes) -> image_bytes`. Adapters: the
  OpenAI client (default) and a fake in tests.
- The OpenAI client: `POST https://api.openai.com/v1/images/edits`, multipart,
  `model=gpt-image-2.6-flare`, `quality=medium`, `size=1536x1024`, the spike's
  prompt; stdlib `urllib` only; 60 s timeout.
- API key: `OPENAI_API_KEY` from the environment, else from
  `~/.photobooth.env` (`OPENAI_API_KEY=...` line). Read on the first
  `stylize`, never at import.
- Every failure (no key, no network, timeout, HTTP error including a content
  refusal, bad response, undecodable image) raises `AnimeUnavailable` with a
  message that never contains the key.
- Removed: onnxruntime loading, padding, `max_side`, the memory check.

### `photobooth.py`

- `toggle_anime()` converts all not-yet-converted photos at once with a thread
  pool (up to 4), showing `ANIME 0/4...` and updating the count as each finishes.
- If any photo fails: the ones that succeeded stay cached, anime stays off,
  `ANIME UNAVAILABLE` flashes. Pressing 4 again only re-sends the failed ones.
- Removed: `ANIME_MAX_SIDE`, `_free_memory_for_conversion`.
- Everything else from the toggle design stays: `displayed_photos()`, the cache,
  dropping presses queued during the wait, reset on a new strip.

### Repo and Pi

- Delete `tools/export_onnx.py`, `tools/bench_anime.py`,
  `tools/requirements-export.txt`; drop `onnxruntime` from `requirements-dev.txt`.
- README: replace the on-Pi setup with: create an OpenAI key, put it in
  `~/.photobooth.env` on the Pi with `chmod 600`, connect the Pi to the hotspot.
  Note that guests' photos are sent to OpenAI.
- On the Pi, `onnxruntime` and `~/photobooth/models/` can be removed (optional).

## My calls (correct any)

- Model `gpt-image-2.6-flare` (newest model on the account; the spike used it).
- If one photo of a strip fails, anime stays off for the whole strip.
- No automatic retry.
- 60 s timeout per request.
- Key file path `~/.photobooth.env`, the same file used on the laptop.

## Testing

- `tests/test_anime.py` rewritten around a fake client: 3:2 crop sent, output
  size equals the crop size, JPEG sent, key never appears in error messages,
  every failure becomes `AnimeUnavailable`, missing key raises without any
  network call.
- One opt-in live test (skipped unless `OPENAI_API_KEY` is available) that
  converts a small image for real.
- Booth wiring checked by hand on the Pi.
