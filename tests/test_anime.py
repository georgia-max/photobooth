import base64
import io
import json
import os
import urllib.error
import urllib.request

import pytest
from PIL import Image

import anime


def png_bytes(size, color=(200, 100, 50)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


class FakeClient:
    """Stands in for OpenAI: records what was sent, returns a 1536x1024 image."""

    def __init__(self, reply=None):
        self.sent = []
        self.reply = reply if reply is not None else png_bytes((1536, 1024))

    def __call__(self, jpeg_bytes):
        self.sent.append(jpeg_bytes)
        return self.reply


@pytest.fixture
def no_key(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(anime, "ENV_FILE", tmp_path / "missing.env")


@pytest.fixture
def key_file(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env = tmp_path / ".photobooth.env"
    env.write_text("# booth secrets\nOPENAI_API_KEY=sk-test-123\n")
    monkeypatch.setattr(anime, "ENV_FILE", env)
    return "sk-test-123"


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def image_reply():
    reply = {"data": [{"b64_json": base64.b64encode(png_bytes((1536, 1024))).decode()}]}
    return FakeResponse(json.dumps(reply).encode())


# --- AnimeStyler with a fake client -------------------------------------------

def test_sends_center_3x2_crop_as_jpeg():
    client = FakeClient()
    anime.AnimeStyler(client).stylize(Image.new("RGB", (1280, 720)))
    sent = Image.open(io.BytesIO(client.sent[0]))
    assert sent.format == "JPEG"
    assert sent.size == (1080, 720)


def test_returns_rgb_at_crop_size():
    out = anime.AnimeStyler(FakeClient()).stylize(Image.new("RGB", (1280, 720)))
    assert out.mode == "RGB" and out.size == (1080, 720)


def test_portrait_input_is_cropped_to_3x2():
    client = FakeClient()
    out = anime.AnimeStyler(client).stylize(Image.new("RGB", (720, 1280)))
    assert Image.open(io.BytesIO(client.sent[0])).size == (720, 480)
    assert out.size == (720, 480)


def test_non_rgb_input_is_sent_as_rgb_jpeg():
    client = FakeClient()
    anime.AnimeStyler(client).stylize(Image.new("RGBA", (300, 200)))
    assert Image.open(io.BytesIO(client.sent[0])).mode == "RGB"


def test_client_error_becomes_unavailable():
    def broken(jpeg_bytes):
        raise OSError("network is unreachable")

    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler(broken).stylize(Image.new("RGB", (300, 200)))


def test_undecodable_reply_becomes_unavailable():
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler(FakeClient(reply=b"not an image")).stylize(
            Image.new("RGB", (300, 200))
        )


# --- The default OpenAI client, with the network faked ------------------------

def test_missing_key_raises_without_network(no_key, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("must not call the network without a key")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    with pytest.raises(anime.AnimeUnavailable, match="OPENAI_API_KEY"):
        anime.AnimeStyler().stylize(Image.new("RGB", (300, 200)))


def test_sends_key_model_and_quality_and_decodes_reply(key_file, monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"] = req.full_url
        seen["auth"] = req.get_header("Authorization")
        seen["body"] = req.data
        seen["timeout"] = timeout
        return image_reply()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = anime.AnimeStyler().stylize(Image.new("RGB", (1280, 720)))

    assert out.size == (1080, 720)
    assert seen["url"] == "https://api.openai.com/v1/images/edits"
    assert seen["auth"] == f"Bearer {key_file}"
    assert seen["timeout"] == 60
    for field in [b"gpt-image-2.6-flare", b"medium", b"1536x1024"]:
        assert field in seen["body"]


def test_env_var_key_wins_over_file(key_file, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env")
    seen = {}

    def fake_urlopen(req, timeout):
        seen["auth"] = req.get_header("Authorization")
        return image_reply()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    anime.AnimeStyler().stylize(Image.new("RGB", (300, 200)))
    assert seen["auth"] == "Bearer sk-from-env"


def test_http_error_becomes_unavailable_without_leaking_key(key_file, monkeypatch):
    def rejected(req, timeout):
        body = json.dumps({"error": {"message": f"Incorrect API key provided: {key_file}"}})
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(body.encode()))

    monkeypatch.setattr(urllib.request, "urlopen", rejected)
    with pytest.raises(anime.AnimeUnavailable) as err:
        anime.AnimeStyler().stylize(Image.new("RGB", (300, 200)))
    assert key_file not in str(err.value)
    assert "401" in str(err.value)


def test_timeout_becomes_unavailable(key_file, monkeypatch):
    def slow(req, timeout):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", slow)
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (300, 200)))


def test_reply_without_image_becomes_unavailable(key_file, monkeypatch):
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, timeout: FakeResponse(b'{"data": []}')
    )
    with pytest.raises(anime.AnimeUnavailable):
        anime.AnimeStyler().stylize(Image.new("RGB", (300, 200)))


# --- Opt-in live call (costs ~$0.04): RUN_LIVE_OPENAI=1 pytest -k live ---------

@pytest.mark.skipif(os.environ.get("RUN_LIVE_OPENAI") != "1", reason="set RUN_LIVE_OPENAI=1")
def test_live_openai_conversion():
    out = anime.AnimeStyler().stylize(Image.new("RGB", (480, 320), (120, 160, 200)))
    assert out.size == (480, 320) and out.mode == "RGB"
