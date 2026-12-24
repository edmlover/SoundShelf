"""Benchmark the official CLAP2 checkpoints on this PC without writing to the catalog."""

import argparse
import gc
import json
import random
import sqlite3
import statistics
import time
from pathlib import Path

import open_clip
import soundfile as sf
import torch
from torch.nn import functional as F

from catalog import DATA


DURATIONS = (1, 10, 30)
CLIP_COUNTS = {1: 12, 10: 12, 30: 8}
WEIGHT_BYTES = {
    "xxs": 109200100,
    "xs": 193258436,
    "small": 415615468,
    "medium": 611094332,
    "large": 1360323428,
}
MIB = 1024**2


def load_inputs():
    """Take equal-length, fixed excerpts from indexed SFX and music samples."""
    chosen = {}
    rng = random.Random(2026)
    with sqlite3.connect((DATA / "catalog.db").as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            """SELECT id, path, kind, seconds FROM files
               WHERE missing=0 AND state=1 AND seconds>=1.2 AND seconds<100
               ORDER BY id"""
        ).fetchall()
    for duration in DURATIONS:
        chosen[duration] = []
        for kind in ("游戏音效", "音乐采样"):
            pool = [row for row in rows if row[2] == kind and row[3] >= duration + 0.15]
            rng.shuffle(pool)
            for fid, path, _, _ in pool:
                if len(chosen[duration]) >= (3 if kind == "游戏音效" else 6):
                    break
                try:
                    with sf.SoundFile(path) as source:
                        rate = source.samplerate
                        waveform = source.read(duration * rate, dtype="float32", always_2d=True)
                except (OSError, RuntimeError):
                    continue
                if len(waveform) == duration * rate:
                    chosen[duration].append((fid, torch.from_numpy(waveform.T.copy()), rate))
        if not chosen[duration]:
            raise RuntimeError(f"No local source files yielded {duration}s clips")
    return chosen


def prepare_and_encode(model, prep, sample, device, mixed, prep_times=None):
    _, waveform, sample_rate = sample
    start = time.perf_counter()
    features = prep((waveform, sample_rate))
    if prep_times is not None:
        prep_times.append((time.perf_counter() - start) * 1000)
    features = {name: value[None].to(device) for name, value in features.items()}
    with torch.autocast("cuda", dtype=torch.bfloat16, enabled=mixed):
        vector = model.encode_audio(features, normalize=True)
    return F.normalize(vector.to(device="cpu", dtype=torch.float32), dim=-1)


def benchmark(model, prep, samples, device, mixed=False):
    cuda = device == "cuda"
    rows, embeddings = {}, {}
    for duration, group in samples.items():
        if cuda:
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
        warm = group[:3]
        first_start = time.perf_counter()
        prepare_and_encode(model, prep, warm[0], device, mixed)
        if cuda:
            torch.cuda.synchronize()
        first_ms = (time.perf_counter() - first_start) * 1000
        for sample in warm[1:]:
            prepare_and_encode(model, prep, sample, device, mixed)
        times, prep_times, checked = [], [], []
        for i in range(CLIP_COUNTS[duration]):
            sample = group[i % len(group)]
            start = time.perf_counter()
            vector = prepare_and_encode(model, prep, sample, device, mixed, prep_times)
            if cuda:
                torch.cuda.synchronize()
            times.append((time.perf_counter() - start) * 1000)
            checked.append(vector)
        rows[duration] = {
            "median_ms": round(statistics.median(times), 2),
            "prep_median_ms": round(statistics.median(prep_times), 2),
            "first_ms": round(first_ms, 2),
            "max_ms": round(max(times), 2),
            "measurements": len(times),
            "input_count": len(group),
        }
        if cuda:
            rows[duration]["peak_allocated_MiB"] = round(torch.cuda.max_memory_allocated() / MIB, 1)
            rows[duration]["peak_reserved_MiB"] = round(torch.cuda.max_memory_reserved() / MIB, 1)
        embeddings[duration] = torch.cat(checked)
    return rows, embeddings


def run_tier(tier, samples):
    folder = Path("models/clap2L") if tier == "large" else Path("models/clap2-benchmark") / tier
    weights = folder / "open_clip_model.safetensors"
    if weights.stat().st_size != WEIGHT_BYTES[tier]:
        raise RuntimeError(f"Incomplete checkpoint for {tier}")
    load_start = time.perf_counter()
    model, _, prep_factory = open_clip.create_model_and_transforms(
        "local-dir:" + folder.resolve().as_posix(), device="cpu", precision="fp32"
    )
    model.eval()
    prep = prep_factory(max_seq_len=1504)
    load_seconds = time.perf_counter() - load_start
    cpu, reference = benchmark(model, prep, samples, "cpu")
    print(tier, "CPU finished", flush=True)

    # Runtime labels can be encoded once on CPU. GPU memory is for the audio encoder.
    transfer_start = time.perf_counter()
    model.audio.to("cuda")
    torch.cuda.synchronize()
    transfer_seconds = time.perf_counter() - transfer_start
    fp32, fp32_embeddings = benchmark(model, prep, samples, "cuda")
    bf16, bf16_embeddings = benchmark(model, prep, samples, "cuda", mixed=True)
    for results, vectors in ((fp32, fp32_embeddings), (bf16, bf16_embeddings)):
        for duration in DURATIONS:
            results[duration]["min_cosine_vs_cpu"] = float(
                F.cosine_similarity(vectors[duration], reference[duration]).min()
            )
    model.audio.cpu()
    del model
    gc.collect()
    torch.cuda.empty_cache()
    return {
        "tier": tier, "weights_bytes": weights.stat().st_size,
        "cpu_load_s": round(load_seconds, 3), "cuda_transfer_s": round(transfer_seconds, 3),
        "cpu_fp32": cpu, "cuda_fp32": fp32, "cuda_bf16_mixed": bf16,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tiers", nargs="+", choices=tuple(WEIGHT_BYTES), default=list(WEIGHT_BYTES))
    parser.add_argument("--output", type=Path, default=Path(".gpu-bench/results.json"))
    args = parser.parse_args()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.set_float32_matmul_precision("highest")
    torch.backends.cudnn.allow_tf32 = False
    if not torch.cuda.is_available():
        raise RuntimeError("Expected a CUDA-enabled PyTorch build and visible NVIDIA GPU")
    init_start = time.perf_counter()
    torch.cuda.init()
    torch.zeros(1, device="cuda").add_(1)
    torch.cuda.synchronize()
    info = torch.cuda.get_device_properties(0)
    result = {
        "torch": torch.__version__, "open_clip": open_clip.__version__, "cuda": torch.version.cuda,
        "gpu": info.name, "vram_MiB": round(info.total_memory / MIB),
        "cuda_context_init_s": round(time.perf_counter() - init_start, 3), "cpu_threads": 4,
        "tiers": [],
    }
    samples = load_inputs()
    result["source_ids"] = {k: [clip[0] for clip in v] for k, v in samples.items()}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    with torch.inference_mode():
        for tier in args.tiers:
            stats = run_tier(tier, samples)
            result["tiers"].append(stats)
            args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(json.dumps(stats, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
