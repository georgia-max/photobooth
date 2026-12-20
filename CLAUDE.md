# photobooth

## Hardware

- **Computer: Raspberry Pi Zero 2 W** ([specs](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/))
  - RP3A0, 1GHz quad-core 64-bit Arm Cortex-A53
  - **512MB RAM**: memory is the tightest limit; keep heavy work (e.g. ML models) small and lazy-loaded
  - 2.4GHz Wi-Fi, Bluetooth 4.2, mini HDMI, CSI-2 camera connector, micro USB power
- **Display: OSOYOO 3.5" HDMI capacitive touch screen** ([product](https://osoyoo.store/products/3-5-hdmi-capacitive-touch-screen), [Amazon B01N447AEY](https://www.amazon.com/dp/B01N447AEY))
  - 480×320 native, video over HDMI (mini HDMI on the Zero 2 W); larger HDMI inputs are scaled down
  - The screen doesn't offer 480×320 over HDMI, so the Pi is set to 720×480 (3:2, same as the rotated UI) with `video=HDMI-A-1:720x480@60` in `/boot/firmware/cmdline.txt`. Without it the Pi picks 1280×720 and the picture is letterboxed and stretched. Steps in README "Screen setup".
  - Touch: USB (the screen's Type-C port), plug-and-play, no driver. Used only to swipe between frames in create mode; everything else is the one GPIO button. Touches are turned back to portrait in code (`touch.lcd_to_portrait`); the screen's own rotation stays at 0°
  - The Zero 2 W has one USB data port, so the printer and the touch cable share a powered micro-USB OTG hub
  - The code draws a 480×720 portrait UI and rotates it -90° to fill the 3:2 landscape screen (`PORTRAIT_TO_LCD_ROTATION` in `photobooth.py`)

## Agent skills

### Issue tracker

Issues live in GitHub Issues on georgia-max/photobooth (via `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
