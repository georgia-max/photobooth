"""Turn photos into anime style with OpenAI's image-edit API.

The rest of the booth only needs `AnimeStyler.stylize(img) -> img` and
`AnimeUnavailable`. Cropping, the HTTP request, the API key and error handling
stay in here. Only the Python standard library and Pillow are used, so the Pi
needs nothing new installed.
"""

import base64
import io
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from PIL import Image

API_URL = "https://api.openai.com/v1/images/edits"
MODEL = "gpt-image-2.6-flare"
QUALITY = "medium"
SIZE = "1536x1024"  # the model always answers in 3:2
TIMEOUT_SECONDS = 60
# Describes the hand-painted Japanese animated film look rather than naming a
# studio: same result, and less likely to be refused.
PROMPT = (
    "Repaint this photo as a frame from a hand-painted Japanese animated film: "
    "soft watercolor and gouache textures, warm natural light, gentle cel shading, "
    "simple expressive faces with soft rosy cheeks, lush painterly background, "
    "nostalgic and cozy mood. Keep the same person, face, expression, pose, "
    "clothing and framing."
)

# OPENAI_API_KEY comes from the environment, else from this file.
ENV_FILE = Path.home() / ".photobooth.env"

_ASPECT = 3 / 2


class AnimeUnavailable(Exception):
    """The anime conversion can't run right now (no key, no network, API error)."""


def _read_api_key():
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        return key
    try:
        for line in ENV_FILE.read_text().splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "OPENAI_API_KEY":
                key = value.strip().strip("'\"")
                if key:
                    return key
    except OSError:
        pass
    raise AnimeUnavailable(f"no OPENAI_API_KEY in the environment or {ENV_FILE}")


def _multipart(fields, filename, data):
    boundary = uuid.uuid4().hex
    body = b""
    for name, value in fields.items():
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()
    body += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="image"; '
        f'filename="{filename}"\r\nContent-Type: image/jpeg\r\n\r\n'
    ).encode() + data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def openai_client(jpeg_bytes):
    """Send a JPEG to OpenAI image edits; return the anime image's bytes."""
    key = _read_api_key()

    def redact(text):
        return text.replace(key, "***")

    body, content_type = _multipart(
        {"model": MODEL, "prompt": PROMPT, "quality": QUALITY, "size": SIZE, "n": "1"},
        "photo.jpg",
        jpeg_bytes,
    )
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": content_type},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            reply = json.load(response)
        return base64.b64decode(reply["data"][0]["b64_json"])
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read())["error"]["message"]
        except Exception:
            detail = e.reason
        raise AnimeUnavailable(redact(f"OpenAI HTTP {e.code}: {detail}")) from None
    except Exception as e:
        raise AnimeUnavailable(redact(f"OpenAI request failed: {e}")) from None


def _center_crop(img, aspect):
    w, h = img.size
    if w / h > aspect:
        new_w = max(1, round(h * aspect))
        left = (w - new_w) // 2
        return img.crop((left, 0, left + new_w, h))
    new_h = max(1, round(w / aspect))
    top = (h - new_h) // 2
    return img.crop((0, top, w, top + new_h))


class AnimeStyler:
    def __init__(self, client=None):
        self._client = client or openai_client

    def stylize(self, img):
        """Return an anime version of the center 3:2 part of `img`.

        The result has the size of that crop (1280x720 -> 1080x720). Takes
        ~8 s over the network. Safe to call from several threads at once.
        Raises AnimeUnavailable on any failure.
        """
        crop = _center_crop(img.convert("RGB"), _ASPECT)
        buf = io.BytesIO()
        crop.save(buf, "JPEG", quality=90)

        try:
            reply = self._client(buf.getvalue())
        except AnimeUnavailable:
            raise
        except Exception as e:
            raise AnimeUnavailable(f"anime conversion failed: {e}") from None

        try:
            out = Image.open(io.BytesIO(reply))
            out.load()
        except Exception as e:
            raise AnimeUnavailable(f"anime reply was not an image: {e}") from None
        return out.convert("RGB").resize(crop.size, Image.LANCZOS)
