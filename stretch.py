"""Streaming edits for preview only. Stereo input stays linked through the transform."""
from ctypes import CDLL, POINTER, byref, c_double, c_int, c_void_p
from functools import lru_cache
from pathlib import Path

import numpy as np
import soxr


@lru_cache(maxsize=1)
def _native():
    # PyInstaller sets __file__ relative to the application's runtime root.
    try:
        lib = CDLL(str(Path(__file__).resolve().with_name("native_stretch") / "preview.dll"))
    except OSError as exc:
        raise RuntimeError("变速移调组件不可用，请恢复原速原调或重新安装客户端") from exc
    floats = np.ctypeslib.ndpointer(dtype=np.float32, ndim=2, flags="C_CONTIGUOUS")
    lib.preview_create.argtypes = [c_int, c_int, c_int, c_double, c_double, POINTER(c_int)]
    lib.preview_create.restype = c_void_p
    lib.preview_prime.argtypes = [c_void_p, floats, c_int]
    lib.preview_prime.restype = c_int
    lib.preview_process.argtypes = [c_void_p, floats, c_int, floats, c_int]
    lib.preview_process.restype = c_int
    lib.preview_free.argtypes = [c_void_p]
    lib.preview_free.restype = None
    return lib


def _resampled(source, start, end, rate, channels, cancelled):
    """Decode a bounded range without borrowing material outside the selection."""
    source.seek(start)
    converter = soxr.ResampleStream(source.samplerate, rate, channels, dtype="float32")
    remaining = end-start
    chunk = min(16384,max(128,source.samplerate//40))
    while remaining > 0 and not cancelled():
        block = source.read(min(remaining,chunk),dtype="float32",always_2d=True)
        if not len(block):
            raise ValueError("素材读取中断，请检查文件和硬盘连接")
        remaining -= len(block)
        if channels == 1:
            block = block.mean(axis=1,keepdims=True)
        elif source.channels == 1:
            block = np.repeat(block,2,axis=1)
        else:
            block = np.ascontiguousarray(block[:,:2])
        data = converter.resample_chunk(block,last=remaining==0)
        if len(data):
            yield data


def _reader(blocks, channels):
    """Return planar input with an all-zero extension for DSP lookahead."""
    pending = np.empty((0,channels),'f')
    def take(frames):
        nonlocal pending
        result = np.zeros((channels,frames),'f')
        offset = 0
        while offset < frames:
            if not len(pending):
                pending = next(blocks,pending)
                if not len(pending):
                    break
            n = min(frames-offset,len(pending))
            result[:,offset:offset+n] = pending[:n].T
            pending = pending[n:]
            offset += n
        return result
    return take


def preview_blocks(source,start,end,rate,channels,speed,pitch,cancelled):
    """Yield short interleaved blocks, with no file writes or whole-file buffers."""
    if end <= start or cancelled():
        return
    # When pitch and speed describe the same tape-rate change, sample-rate
    # conversion alone is exact. This also keeps 1x/0st on the original path.
    if abs(speed - 2**(pitch / 12)) < 1e-9:
        yield from _resampled(source,start,end,rate/speed,channels,cancelled)
        return
    frames = (end-start)*rate/source.samplerate
    total = max(1, round(frames/speed))
    lib = _native()
    lead = c_int()
    handle = lib.preview_create(channels,rate,max(1,min(round(frames),rate)),speed,pitch,byref(lead))
    if not handle:
        raise ValueError("无法初始化变速试听，请检查设备采样率和变速参数")
    try:
        take = _reader(_resampled(source,start,end,rate,channels,cancelled),channels)
        initial = take(lead.value)
        if cancelled():
            return
        if not lib.preview_prime(handle,initial,lead.value):
            raise RuntimeError("变速试听预处理失败")
        # Cumulative rounding prevents speed drift for fractional settings.
        produced = consumed = 0
        while produced < total and not cancelled():
            n = min(max(128,rate//50),total-produced)
            target = max(consumed+1,round((produced+n)*speed))
            count = target-consumed
            block = take(count)
            if cancelled():
                return
            output = np.empty((channels,n),'f')
            if not lib.preview_process(handle,block,count,output,n):
                raise RuntimeError("变速试听处理失败")
            yield np.ascontiguousarray(output.T)
            produced += n
            consumed = target
    finally:
        lib.preview_free(handle)
