"""Export AnimeGANv2 (face_paint_512_v2) to ONNX for the Pi. Run on a laptop.

    python3 -m venv .venv-export
    .venv-export/bin/pip install -r tools/requirements-export.txt
    .venv-export/bin/python tools/export_onnx.py

Then copy models/face_paint_512_v2.onnx to ~/photobooth/models/ on the Pi.
"""

import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

HUB_REPO = "georgia-max/animegan2-pytorch"
WEIGHTS = "face_paint_512_v2"
PARITY_SHAPES = [(1, 3, 384, 384), (1, 3, 288, 512), (1, 3, 216, 384)]
# Outputs are in [-1, 1] and become 8-bit pixels; stay under one pixel level.
PARITY_TOLERANCE = 2 / 255


def main(out_path: Path = Path("models/face_paint_512_v2.onnx")) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    model = torch.hub.load(
        HUB_REPO, "generator", pretrained=WEIGHTS, trust_repo=True
    ).eval()

    dummy = torch.zeros(1, 3, 384, 384)
    dynamic = {2: "height", 3: "width"}
    torch.onnx.export(
        model,
        dummy,
        str(out_path),
        input_names=["input"],
        output_names=["output"],
        dynamic_axes={"input": dynamic, "output": dynamic},
        opset_version=17,
        dynamo=False,
    )
    print(f"exported {out_path} ({out_path.stat().st_size / 1e6:.1f} MB)")

    session = ort.InferenceSession(str(out_path), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(0)
    for shape in PARITY_SHAPES:
        x = rng.uniform(-1, 1, size=shape).astype(np.float32)
        with torch.no_grad():
            expected = model(torch.from_numpy(x)).numpy()
        actual = session.run(None, {"input": x})[0]
        diff = float(np.abs(expected - actual).max())
        if actual.shape != expected.shape or diff >= PARITY_TOLERANCE:
            sys.exit(f"parity FAILED {shape} shape={actual.shape} diff={diff}")
        print(f"parity OK {shape} {diff:.2e}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("models/face_paint_512_v2.onnx"))
