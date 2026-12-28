"""Read-only signal checks. Ratings, genre, embeddings and taste are never inputs."""
import math

import numpy as np
import soundfile as sf


def _db(value):
    return f"{20 * math.log10(value):.1f}" if value > 0 else "−∞"


def _issue(code, title, detail, penalty=0, *, risk=False):
    severity = "risk" if risk else "warn" if penalty else "info"
    return dict(code=code, title=title, detail=detail, severity=severity, penalty=penalty)


def _result(full, seconds, metrics, issues, known=True):
    score = max(0, 100 - sum(i["penalty"] for i in issues)) if known else None
    risks = {i["severity"] for i in issues}
    grade = ("unknown" if not known else "risk" if "risk" in risks
             else "review" if "warn" in risks else "clean")
    issues.sort(key=lambda i: -i["penalty"])
    return dict(full=full, score=score, grade=grade, issues=issues, seconds=seconds,
                metrics=[dict(label=key, value=text) for key, text in metrics if text])


def _format(rate, channels, encoding):
    values = []
    if rate:
        values.append(f"{rate / 1000:g} kHz")
    if channels:
        values.append(f"{channels} 声道")
    if encoding:
        values.append(str(encoding).replace("PCM_", "PCM "))
    return " · ".join(values)


_NOTES = {
    "电平低": ("quiet", "可按工程需要调节增益，保留安静的环境声和尾音。"),
    "静音段长": ("padding", "检查素材首尾和间隔。循环、节奏留白和混响尾音可能是有意保留的。"),
    "低采样率": ("rate", "原始带宽有限。复古采样或通讯效果可能需要这种音色。"),
}


def summary(row):
    """Interpret only the measurements saved by analyze.read_audio."""
    row = dict(row or {})
    seconds = row.get("seconds")
    issues, metrics = [], []
    if row.get("state") != 1:
        if row.get("state") == -1:
            issues.append(_issue("unavailable", "上次分析未完成", "检查文件和磁盘连接后可重新检测。"))
        return _result(False, seconds, metrics, issues, known=False)
    peak = row.get("peak")
    if peak is not None and math.isfinite(peak):
        metrics.append(("采样峰值", f"{peak:.1f} dBFS"))
    metrics.append(("格式", _format(row.get("rate"), row.get("channels"), row.get("encoding"))))
    warning = row.get("warning")
    for flag in dict.fromkeys(x.strip() for x in (warning or "").split("·")):
        if flag == "疑似削波":
            issues.append(_issue("clipping", flag, "原分析检测到满幅或超幅。可进一步检查平顶和浮点余量。", 25))
        elif flag == "接近静音":
            issues.append(_issue("near_silent", flag, "原分析峰值低于 −75 dBFS，建议确认是否有有效信号。", 15))
        elif flag in _NOTES:
            code, note = _NOTES[flag]
            issues.append(_issue(code, flag, note))
        elif flag:
            issues.append(_issue("notice", flag, "来自已有分析，建议进一步检查。"))
    return _result(False, seconds, metrics, issues, known=bool(issues or warning == "" and peak is not None))


