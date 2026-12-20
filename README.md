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

In create mode the screen shows a ‹ button left of the strip and a › button
right of it. Tap › for the next frame and ‹ for the previous one. Anywhere in
the black column beside the strip counts, not only the drawn button. It goes
through every frame in number order (frame1, frame2, … frame10) and wraps
around; 3- and 4-photo frames are mixed, and moving to a 3-photo frame drops
a 4th photo already taken. A "3 / 10" banner shows which frame is on. Taps on
the strip do nothing, and taps during the countdown, an anime conversion or a
banner are ignored. Browse mode doesn't use touch.

Why buttons and not swiping: on this resistive screen the booth only gets where a press
starts but no positions while the finger moves, so a swipe can't be seen.

## Touch setup

The screen's touch is resistive (an XPT2046 chip, which Linux calls
ADS7846). It talks to the Pi over SPI on the GPIO pins, not over USB or HDMI,
and needs a firm press.

1. Power off the Pi and the screen.
2. The screen isn't stacked on the Pi, so connect 6 jumper wires from the
   screen's socket to the **same pin numbers** on the Pi. Match the screen
   end by the labels printed next to its socket:

   | Screen pin | Label | Pi pin | Pi name |
   | --- | --- | --- | --- |
   | 19 | TP_SI | 19 | GPIO 10 (MOSI) |
   | 20 | GND | 20 | GND |
   | 21 | TP_SO | 21 | GPIO 9 (MISO) |
   | 22 | TP_IRQ | 22 | GPIO 25 |
   | 23 | TP_SCK | 23 | GPIO 11 (SCLK) |
   | 26 | TP_CS | 26 | GPIO 7 (CE1) |

   Don't connect the screen's 5V pins (2 and 4): the screen has its own
   power. The button on GPIO 16 (pin 36) doesn't use any of these pins.

3. Turn on the touch driver. Check that the last `[...]` section in
   `/boot/firmware/config.txt` is `[all]` (add `[all]` if not), then:

   ```
   sudo cp /boot/firmware/config.txt /boot/firmware/config.txt.bak-touch
   echo 'dtoverlay=ads7846,cs=1,penirq=25,penirq_pull=2,speed=50000,keep_vref_on=0,swapxy=1,pmax=4095,xohms=150,xmin=200,xmax=3900,ymin=200,ymax=3900' | sudo tee -a /boot/firmware/config.txt
   sudo reboot
   ```

   This line is from OSOYOO's `hdmi480320` script, with two changes:
   `swapxy=1` (as in OSOYOO's newer guide; without it left/right on the
   screen is read as up/down) and `pmax` raised from 255 so lighter presses
   count. Don't run that script
   itself: it rewrites `config.txt`, turns off KMS and undoes the 720×480
   setting. Skip OSOYOO's X11 / `xinput_calibrator` steps too: the booth
   doesn't run a desktop.

4. Leave the screen's rotation at 0°. The booth draws the UI turned -90°
   itself and turns touches back the same way in code.
5. Check it works (stop the booth first if it's running):

   ```
   cd ~/photobooth && python3 tools/touch_probe.py
   ```

   A white dot should land under your finger. With the booth upright, tap
   the top-left corner: it should print `portrait` near `(0, 0)`. Tap the
   left and right edges: they should print `< PREVIOUS button` and
   `> NEXT button`.

If nothing happens, `grep -i ads7846 /proc/interrupts` after a few presses:
a count of 0 means the press signal isn't reaching the Pi (check the wires).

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

   To save the hotspot so the Pi joins it on its own, with home Wi-Fi as a
   fallback, follow [docs/hotspot-setup.md](docs/hotspot-setup.md).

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

## Start at boot

`systemd/photobooth.service` starts the booth when the Pi powers on and
restarts it if it crashes. It runs as your user, from `~/photobooth`. Install
it once on the Pi:

```
cd ~/photobooth && git pull
sed "s/__USER__/$USER/g" systemd/photobooth.service | sudo tee /etc/systemd/system/photobooth.service
sudo systemctl daemon-reload
sudo systemctl enable --now photobooth.service
```

Check it: `journalctl -u photobooth.service -f` should show
`LCD initialized: (720, 480)` and `Touch devices: 1`, and the booth should
be on the screen. Then `sudo reboot` and check it comes back by itself.

While the service runs it owns the screen, so stop it before running
`python3 photobooth.py` or `tools/touch_probe.py` by hand:
`sudo systemctl stop photobooth.service`.

After `git pull` with new code: `sudo systemctl restart photobooth.service`.

To turn it off for good: `sudo systemctl disable --now photobooth.service`.

## Useful commands

shutdown Pi safely:

`sudo shutdown -h now`

copy photobooth.py to Pi:

`scp photobooth.py touch.py username@photobooth.local:~/photobooth/`

copy frames and jsons to Pi:

`scp frames/* username@photobooth.local:~/photobooth/frames/`

photobooth service logs (see "Start at boot"):

`journalctl -u photobooth.service -f`

stop the photobooth service:

`sudo systemctl stop photobooth.service`

restart the photobooth service:

`sudo systemctl restart photobooth.service`
