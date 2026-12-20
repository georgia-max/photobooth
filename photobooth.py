from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime
from queue import Queue
import json
import os
import time
import subprocess
import tempfile

from gpiozero import Button
from PIL import Image, ImageDraw, ImageFont
from picamera2 import Picamera2
import numpy as np
import pygame

import anime
import touch


BUTTON_GPIO = 16

LONG_PRESS_SECONDS = 1.0
SHUTDOWN_PRESS_SECONDS = 6.0

DOUBLE_CLICK_SECONDS = 0.4

BASE = Path.home() / "photobooth"
FRAME_DIR = BASE / "frames"
STRIP_DIR = BASE / "strips"
CAPTURE_DIR = BASE / "captures"
ARCHIVE_DIR = STRIP_DIR / "archive"

for d in [FRAME_DIR, STRIP_DIR, CAPTURE_DIR, ARCHIVE_DIR]:
    d.mkdir(parents=True, exist_ok=True)

STRIP_W, STRIP_H = 1200, 3600
PRINT_W, PRINT_H = STRIP_W * 2, STRIP_H

DEFAULT_SLOTS = [
    (120, 180, 960, 690),
    (120, 990, 960, 690),
    (120, 1800, 960, 690),
    (120, 2610, 960, 690),
]

CAPTURE_W, CAPTURE_H = 1280, 720
PREVIEW_W, PREVIEW_H = 640, 360
LIVE_PREVIEW_FPS = 8
SLOT_BLEED = 5

USE_LCD = True

PORTRAIT_UI_W = 480
PORTRAIT_UI_H = 720
PORTRAIT_TO_LCD_ROTATION = -90

PRINTER_NAME = None
PRINT_OPTIONS = [
    "-o", "PageSize=Postcard.Borderless",
]
PRINT_SCALE = 96


picam2 = Picamera2()
camera_config = picam2.create_still_configuration(
    main={"size": (CAPTURE_W, CAPTURE_H)},
    lores={"size": (PREVIEW_W, PREVIEW_H), "format": "YUV420"},
)
picam2.configure(camera_config)
picam2.start()
time.sleep(1.5)


pygame.init()

lcd = None

if USE_LCD:
    try:
        lcd = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        pygame.mouse.set_visible(False)
        print(f"LCD initialized: {lcd.get_size()}")
        try:
            from pygame._sdl2 import touch as _sdl_touch

            print(f"Touch devices: {_sdl_touch.get_num_devices()}")
        except Exception as e:
            print(f"Could not count touch devices: {e}")
    except Exception as e:
        lcd = None
        print(f"LCD not available: {e}")


frames = sorted(FRAME_DIR.glob("*.png"), key=touch.frame_sort_key)
current_frame_index = 0

live_photos = [None, None, None, None]
current_slot = 0

styler = anime.AnimeStyler()
anime_on = False
# id(original) -> (original, styled). Holding the original keeps its id unique.
_anime_cache = {}

mode = "creation"

browse_strips = []
browse_index = 0

try:
    button = Button(BUTTON_GPIO, pull_up=True, bounce_time=0.05)
except Exception as e:
    print(f"Button creation failed: {type(e).__name__}: {e}")
    raise

press_started = None

action_queue = Queue()

_slot_cache = {}
_frame_img_cache = {}
_frame_cfg_cache = {}

_live_preview_key = None
_live_preview_photos = None
_live_preview_frame = None
_live_preview_slot_box = None
_live_preview_last_ts = 0.0


def displayed_photos():
    if not anime_on:
        return live_photos
    return [
        _anime_cache[id(p)][1] if p is not None and id(p) in _anime_cache else p
        for p in live_photos
    ]


def _clear_photo_cache():
    _slot_cache.clear()
    _invalidate_live_preview()


def _invalidate_live_preview():
    global _live_preview_key, _live_preview_photos, _live_preview_frame
    global _live_preview_slot_box
    _live_preview_key = None
    _live_preview_photos = None
    _live_preview_frame = None
    _live_preview_slot_box = None


