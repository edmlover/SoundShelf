"""Render aligned previews and optional DAW stems. Original sources are read-only."""
import math
from pathlib import Path
import tempfile
import uuid

import numpy as np
import soundfile as sf
from catalog import DATA, FORMATS
from stretch import preview_blocks

RATE = 48000
SECONDS = 60
MAX_LAYERS = 8


def value(layer, key, default, low, high):
    number = float(layer.get(key, default))
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError("参数越界 " + key)
    return number


def render(layers, mode, cancelled=lambda: False):
    if not 1 <= len(layers) <= MAX_LAYERS or mode not in ("preview","mix","stems"):
        raise ValueError("请选择 1–8 条有效音频")
    limit = RATE * SECONDS
    total = 0
    settings = []
    for layer in layers:
        if layer.get("mute"):continue
        path = Path(layer["path"])
        if path.suffix.lower() not in FORMATS:
            raise ValueError("不支持该音频格式")
        speed = value(layer,"speed",1,.5,2)
        pitch = value(layer,"pitch",0,-12,12)
        gain = 10 ** (value(layer,"db",0,-60,12)/20)
        pan = value(layer,"pan",0,-100,100)/100
        offset = round(value(layer,"ms",0,0,5000)*RATE/1000)
        # Stereo balance: centre leaves both channels untouched.
        gains = np.array([min(1,1-pan), min(1,1+pan)],"f")*gain
        with sf.SoundFile(path) as src:
            if not len(src):raise ValueError("音频为空")
            if src.channels>2:raise ValueError("分层支持单声道或立体声，请先转换多声道素材")
            frames = max(1,round(len(src)*RATE/src.samplerate/speed))
        total = max(total,offset+frames)
        settings.append((path,speed,pitch,offset,gains))
    if not settings:raise ValueError("请至少开启一层")
    if total>limit and mode!="preview":raise ValueError("导出限 60 秒内，请先选择较短素材")
    frames=min(total,limit)
    mix=np.zeros((frames,2),"f")
    root=DATA/("LayerPreview" if mode=="preview" else "Clips")
    root.mkdir(parents=True, exist_ok=True)
    outputs=[]
    # Keep the preview cache separate from files which may be referenced in DAWs.
    if mode=="preview":
        for old in root.glob("Preview-*.wav"):
            try:old.unlink()
            except OSError:pass
    with tempfile.TemporaryDirectory(dir=root) as folder:
        folder=Path(folder)
        token=uuid.uuid4().hex[:12]
        for index,(path,speed,pitch,offset,gains) in enumerate(settings,1):
            if cancelled():raise InterruptedError
            part=np.zeros_like(mix) if mode=="stems" else mix
            with sf.SoundFile(path) as src:
                end=min(len(src),math.ceil((frames-offset)*src.samplerate*speed/RATE))
                for block in preview_blocks(src,0,end,RATE,2,speed,pitch,cancelled):
                    n=min(len(block),frames-offset)
                    if n<=0:break
                    part[offset:offset+n]+=block[:n]*gains
                    offset+=n
            if not np.isfinite(part).all():raise ValueError("素材含无效采样值")
            if mode=="stems":
                mix+=part
                tmp=folder/f"Layer-{token}-{index:02d}.wav"
                sf.write(tmp,part,RATE,subtype="FLOAT")
                outputs.append(tmp)
        # One shared attenuation keeps summed stems identical to the stereo mix.
        peak=float(np.max(np.abs(mix)))
        scalar=min(1.,.95/max(peak,1e-12))
        if mode!="stems":
            tmp=folder/(("Preview-" if mode=="preview" else "Mix-")+token+".wav")
            sf.write(tmp,mix*scalar,RATE,subtype="FLOAT")
            outputs.append(tmp)
        elif scalar<1:
            for tmp in outputs:
                samples,_=sf.read(tmp,dtype="float32",always_2d=True)
                sf.write(tmp,samples*scalar,RATE,subtype="FLOAT")
        if cancelled():raise InterruptedError
        for tmp in outputs:
            tmp.rename(root/tmp.name)
    return dict(paths=[str(root/t.name) for t in outputs],seconds=frames/RATE,
                truncated=total>limit,reduction=round(-20*math.log10(scalar),1))
