"""Encode a local search reference without adding it to the library."""

from pathlib import Path

import numpy as np
import soundfile as sf

from analyze import read_audio
from analysis_eta import PROFILES
from catalog import FORMATS
from model_backend import TIERS
from tasks import vectors


def encode(path, model, models, params, cancelled=lambda: False):
    """Use the same windows, channel mix and model as an analysis task.

    The caller owns the Models instance and serializes its use with analysis.
    Parameters that identify a Python runtime or weights come from the host.
    """
    if cancelled():
        raise InterruptedError
    if model not in ("clap", *TIERS) or params.get("model", model) != model:
        raise ValueError("参考声音与检索模型不一致，请重新选择模型")
    native = model != "clap"
    if native and not (params.get("python") and params.get("modelPath")):
        raise ValueError("请先在模型管理中连接所选 CLAP2 模型和运行环境")
    profile = params.get("profile", "first")
    if profile not in PROFILES or (not native and profile == "continuous"):
        profile = "first"
    settings = dict(params, model=model, device=params.get("device", "cpu") if native else "cpu",
                    threads=max(1, min(12, int(params.get("threads", 4)))), profile=profile)
    source = Path(path)
    if source.suffix.lower() not in FORMATS:
        raise ValueError("请选择支持的音频文件作为参考")
    if not source.is_file():
        raise ValueError("参考文件不存在或所在硬盘已离线")
    try:
        meta, audio = read_audio(source, cancelled, window=30 if profile == "continuous" else 10,
                                 native=native, reference=True)
    except InterruptedError:
        raise
    except (OSError, sf.SoundFileError) as exc:
        raise ValueError("无法读取参考声音，请检查文件格式、内容和访问权限") from exc
    if audio is None:
        raise ValueError("参考声音开头 30 秒内未找到可用信号，请检查音量或裁掉静音")
    if cancelled():
        raise InterruptedError
    encoder, _ = models.open(settings)
    if cancelled():
        raise InterruptedError
    vector, _ = vectors(source, audio, meta[0], encoder, profile, native, cancelled)
    if cancelled():
        raise InterruptedError
    vector = np.asarray(vector, dtype=np.float32)
    if vector.shape != (encoder.bank.shape[-1],):
        raise ValueError("参考声音向量与模型不匹配，请在模型管理中检查所选模型")
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm < 1e-7:
        raise ValueError("无法提取有效的参考声音特征，请换一条声音")
    return vector / norm
