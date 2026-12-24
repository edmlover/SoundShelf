"""Local CLAP2 sidecar. Audio stays on this machine and travels over a private pipe."""

import argparse
import json
import sys
from pathlib import Path


def respond(**values):
    print(json.dumps(values, ensure_ascii=False, allow_nan=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    import numpy as np
    import open_clip
    import torch

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    cuda = torch.cuda.is_available()
    if args.probe:
        respond(torch=torch.__version__, openClip=open_clip.__version__,
                cuda=cuda, gpu=torch.cuda.get_device_name(0) if cuda else "")
        return
    if args.device == "cuda" and not cuda:
        raise RuntimeError("此 Python 环境未检测到 CUDA，请选 CPU 或连接支持 CUDA 的环境")
    device = "cuda" if cuda and args.device != "cpu" else "cpu"
    model, _, factory = open_clip.create_model_and_transforms(
        "local-dir:" + args.model.resolve().as_posix(), precision="fp32", device="cpu"
    )
    model.eval()
    prep = factory(max_seq_len=1504)
    # The installed label banks already contain the text embeddings.
    del model.text
    try:
        model.audio.to(device)
    except RuntimeError:
        if args.device != "auto":
            raise
        device = "cpu"
        model.audio.to(device)
    respond(ready=True, device=device)
    source = sys.stdin.buffer
    with torch.inference_mode():
        for header in source:
            count = int(header)
            if not 0 < count <= 960000:
                raise ValueError("无效的 CLAP2 音频长度")
            raw = source.read(count * 4)
            if len(raw) != count * 4:
                break
            try:
                audio = torch.from_numpy(np.frombuffer(raw, dtype="<f4").copy()).unsqueeze(0)
                data = {key: val[None].to(device) for key, val in prep((audio, 32000)).items()}
                with torch.autocast("cuda", dtype=torch.bfloat16, enabled=(device == "cuda" and count >= 320000)):
                    result = model.encode_audio(data, normalize=True).float().cpu()
                respond(vector=torch.nn.functional.normalize(result, dim=-1)[0].tolist())
            except Exception as exc:
                respond(error=str(exc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        respond(error=str(exc))
        raise SystemExit(1) from None
