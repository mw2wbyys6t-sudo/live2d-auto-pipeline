"""Reproduce the pinned anime-head ONNX from verified local upstream files.

No files are downloaded. Supply network.py and model/UNet.pth from the source
revision below. Conversion requires torch 2.14.1, torchvision, onnx and
onnxruntime on the build machine. Runtime inference uses ONNX alone.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

REVISION = "7107bfc64610cec5b9e64a2c16a4f011b5f513e5"
NETWORK_SHA256 = "6fdb6278788156000a24e69f963eee2926698421c031479ae465704a4033412a"
WEIGHTS_SHA256 = "96c2a509b3eb1b2083b5384bbc30808dc205f370c513ee930e644edc0ea4688d"
OUTPUT_SHA256 = "85e7862ce5c241877b59e778c07f2d20685408ef39033f045e44448c28463a61"


def verified_bytes(path: Path, expected: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular local source file")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Source SHA-256 does not match the pinned upstream revision")
    return data


def convert(network: Path, weights: Path, output: Path) -> dict:
    source = verified_bytes(network, NETWORK_SHA256).decode("utf-8")
    verified_bytes(weights, WEIGHTS_SHA256)
    # The full checkpoint contains the encoder weights. Prevent the upstream
    # constructor from downloading an unused ImageNet checkpoint first.
    before = "weights=MobileNet_V2_Weights.IMAGENET1K_V1"
    if source.count(before) != 1:
        raise ValueError("Unexpected upstream constructor")
    source = source.replace(before, "weights=None")
    import numpy as np
    import onnxruntime as ort
    import torch
    if torch.__version__.split("+")[0] != "2.14.1":
        raise ValueError("Reproducible export requires torch 2.14.1")
    torch.set_num_threads(4)
    torch.manual_seed(1234)
    namespace = {}
    exec(compile(source, "pinned_anime_head_network.py", "exec"), namespace)
    model = namespace["UNet"]().eval()
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
    tensor = torch.rand(1, 3, 512, 512)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".building.onnx")
    try:
        torch.onnx.export(model, tensor, str(temporary), input_names=["pixel_values"],
                          output_names=["probabilities"], opset_version=17, dynamo=False)
        actual_hash = hashlib.sha256(temporary.read_bytes()).hexdigest()
        if actual_hash != OUTPUT_SHA256:
            raise ValueError("Export bytes differ from the approved graph. Review before updating the release inventory.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.enable_cpu_mem_arena = False
        session = ort.InferenceSession(str(temporary), options, providers=["CPUExecutionProvider"])
        comparisons = []
        with torch.inference_mode():
            for seed in (1234, 5678):
                torch.manual_seed(seed)
                value = torch.rand_like(tensor)
                expected = model(value).numpy()
                result = session.run(None, {"pixel_values": value.numpy()})[0]
                error = np.abs(result - expected)
                agreement = float((result.argmax(1) == expected.argmax(1)).mean())
                if float(error.max()) >= .001 or agreement < .9999:
                    raise ValueError("ONNX inference parity failed")
                comparisons.append({"seed": seed, "maximum_absolute_error": float(error.max()),
                                    "mean_absolute_error": float(error.mean()), "label_agreement": agreement})
        del session
        temporary.replace(output)
        report = {"source": "https://github.com/siyeong0/Anime-Face-Segmentation",
                  "revision": REVISION, "license": "MIT", "network_sha256": NETWORK_SHA256,
                  "weights_sha256": WEIGHTS_SHA256, "onnx_sha256": actual_hash,
                  "bytes": output.stat().st_size, "comparisons": comparisons,
                  "training_data_license": "Undocumented by upstream. Review for your distribution requirements.",
                  "scope": "Seven coarse classes on anime head crops"}
        output.with_suffix(".reproduction.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report
    finally:
        if temporary.exists():
            temporary.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(convert(args.network, args.weights, args.output), indent=2))
