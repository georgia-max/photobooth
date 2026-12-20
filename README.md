# photobooth

Code for Overtinker's portable photobooth.

## Button interface:

| Presses | Create Mode | Browse Mode |
| --- | --- | --- |
| 1 short | Take a photo (or save the strip + start a new one if it's full) | Next older strip |
| 2 short | Next frame | Next newer strip |
| 3 short | Previous frame | Print two copies side by side |
| 4 short | Anime style on/off for this strip via OpenAI (originals kept) | — |
| Long press (1s+) | Switch to browse | Switch to create |
| Super long press (6s+) | Shut down | Shut down |

## Touch: changing frames

In create mode, swipe left on the screen for the next frame and right for the
previous one. It goes through every frame in number order (frame1, frame2, …
frame10) and wraps around; 3- and 4-photo frames are mixed, and moving to a
3-photo frame drops a 4th photo already taken. A "3 / 10" banner shows which
frame is on. Taps do nothing, and swipes made during the countdown, an anime
conversion or a banner are ignored. Browse mode doesn't use touch.

## Touch setup

From OSOYOO's guide for this screen: touch is a USB device, plug-and-play, no
driver to install.

1. The Zero 2 W has one USB data port (the micro-USB marked **USB**, not
   **PWR**). Plug a **powered** micro-USB OTG hub into it, then plug both the
   printer and the screen's Type-C touch port into the hub. The touch port
   also powers the screen.
2. Leave the screen's rotation at 0°: don't use the screen's
   brightness+power rotate, the desktop's Screen Configuration or
   `xinput_calibrator`. The booth draws the UI turned -90° itself and turns
   touches back the same way in code.
3. Check it works:

   ```
   sudo systemctl stop photobooth.service
   cd ~/photobooth && python3 tools/touch_probe.py
   sudo systemctl start photobooth.service
   ```

   Tap the corner that is top-left with the booth upright: it should print
   `portrait` near `(0, 0)`. Swipe left and right: it should print
   `SWIPE NEXT` and `SWIPE PREVIOUS`.

## Screen setup

The OSOYOO 3.5" screen doesn't accept its native 480×320 over HDMI, so the Pi
defaults to 1280×720 and the picture gets letterboxed and stretched. Set HDMI
to 720×480 instead: it is 3:2 like the panel and exactly the size of the
rotated UI, so it fills the screen with nothing resized on the Pi.

1. Back up the boot file:

   `sudo cp /boot/firmware/cmdline.txt /boot/firmware/cmdline.txt.bak`

2. Add the mode to the end of its single line:

   `sudo sed -i '1 s/$/ video=HDMI-A-1:720x480@60/' /boot/firmware/cmdline.txt`

3. `sudo reboot`. The booth log should show `LCD initialized: (720, 480)`.

To undo: `sudo cp /boot/firmware/cmdline.txt.bak /boot/firmware/cmdline.txt && sudo reboot`.
To list the modes the screen accepts: `cat /sys/class/drm/card?-HDMI-A-1/modes`.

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

`scp photobooth.py touch.py username@photobooth.local:~/photobooth/`

copy frames and jsons to Pi:

`scp frames/* username@photobooth.local:~/photobooth/frames/`

debug photobooth service (it runs on boot):

`journalctl -u photobooth.service -f`

stop the photobooth service:

`sudo systemctl stop photobooth.service`

restart the photobooth service:

`sudo systemctl restart photobooth.service`
