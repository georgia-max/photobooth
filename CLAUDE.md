# photobooth

## Hardware

- **Computer: Raspberry Pi Zero 2 W** ([specs](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/))
  - RP3A0, 1GHz quad-core 64-bit Arm Cortex-A53
  - **512MB RAM**: memory is the tightest limit; keep heavy work (e.g. ML models) small and lazy-loaded
  - 2.4GHz Wi-Fi, Bluetooth 4.2, mini HDMI, CSI-2 camera connector, micro USB power
- **Display: OSOYOO 3.5" HDMI resistive touch screen** ([setup guide](https://osoyoo.com/2023/08/06/osoyoo-3-5-inch-hdmi-screen-v2-0-introduction), [Amazon B01N447AEY](https://www.amazon.com/dp/B01N447AEY))
  - 480×320 native, video over HDMI (mini HDMI on the Zero 2 W); larger HDMI inputs are scaled down
  - The screen doesn't offer 480×320 over HDMI, so the Pi is set to 720×480 (3:2, same as the rotated UI) with `video=HDMI-A-1:720x480@60` in `/boot/firmware/cmdline.txt`. Without it the Pi picks 1280×720 and the picture is letterboxed and stretched. Steps in README "Screen setup".
  - Touch: XPT2046 (ADS7846) resistive, over SPI on the GPIO pins, not USB. The screen is not stacked on the Pi, so 6 jumper wires connect its socket to the same-numbered Pi pins (19, 20, 21, 22, 23, 26), and `/boot/firmware/config.txt` has a `dtoverlay=ads7846,...` line. `swapxy=1` (without it the touch axes are swapped against the picture) and `pmax=4095` (the vendor's 255 drops light presses). Steps in README "Touch setup". Needs a firm press
  - Touch is used only for the ‹ › frame buttons beside the strip in create mode (pygame gets no positions mid-drag from this screen, so swipes didn't work); everything else is the one GPIO button. Touches are turned back to portrait in code (`touch.lcd_to_portrait`); the screen's own rotation stays at 0°
  - The code draws a 480×720 portrait UI and rotates it -90° to fill the 3:2 landscape screen (`PORTRAIT_TO_LCD_ROTATION` in `photobooth.py`)

## Agent skills

### Issue tracker

Issues live in GitHub Issues on georgia-max/photobooth (via `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
