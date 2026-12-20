# photobooth

Code for Overtinker's portable photobooth.

## Button interface:

| Presses | Create Mode | Browse Mode |
| --- | --- | --- |
| 1 short | Take a photo (or save the strip + start a new one if it's full) | Next older strip |
| 2 short | Next frame design | Next newer strip |
| 3 short | Switch between 3-photo and 4-photo | Print two copies side by side |
| 4 short | Anime style on/off for this strip (originals kept) | — |
| Long press (1s+) | Switch to browse | Switch to create |
| Super long press (6s+) | Shut down | Shut down |

## Anime style setup

Four short presses turns the photos in the current strip into anime style
(AnimeGANv2) and back. It runs on the Pi with ONNX Runtime, offline.

1. Check the Pi runs 64-bit Raspberry Pi OS: `uname -m` must print `aarch64`.
2. On the Pi, install ONNX Runtime into the Python the service uses: `pip install onnxruntime`
3. On a laptop, export the model (one time):

   ```
   python3 -m venv .venv-export
   .venv-export/bin/pip install -r tools/requirements-export.txt
   .venv-export/bin/python tools/export_onnx.py
   ```

4. Copy the model to the Pi:

   `ssh username@photobooth.local mkdir -p ~/photobooth/models`

   `scp models/face_paint_512_v2.onnx username@photobooth.local:~/photobooth/models/`

5. Copy the anime module and the benchmark to the Pi:

   `scp anime.py username@photobooth.local:~/photobooth/`

   `scp -r tools username@photobooth.local:~/photobooth/`

6. Pick the photo size for the Pi's memory. `ANIME_MAX_SIDE` in
   `photobooth.py` starts at 256. To try a bigger size:
   1. With the booth running, cycle through every frame (2 presses) and fill a
      strip, then note the booth's memory: `ps -o rss= -C python3` (KB).
   2. Stop the booth (`sudo systemctl stop photobooth.service`), note
      `MemAvailable` from `grep MemAvailable /proc/meminfo`, then run
      `python tools/bench_anime.py <a capture.jpg> 384` (and 512).
   3. A size fits if `second` is 30 s or less and
      booth memory + (bench `peak_rss` − 70 MB) is at least 100 MB below `MemAvailable`.

   Each conversion also checks free memory first and shows `ANIME UNAVAILABLE`
   instead of running out of memory.

If the model or ONNX Runtime is missing, the model fails, or memory is short,
four presses shows `ANIME UNAVAILABLE` and the booth keeps working.

Run the tests on a laptop:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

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