class _Stats:
    """Constant-size accumulators plus a two-frame overlap for clipped runs."""
    def __init__(self, rate, channels, encoding):
        self.rate, self.channels, self.encoding = rate, channels, encoding
        self.frames = self.clipped = 0
        self.peak = self.cross = self.edge = 0.
        self.first = self.last = self.first_clip = None
        self.sums = np.zeros(channels, np.float64)
        self.square = np.zeros(channels, np.float64)
        self.tail = np.zeros((2, channels), np.int8)
        # Positive integer PCM ends one quantization step below 1.0.
        depth = {"PCM_U8": 8, "PCM_S8": 8, "PCM_16": 16, "PCM_24": 24, "PCM_32": 32}
        self.high = 1 - 2 ** (1 - depth[encoding]) if encoding in depth else 1.

    def add(self, x):
        if not np.isfinite(x).all():
            raise ValueError("音频含无效采样值，请检查源文件")
        n = len(x)
        env = np.max(np.abs(x), axis=1)
        peak = float(env.max())
        self.peak = max(self.peak, peak)
        self.sums += x.sum(axis=0, dtype=np.float64)
        self.square += np.einsum("ij,ij->j", x, x, dtype=np.float64)
        if self.channels == 2:
            self.cross += float(np.einsum("i,i->", x[:, 0], x[:, 1], dtype=np.float64))
        if not self.frames:
            self.edge = float(env[0])
        self.end = float(env[-1])
        if peak > .0001:
            mask = env > .0001
            if self.first is None:
                self.first = self.frames + int(mask.argmax())
            self.last = self.frames + n - int(mask[::-1].argmax())
        # Count frames at which the same channel has touched the same rail
        # for at least three samples. Float overs are handled independently.
        if peak >= self.high or self.tail.any():
            rail = np.where((x >= self.high) & (x <= 1.), 1, np.where(x == -1., -1, 0)).astype(np.int8)
            block = np.concatenate((self.tail, rail))
            triples = np.any(np.abs(block[:-2] + block[1:-1] + block[2:]) == 3, axis=1)
            if triples.any():
                if self.first_clip is None:
                    self.first_clip = self.frames + int(triples.argmax()) - 2
                self.clipped += int(triples.sum())
            self.tail = block[-2:].copy()
        self.frames += n

    def report(self):
        n, ch, rate = self.frames, self.channels, self.rate
        seconds = n / rate
        rms = math.sqrt(float(self.square.sum()) / n / ch)
        dc = float(np.max(np.abs(self.sums))) / n
        issues = []
        metrics = [
            ("采样峰值", f"{_db(self.peak)} dBFS"), ("整体 RMS", f"{_db(rms)} dBFS"),
            ("峰均比", f"{_db(self.peak/rms)} dB" if rms else "无信号"),
            ("最大直流偏移", f"{dc*100:.3f}% FS"),
            ("格式", _format(rate, ch, self.encoding)), ("时长", f"{seconds:.3f} s"),
        ]
        if not self.peak:
            issues.append(_issue("silent", "全段静音", "全部声道的采样值均为零，请核对导出版本。", 100, risk=True))
            return _result(True, seconds, metrics, issues)
        if self.peak < 10 ** (-75/20):
            issues.append(_issue("near_silent", "接近静音", "峰值低于 −75 dBFS，建议确认是否有有效信号。", 15))
        elif self.peak < .01:
            issues.append(_issue("quiet", "电平低", _NOTES["电平低"][1]))
        if self.first is not None:
            head, tail = self.first/rate, (n-self.last)/rate
            metrics.append(("首尾静音", f"{head:.3f} / {tail:.3f} s"))
            if max(head, tail) >= .5 and (head+tail)/seconds > .3:
                issues.append(_issue("padding", "较长的首尾留白", _NOTES["静音段长"][1]))
        else:
            metrics.append(("首尾静音", "全段低于检测门限"))
        if self.clipped:
            detail = f"同一声道连续至少 3 个采样点贴近同侧满幅，首次出现在 {self.first_clip/rate:.4f} s。请核对是否有意限幅。"
            issues.append(_issue("clipping", "疑似平顶削波", detail, 30, risk=True))
        if self.peak > 1:
            issues.append(_issue("over", "采样峰值超过 0 dBFS", "浮点超幅仍可能恢复。转为整数格式前请降低增益。", 12))
        if dc > .01 and seconds >= .25:
            issues.append(_issue("dc", "直流偏移偏大", "声道均值超过满幅的 1%。建议核对低频内容和可用余量。", 10))
        if ch == 2:
            self._stereo(metrics, issues)
        if max(self.edge, self.end) > .1:
            issues.append(_issue("boundary", "边界电平较高", "检查剪辑首尾是否有爆音。循环素材请结合接缝试听。"))
        if rate < 32000:
            issues.append(_issue("rate", "低采样率", _NOTES["低采样率"][1]))
        return _result(True, seconds, metrics, issues)

    def _stereo(self, metrics, issues):
        left, right = (math.sqrt(float(p)/self.frames) for p in self.square)
        metrics.append(("左右 RMS", f"{_db(left)} / {_db(right)} dBFS"))
        side = "左" if left < right else "右"
        if min(left, right) == 0:
            issues.append(_issue("empty_channel", f"{side}声道静音", "确认是否刻意单侧声像，或需要拆成单声道。", 12))
            return
        imbalance = 20 * abs(math.log10(left/right))
        if imbalance > 12:
            issues.append(_issue("balance", "两侧电平差较大", f"左右 RMS 相差 {imbalance:.1f} dB。请结合空间定位意图试听。"))
        # Pearson correlation after DC removal. Do not normalize near-constant channels.
        energy = self.square - self.sums**2 / self.frames
        if float(energy.min()) <= 1e-14*self.frames:
            return
        cross = self.cross - float(self.sums[0]*self.sums[1])/self.frames
        corr = max(-1., min(1., cross / math.sqrt(float(energy[0]*energy[1]))))
        metrics.append(("左右相关度", f"{corr:+.3f}"))
        if corr < -.5 and imbalance < 12:
            strong = corr < -.95 and imbalance < 3
            issues.append(_issue("phase", "单声道抵消风险", "两侧波形多呈反向。建议合并为单声道试听，核对声道极性。",
                                 30 if strong else 12, risk=strong))


def inspect(path, cancelled=lambda: False, progress=lambda done, total: None):
    """Decode all frames in bounded blocks. Progress is in original sample frames."""
    if cancelled():
        raise InterruptedError
    try:
        with sf.SoundFile(path, mode="r") as source:
            total = len(source)
            if total <= 0:
                raise ValueError("文件没有音频帧")
            if not 1000 <= source.samplerate <= 768000 or not 1 <= source.channels <= 128:
                raise ValueError("不支持的采样率或声道数")
            stats = _Stats(source.samplerate, source.channels, source.subtype)
            block = min(65536, 262144 // source.channels)
            progress(0, total)
            last = 0
            while stats.frames < total:
                if cancelled():
                    raise InterruptedError
                x = source.read(min(block, total - stats.frames), dtype="float32", always_2d=True)
                if not len(x):
                    raise ValueError("音频不完整，已停止技术检查")
                stats.add(x)
                if stats.frames == total or (stats.frames-last)*100 >= total:
                    last = stats.frames
                    progress(last, total)
            if cancelled():
                raise InterruptedError
            return stats.report()
    except InterruptedError:
        raise
    except (OSError, sf.SoundFileError) as exc:
        raise ValueError("无法读取音频，请检查文件、格式和磁盘连接") from exc