def _mtime(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def center_crop_to_slot(img, slot_w, slot_h, resample=Image.LANCZOS):
    img = img.convert("RGB")
    src_w, src_h = img.size

    target_ratio = slot_w / slot_h
    src_ratio = src_w / src_h

    if src_ratio > target_ratio:
        new_w = int(src_h * target_ratio)
        left = (src_w - new_w) // 2
        img = img.crop((left, 0, left + new_w, src_h))
    else:
        new_h = int(src_w / target_ratio)
        top = (src_h - new_h) // 2
        img = img.crop((0, top, src_w, top + new_h))

    return img.resize((slot_w, slot_h), resample)


def load_frame_image(frame_index):
    if not frames or frame_index < 0 or frame_index >= len(frames):
        return None

    frame_path = frames[frame_index]
    mtime = _mtime(frame_path)

    cached = _frame_img_cache.get(frame_index)
    if cached is not None and cached[0] == mtime:
        return cached[1]

    frame = Image.open(frame_path).convert("RGBA")
    frame = frame.resize((STRIP_W, STRIP_H), Image.LANCZOS)
    _frame_img_cache[frame_index] = (mtime, frame)
    return frame


def load_current_frame():
    return load_frame_image(current_frame_index)


def _normalize_slots(raw):
    return [tuple(int(v) for v in slot) for slot in raw]


def _load_frame_config(frame_path):
    slots = DEFAULT_SLOTS

    sidecar = frame_path.with_suffix(".json")
    if sidecar.exists():
        try:
            data = json.loads(sidecar.read_text())
            if isinstance(data, dict):
                if data.get("slots"):
                    slots = _normalize_slots(data["slots"])
            else:
                slots = _normalize_slots(data)
        except Exception as e:
            print(f"Bad frame config {sidecar.name}, using defaults: {e}")

    return slots


def frame_slots(frame_index):
    if not frames or frame_index < 0 or frame_index >= len(frames):
        return DEFAULT_SLOTS

    frame_path = frames[frame_index]
    mtime = _mtime(frame_path.with_suffix(".json"))

    cached = _frame_cfg_cache.get(frame_index)
    if cached is not None and cached[0] == mtime:
        return cached[1]

    slots = _load_frame_config(frame_path)
    _frame_cfg_cache[frame_index] = (mtime, slots)
    return slots


def current_frame_slots():
    return frame_slots(current_frame_index)


def frame_slot_count(frame_index):
    return len(frame_slots(frame_index))


def current_capacity():
    return frame_slot_count(current_frame_index)


def strip_is_full():
    return current_slot >= current_capacity() and current_capacity() > 0


def resize_live_photos(new_capacity):
    global live_photos, current_slot

    new_photos = [None] * new_capacity
    for i in range(min(len(live_photos), new_capacity)):
        new_photos[i] = live_photos[i]
    live_photos = new_photos
    if current_slot > new_capacity:
        current_slot = new_capacity
    while current_slot > 0 and (
        current_slot > new_capacity or live_photos[current_slot - 1] is None
    ):
        current_slot -= 1


def _fitted_slot_image(photo, bleed_w, bleed_h):
    key = (id(photo), bleed_w, bleed_h)
    cached = _slot_cache.get(key)
    if cached is not None:
        return cached

    fitted = center_crop_to_slot(photo, bleed_w, bleed_h).convert("RGBA")
    _slot_cache[key] = fitted
    return fitted


def compose_single_strip(strip_photos, frame_index=None, include_frame=True):
    strip = Image.new("RGBA", (STRIP_W, STRIP_H), "white")

    if frame_index is None:
        frame_index = current_frame_index

    slots = frame_slots(frame_index)

    for i, photo in enumerate(strip_photos):
        if photo is None:
            continue
        if i >= len(slots):
            break

        x, y, w, h = slots[i]
        left = max(0, x - SLOT_BLEED)
        top = max(0, y - SLOT_BLEED)
        right = min(STRIP_W, x + w + SLOT_BLEED)
        bottom = min(STRIP_H, y + h + SLOT_BLEED)

        fitted = _fitted_slot_image(photo, right - left, bottom - top)
        strip.alpha_composite(fitted, (left, top))

    if include_frame:
        frame = load_frame_image(frame_index)
        if frame is not None:
            strip.alpha_composite(frame, (0, 0))

    return strip


def portrait_strip_layout(area_box=None):
    if area_box is None:
        area_box = (0, 0, PORTRAIT_UI_W, PORTRAIT_UI_H)
    ax, ay, aw, ah = area_box
    scale = min(aw / STRIP_W, ah / STRIP_H)
    sw = max(1, int(STRIP_W * scale))
    sh = max(1, int(STRIP_H * scale))
    px = ax + (aw - sw) // 2
    py = ay + (ah - sh) // 2
    return px, py, sw, sh


def paste_strip_into_area(canvas, strip_img, area_box):
    x, y, w, h = area_box

    img = strip_img.convert("RGB")
    img.thumbnail((w, h), Image.LANCZOS)

    paste_x = x + (w - img.width) // 2
    paste_y = y + (h - img.height) // 2

    canvas.paste(img, (paste_x, paste_y))


def compose_portrait_display():
    canvas = Image.new("RGB", (PORTRAIT_UI_W, PORTRAIT_UI_H), "black")
    full_area = (0, 0, PORTRAIT_UI_W, PORTRAIT_UI_H)

    strip = None
    if mode == "browse" and browse_strips:
        browse_path = browse_strips[browse_index]
        try:
            strip = Image.open(browse_path).convert("RGB")
        except Exception as e:
            print(f"Could not open saved strip: {e}")
            strip = None

    if strip is None:
        strip = compose_single_strip(displayed_photos())

    paste_strip_into_area(canvas, strip, full_area)
    return canvas


def should_show_live_preview():
    return (
        lcd is not None
        and mode == "creation"
        and not strip_is_full()
        and 0 <= current_slot < current_capacity()
    )


def _live_preview_cache_key():
    return (
        current_slot,
        current_frame_index,
        tuple(id(p) if p is not None else None for p in live_photos),
        anime_on,
        _mtime(frames[current_frame_index]) if frames else None,
        _mtime(frames[current_frame_index].with_suffix(".json")) if frames else None,
    )


def _ensure_live_preview_base():
    global _live_preview_key, _live_preview_photos, _live_preview_frame
    global _live_preview_slot_box

    key = _live_preview_cache_key()
    if (
        key == _live_preview_key
        and _live_preview_photos is not None
        and _live_preview_slot_box is not None
    ):
        return True

    slots = current_frame_slots()
    if current_slot < 0 or current_slot >= len(slots):
        _invalidate_live_preview()
        return False

    photos_strip = compose_single_strip(displayed_photos(), include_frame=False)
    px, py, sw, sh = portrait_strip_layout()
    photos_scaled = photos_strip.convert("RGB").resize((sw, sh), Image.BILINEAR)

    photos_canvas = Image.new("RGB", (PORTRAIT_UI_W, PORTRAIT_UI_H), "black")
    photos_canvas.paste(photos_scaled, (px, py))

    frame = load_current_frame()
    frame_canvas = None
    if frame is not None:
        frame_scaled = frame.resize((sw, sh), Image.BILINEAR)
        frame_canvas = Image.new("RGBA", (PORTRAIT_UI_W, PORTRAIT_UI_H), (0, 0, 0, 0))
        frame_canvas.paste(frame_scaled, (px, py), frame_scaled)

    x, y, w, h = slots[current_slot]
    left = max(0, x - SLOT_BLEED)
    top = max(0, y - SLOT_BLEED)
    right = min(STRIP_W, x + w + SLOT_BLEED)
    bottom = min(STRIP_H, y + h + SLOT_BLEED)
    slot_box = (
        px + int(left * sw / STRIP_W),
        py + int(top * sh / STRIP_H),
        max(1, int((right - left) * sw / STRIP_W)),
        max(1, int((bottom - top) * sh / STRIP_H)),
    )

    _live_preview_key = key
    _live_preview_photos = photos_canvas
    _live_preview_frame = frame_canvas
    _live_preview_slot_box = slot_box
    return True


def capture_preview_image():
    # Lores is YUV420 on Pi; fall back to the main still stream.
    try:
        yuv = picam2.capture_array("lores")
        rgb = picam2.helpers.yuv420_to_rgb(yuv)
        return Image.fromarray(rgb, "RGB")
    except Exception:
        pass

    arr = picam2.capture_array("main")
    if arr is None or arr.ndim != 3 or arr.shape[2] < 3:
        return None
    return Image.fromarray(np.ascontiguousarray(arr[:, :, :3]), "RGB")


def update_live_slot_preview(overlay_text=None, force=False):
    global _live_preview_last_ts

    if not should_show_live_preview():
        return False

    now = time.monotonic()
    if not force and now - _live_preview_last_ts < (1.0 / LIVE_PREVIEW_FPS):
        return False

    if not _ensure_live_preview_base():
        return False

    try:
        cam = capture_preview_image()
    except Exception as e:
        print(f"Live preview capture failed: {e}")
        return False
    if cam is None:
        return False

    sx, sy, sw, sh = _live_preview_slot_box
    fitted = center_crop_to_slot(cam, sw, sh, resample=Image.BILINEAR)

    canvas = _live_preview_photos.copy()
    canvas.paste(fitted, (sx, sy))
    if _live_preview_frame is not None:
        canvas = canvas.convert("RGBA")
        canvas.alpha_composite(_live_preview_frame)
        canvas = canvas.convert("RGB")

    _live_preview_last_ts = now
    update_lcd(canvas, overlay_text=overlay_text, fast=True)
    return True


def pil_to_pygame_surface(img):
    img = img.convert("RGB")
    return pygame.image.fromstring(img.tobytes(), img.size, "RGB")


def _draw_centered_banner(img, text):
    draw = ImageDraw.Draw(img, "RGBA")

    try:
        font = ImageFont.load_default(size=24)
    except TypeError:
        font = ImageFont.load_default()

    lines = text.split("\n")
    line_sizes = []
    max_w = 0
    total_h = 0
    line_gap = 6
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        line_sizes.append((w, h, bbox[0], bbox[1]))
        max_w = max(max_w, w)
        total_h += h
    if len(lines) > 1:
        total_h += line_gap * (len(lines) - 1)

    cx = img.width // 2
    cy = img.height // 2
    pad = 12

    box = [
        cx - max_w // 2 - pad,
        cy - total_h // 2 - pad,
        cx + max_w // 2 + pad,
        cy + total_h // 2 + pad,
    ]
    draw.rectangle(box, fill=(0, 0, 0, 190))

    y = cy - total_h // 2
    for (w, h, bx, by), line in zip(line_sizes, lines):
        draw.text(
            (cx - w // 2 - bx, y - by),
            line,
            font=font,
            fill=(255, 255, 255, 255),
        )
        y += h + line_gap


_frame_button_cache = None


def _strip_width_on_screen():
    return portrait_strip_layout()[2]


def _draw_frame_buttons(img):
    """Draw the ‹ › frame buttons in the black columns beside the strip."""
    global _frame_button_cache

    if _frame_button_cache is None:
        boxes = touch.button_boxes(
            PORTRAIT_UI_W, PORTRAIT_UI_H, _strip_width_on_screen()
        )
        _frame_button_cache = [
            (touch.button_image(direction, w, h), (x, y))
            for direction, (x, y, w, h) in boxes.items()
        ]
    for button, position in _frame_button_cache:
        img.paste(button, position, button)


def update_lcd(img=None, overlay_text=None, fast=False):
    if lcd is None:
        return

    try:
        pygame.event.pump()

        screen_w, screen_h = lcd.get_size()

        if img is None:
            img = compose_portrait_display()

        if mode == "creation" or overlay_text is not None:
            img = img.copy()
        if mode == "creation":
            _draw_frame_buttons(img)
        if overlay_text is not None:
            _draw_centered_banner(img, overlay_text)

        img = img.rotate(PORTRAIT_TO_LCD_ROTATION, expand=True)

        img_w, img_h = img.size
        scale = min(screen_w / img_w, screen_h / img_h)

        new_w = int(img_w * scale)
        new_h = int(img_h * scale)

        resample = Image.BILINEAR if fast else Image.LANCZOS
        img = img.resize((new_w, new_h), resample)
        surface = pil_to_pygame_surface(img)

        lcd.fill((0, 0, 0))

        x = (screen_w - new_w) // 2
        y = (screen_h - new_h) // 2

        lcd.blit(surface, (x, y))
        pygame.display.flip()

    except pygame.error as e:
        print(f"LCD update failed: {e}")


def flash_message(text, seconds=1.0):
    if lcd is None:
        return

    update_lcd(overlay_text=text)
    time.sleep(seconds)
    update_lcd()


def save_preview():
    _invalidate_live_preview()
    preview = compose_portrait_display()

    path = BASE / "current_preview.jpg"
    preview.save(path, quality=90)

    print(f"Preview updated: {path}")

    update_lcd(preview)


def save_finished_strip():
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    jpg_archive_path = ARCHIVE_DIR / f"strip_{timestamp}.jpg"

    strip = compose_single_strip(displayed_photos())
    strip.convert("RGB").save(jpg_archive_path, quality=95)

    print("")
    print("FINISHED STRIP SAVED")
    print(f"JPG archive: {jpg_archive_path}")
    print("")

    return jpg_archive_path


def clear_live_strip():
    global live_photos, current_slot, anime_on

    anime_on = False
    _anime_cache.clear()
    capacity = current_capacity()
    live_photos = [None] * capacity
    current_slot = 0
    _clear_photo_cache()


def start_fresh_strip():
    clear_live_strip()
    print("Started a fresh strip.")
    save_preview()


def save_and_advance():
    save_finished_strip()
    start_fresh_strip()
    flash_message("STRIP SAVED", seconds=0.8)


def _stylize_all(photos):
    """Convert photos not yet in the cache, all at once over the network.

    Shows ANIME n/total... as each one finishes. Photos that succeed stay
    cached, so a retry only re-sends the ones that failed. Raises
    AnimeUnavailable if any photo failed.
    """
    todo = [p for p in photos if id(p) not in _anime_cache]
    if not todo:
        return

    def show_progress(done):
        banner = f"ANIME {done}/{len(todo)}..."
        print(banner)
        update_lcd(overlay_text=banner)

    show_progress(0)
    errors = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(styler.stylize, p): p for p in todo}
        for done, future in enumerate(as_completed(futures), start=1):
            photo = futures[future]
            try:
                _anime_cache[id(photo)] = (photo, future.result())
            except anime.AnimeUnavailable as e:
                errors.append(e)
            show_progress(done)
    if errors:
        raise errors[0]


def _drop_queued_presses():
    # Presses made while converting would fire stale actions afterwards.
    keep_shutdown = False
    while not action_queue.empty():
        action, ts = action_queue.get_nowait()
        if action == "shutdown":
            keep_shutdown = True
    if keep_shutdown:
        action_queue.put(("shutdown", time.monotonic()))


def _anime_unavailable(err):
    global anime_on

    anime_on = False
    print(f"Anime unavailable: {err}")
    flash_message("ANIME UNAVAILABLE", seconds=1.0)


def toggle_anime():
    global anime_on

    if anime_on:
        anime_on = False
        _invalidate_live_preview()
        save_preview()
        flash_message("ANIME OFF", seconds=0.6)
        return

    taken = [p for p in live_photos if p is not None]
    try:
        _stylize_all(taken)
    except anime.AnimeUnavailable as e:
        _anime_unavailable(e)
        save_preview()
        return
    finally:
        _drop_queued_presses()

    anime_on = True
    _invalidate_live_preview()
    save_preview()
    flash_message("ANIME ON", seconds=0.6)
    # Presses made while the result was being drawn are stale too.
    _drop_queued_presses()


def take_next_photo():
    global current_slot

    capacity = current_capacity()
    if current_slot >= capacity:
        print("Strip is already full; not taking another photo.")
        return

    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    capture_path = CAPTURE_DIR / f"capture_{timestamp}.jpg"

    print(f"Capturing photo {current_slot + 1}/{capacity}...")
    picam2.capture_file(str(capture_path))

    img = Image.open(capture_path).convert("RGB")
    if img.width > CAPTURE_W or img.height > CAPTURE_H:
        img.thumbnail((CAPTURE_W, CAPTURE_H), Image.BILINEAR)
    live_photos[current_slot] = img

    converted = anime_on
    if converted:
        try:
            _stylize_all([img])
        except anime.AnimeUnavailable as e:
            _anime_unavailable(e)

    current_slot += 1

    save_preview()

    if current_slot >= capacity:
        print("Strip full. Press again to save and start a new strip.")
        flash_message("STRIP FULL", seconds=0.6)

    if converted:
        # Presses made during the conversion or the redraw would fire stale
        # actions (a surprise photo or saving the strip).
        _drop_queued_presses()


def browsable_paths():
    entries = []
    for path in ARCHIVE_DIR.glob("*.jpg"):
        if path.name.endswith("_base.jpg") or path.name.endswith("_clean.jpg"):
            continue
        entries.append(path)
    return sorted(entries, key=lambda p: _mtime(p) or 0, reverse=True)


def enter_browse_mode():
    global mode, browse_strips, browse_index

    browse_strips = browsable_paths()
    if not browse_strips:
        print("Nothing saved to browse yet.")
        flash_message("NOTHING TO BROWSE", seconds=1.0)
        return False

    mode = "browse"
    browse_index = 0
    print(
        f"Entered browse mode: {browse_index + 1}/{len(browse_strips)}: "
        f"{browse_strips[browse_index].name}"
    )
    save_preview()
    flash_message("BROWSE", seconds=0.6)
    return True


def enter_creation_mode(announce=True):
    global mode

    if mode != "creation":
        mode = "creation"
        if announce:
            print("Returned to creation mode.")
            flash_message("CREATE", seconds=0.6)
        save_preview()


def toggle_mode():
    if mode == "creation":
        enter_browse_mode()
    else:
        enter_creation_mode()


def _refresh_browse_list():
    global browse_index, browse_strips

    browse_strips = browsable_paths()
    if not browse_strips:
        print("Nothing left to browse.")
        enter_creation_mode()
        return False

    if browse_index >= len(browse_strips):
        browse_index = len(browse_strips) - 1
    return True


def browse_step(step):
    global browse_index

    if not _refresh_browse_list():
        return

    browse_index = (browse_index + step) % len(browse_strips)

    print(
        f"Browsing {browse_index + 1}/{len(browse_strips)}: "
        f"{browse_strips[browse_index].name}"
    )
    save_preview()


def change_frame(direction):
    """Go to the next (touch.NEXT) or previous frame, across all frames.

    Moving to a frame with fewer slots drops the photos that no longer fit.
    """
    global current_frame_index

    if not frames:
        print("No frame PNGs found in ~/photobooth/frames")
        return

    old_capacity = current_capacity()
    current_frame_index = touch.step_frame(current_frame_index, direction, len(frames))
    new_capacity = current_capacity()

    if new_capacity != old_capacity:
        dropped = [p for p in live_photos[new_capacity:] if p is not None]
        resize_live_photos(new_capacity)
        if dropped:
            for photo in dropped:
                _anime_cache.pop(id(photo), None)
            _clear_photo_cache()
            print(f"Removed {len(dropped)} photo(s) to fit {new_capacity}-picture frame.")

    print(
        f"Changed frame to: {frames[current_frame_index].name} "
        f"(slots={new_capacity})"
    )
    save_preview()
    flash_message(f"{current_frame_index + 1} / {len(frames)}", seconds=0.6)


def load_strip_image(path):
    try:
        strip = Image.open(path).convert("RGB")
    except Exception as e:
        print(f"Could not open saved strip: {e}")
        return None

    if strip.size != (STRIP_W, STRIP_H):
        strip = strip.resize((STRIP_W, STRIP_H), Image.LANCZOS)
    return strip


def make_duplicate_print(strip_img):
    print_img = Image.new("RGB", (PRINT_W, PRINT_H), "white")
    print_img.paste(strip_img, (0, 0))
    print_img.paste(strip_img, (STRIP_W, 0))
    return print_img


def detect_printer():
    if PRINTER_NAME:
        return PRINTER_NAME

    try:
        result = subprocess.run(
            ["lpstat", "-p"], capture_output=True, text=True, timeout=10
        )
    except Exception:
        return None

    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "printer":
            name = parts[1]
            low = name.lower()
            if "selphy" in low or "cp1500" in low or "canon" in low:
                return name

    return None


def _prepare_print_image(path):
    # Shrink onto a white canvas so borderless overscan crops margin, not strips.
    if PRINT_SCALE >= 100:
        return str(path), None

    try:
        img = Image.open(path).convert("RGB")
    except Exception as e:
        print(f"Could not prepare print image {path}: {e}")
        return str(path), None

    w, h = img.size
    scale = PRINT_SCALE / 100.0
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    shrunk = img.resize((new_w, new_h), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), "white")
    canvas.paste(shrunk, ((w - new_w) // 2, (h - new_h) // 2))

    try:
        fd, tmp_path = tempfile.mkstemp(prefix="print_", suffix=".jpg")
        os.close(fd)
        canvas.save(tmp_path, quality=95)
        return tmp_path, tmp_path
    except Exception as e:
        print(f"Could not write scaled print image: {e}")
        return str(path), None


def send_to_printer(path):
    printer = detect_printer()

    print_path, temp_path = _prepare_print_image(path)

    cmd = ["lp"]
    if printer:
        cmd += ["-d", printer]
    cmd += PRINT_OPTIONS + [print_path]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        print("Print failed: `lp` not found (is CUPS installed?)")
        return False
    except Exception as e:
        print(f"Print failed: {e}")
        return False
    finally:
        if temp_path is not None:
            try:
                Path(temp_path).unlink()
            except OSError:
                pass

    if result.returncode != 0:
        print(f"Print failed (rc={result.returncode}): {result.stderr.strip()}")
        return False

    print(f"Print submitted: {result.stdout.strip()}")
    return True


def print_current_browsed_item():
    if not browse_strips:
        return

    path = browse_strips[browse_index]
    strip = load_strip_image(path)
    if strip is None:
        return

    fd, tmp = tempfile.mkstemp(prefix="print_", suffix=".jpg")
    os.close(fd)
    tmp_path = Path(tmp)
    try:
        make_duplicate_print(strip).save(tmp_path, quality=95)
        print(f"Built duplicate print: {tmp_path}")
        if send_to_printer(tmp_path):
            flash_message("PRINT SENT", seconds=1.0)
        else:
            flash_message("PRINT FAILED", seconds=1.0)
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass

    save_preview()


def shutdown_pi():
    print("Very-long press: shutting down Pi safely...")

    if lcd is not None:
        try:
            screen_w, screen_h = lcd.get_size()

            img = Image.new("RGB", (PORTRAIT_UI_W, PORTRAIT_UI_H), "black")
            _draw_centered_banner(img, "Shutting down...")
            img = img.rotate(PORTRAIT_TO_LCD_ROTATION, expand=True)

            img_w, img_h = img.size
            scale = min(screen_w / img_w, screen_h / img_h)
            new_w = int(img_w * scale)
            new_h = int(img_h * scale)
            img = img.resize((new_w, new_h), Image.LANCZOS)
            surface = pil_to_pygame_surface(img)

            lcd.fill((0, 0, 0))
            x = (screen_w - new_w) // 2
            y = (screen_h - new_h) // 2
            lcd.blit(surface, (x, y))
            pygame.display.flip()
            time.sleep(1)
        except Exception as e:
            print(f"Could not show shutdown screen: {e}")

    subprocess.run(["sudo", "-n", "shutdown", "now"], check=False)


def handle_short_presses(count):
    if mode == "browse":
        if count == 1:
            browse_step(1)
        elif count == 2:
            browse_step(-1)
        elif count == 3:
            print_current_browsed_item()
        else:
            print(f"Browse mode: ignoring {count} short presses")
        return

    if count == 1:
        if strip_is_full():
            save_and_advance()
        else:
            take_next_photo()
    elif count == 2:
        change_frame(touch.NEXT)
    elif count == 3:
        change_frame(touch.PREVIOUS)
    elif count == 4:
        toggle_anime()
    else:
        print(f"Creation mode: ignoring {count} short presses")


def on_press():
    global press_started
    press_started = time.monotonic()


def on_release():
    global press_started

    if press_started is None:
        return

    now = time.monotonic()
    duration = now - press_started
    press_started = None

    if duration >= SHUTDOWN_PRESS_SECONDS:
        action_queue.put(("shutdown", now))
    elif duration >= LONG_PRESS_SECONDS:
        action_queue.put(("toggle_mode", now))
    else:
        action_queue.put(("short", now))


button.when_pressed = on_press
button.when_released = on_release


def _touch_down_from_event(event):
    """(u, v) for a finger or mouse press, u and v 0..1 across the screen."""
    if event.type == pygame.FINGERDOWN:
        return event.x, event.y
    if event.type == pygame.MOUSEBUTTONDOWN:
        if getattr(event, "touch", False):
            return None  # SDL's mouse copy of a finger event
        screen_w, screen_h = lcd.get_size()
        return event.pos[0] / screen_w, event.pos[1] / screen_h
    return None


def handle_touch_events():
    """Change frame on a tap of the ‹ › buttons in create mode.

    Acts on the press, not the release: the resistive screen often reports
    one tap as several short presses, and the presses after the first are
    dropped with the banner that follows. Returns True if it changed frame.
    """
    for event in pygame.event.get():
        point = _touch_down_from_event(event)
        if point is None or mode != "creation":
            continue
        x, y = touch.lcd_to_portrait(
            *point, PORTRAIT_TO_LCD_ROTATION, PORTRAIT_UI_W, PORTRAIT_UI_H
        )
        direction = touch.tap_direction(x, PORTRAIT_UI_W, _strip_width_on_screen())
        target = {touch.PREVIOUS: "< button", touch.NEXT: "> button"}.get(
            direction, "strip (nothing)"
        )
        print(f"Tap at ({x:.0f}, {y:.0f}) -> {target}")
        if direction is not None:
            change_frame(direction)
            return True
    return False


def drop_queued_touches():
    # Taps made while the booth was busy (countdown, anime, a banner)
    # would change frame afterwards.
    if lcd is not None:
        pygame.event.clear()

resize_live_photos(current_capacity())


print("")
print("Vintage photobooth app started.")
print("Modes: create (default) and browse — long press to switch.")
print("")

save_preview()

pending_short_time = None
short_press_count = 0

try:
    while True:
        busy = False
        if lcd is not None:
            busy = handle_touch_events()

        while not action_queue.empty():
            action, ts = action_queue.get()

            if action == "shutdown":
                pending_short_time = None
                short_press_count = 0
                shutdown_pi()
            elif action == "toggle_mode":
                pending_short_time = None
                short_press_count = 0
                toggle_mode()
                busy = True
            elif action == "short":
                short_press_count += 1
                pending_short_time = ts
            else:
                print(f"Unknown action: {action}")

        if (
            pending_short_time is not None
            and time.monotonic() - pending_short_time > DOUBLE_CLICK_SECONDS
        ):
            count = short_press_count
            pending_short_time = None
            short_press_count = 0
            handle_short_presses(count)
            busy = True

        if busy:
            drop_queued_touches()

        update_live_slot_preview()
        time.sleep(0.03)

except KeyboardInterrupt:
    print("Exiting! Bye!")

finally:
    picam2.stop()
    pygame.quit()
