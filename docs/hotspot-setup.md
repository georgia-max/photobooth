# Switch the Pi from home Wi-Fi to a phone hotspot

Use a phone hotspot when the booth runs away from home Wi-Fi. Anime mode needs
internet to reach OpenAI.

The hotspot is saved as a second network with a higher priority. Home Wi-Fi
stays saved as a fallback:

- Hotspot on: the Pi joins the hotspot.
- Hotspot off: the Pi falls back to home Wi-Fi.

Takes about 5 minutes. Do it once; after that the Pi joins the hotspot on its
own.

## 1. Turn on the hotspot in 2.4 GHz mode

The Pi Zero 2 W only supports 2.4 GHz Wi-Fi.

- **iPhone:** Settings → Personal Hotspot → turn on **Allow Others to Join**
  and **Maximize Compatibility**
- **Android:** Hotspot settings → AP band → **2.4 GHz**

## 2. Find the hotspot's exact name

SSH into the Pi over home Wi-Fi:

```
ssh username@photobooth.local
```

With the hotspot on, list the networks the Pi can see:

```
nmcli device wifi list
```

Copy the name from the `SSID` column exactly. iPhones usually use a curly
apostrophe (`Name’s iPhone`), not a straight one (`Name's iPhone`). If the name
doesn't match exactly, the Pi never connects.

## 3. Save the hotspot

Replace the name and password with your own:

```
sudo nmcli connection add type wifi con-name hotspot ssid "<hotspot name>" \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "<password>" \
  connection.autoconnect-priority 10
```

This only saves the network. It doesn't switch yet, so your SSH session stays
up.

## 4. Switch and test with only the phone

1. Leave the phone's hotspot screen open.
2. Restart the Pi: unplug the power and plug it back in.
3. Within about 1 minute, the phone should show **1 connection**:
   - **iPhone:** green banner at the top, or the hotspot icon in Control Center
   - **Android:** Hotspot settings → Connected devices
4. At the booth, take a strip and press the button **4 times**:
   - Photos turn anime in about 10 s: the Pi is online.
   - `ANIME UNAVAILABLE`: no internet, or no API key in `~/.photobooth.env`.

## If it doesn't connect

| Symptom | Cause | Fix |
|---|---|---|
| Phone shows 0 connections | Wrong hotspot name or password, or 5 GHz | Check step 1, then re-save the hotspot (below) |
| `photobooth.local` not found on the hotspot | mDNS not working on this phone | Run `hostname -I` on the Pi (keyboard), then `ssh username@<IP>` |
| Pi stays on home Wi-Fi | Hotspot was off when the Pi booted | Turn the hotspot on and restart the Pi |

To re-save the hotspot with a corrected name or password:

```
sudo nmcli connection delete hotspot
```

Then run step 3 again.

## Useful commands

| What | Command |
|---|---|
| Which network is the Pi on? | `nmcli connection show --active` |
| Switch to the hotspot now (drops SSH over home Wi-Fi) | `sudo nmcli connection up hotspot` |
| Check internet | `ping -c 3 api.openai.com` |
| Stop preferring the hotspot | `sudo nmcli connection modify hotspot connection.autoconnect-priority 0` |
