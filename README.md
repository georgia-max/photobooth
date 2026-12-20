# photobooth

Code for Overtinker's portable photobooth.

## Button interface:

| Presses | Create Mode | Browse Mode |
| --- | --- | --- |
| 1 short | Take a photo (or save the strip + start a new one if it's full) | Next older strip |
| 2 short | Next frame design | Next newer strip |
| 3 short | Switch between 3-photo and 4-photo | Print two copies side by side |
| 4 short | Anime style on/off for this strip via OpenAI (originals kept) | — |
| Long press (1s+) | Switch to browse | Switch to create |
| Super long press (6s+) | Shut down | Shut down |

## Anime style setup

Four short presses send the photos in the current strip to OpenAI's image-edit
API (`gpt-image-2.6-flare`, medium quality) and show them as anime
illustrations; four more switch back. All photos are sent at once, so a strip
takes about 8–10 s. It costs roughly $0.04 per photo.

**Guests' photos are sent to OpenAI.** Consider a sign at the booth.

1. Create an API key at https://platform.openai.com/api-keys (billing must be
   set up on the account).
2. On the Pi, save the key where only your user can read it:

   `printf 'OPENAI_API_KEY=sk-...\n' > ~/.photobooth.env && chmod 600 ~/.photobooth.env`

3. Connect the Pi to the internet (e.g. your phone's hotspot):

   `sudo nmcli device wifi connect "<hotspot name>" password "<password>"`

4. Get the code on the Pi: `cd ~/photobooth && git pull` (or `scp anime.py photobooth.py`).

Nothing else needs installing: `anime.py` only uses Python's standard library
and Pillow.

If there is no key, no internet, or OpenAI refuses or times out (60 s), four
presses shows `ANIME UNAVAILABLE` and the booth keeps working. Photos that did
convert are kept, so pressing 4 again only re-sends the ones that failed.

Run the tests on a laptop:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

One real call to OpenAI (~$0.04): `RUN_LIVE_OPENAI=1 .venv/bin/pytest -k live`

## Useful commands

shutdown Pi safely:

`sudo shutdown -h now`

copy photobooth.py to Pi:

`scp photobooth.py username@photobooth.local:~/photobooth/`

copy frames and jsons to Pi:

`scp frames/* username@photobooth.local:~/photobooth/frames/`

debug photobooth service (it runs on boot):

`journalctl -u photobooth.service -f`

stop the photobooth service:

`sudo systemctl stop photobooth.service`

restart the photobooth service:

`sudo systemctl restart photobooth.service`
