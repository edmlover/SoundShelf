"""Build the fixed label bank once. Only the audio encoder is needed at runtime."""
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import ByteLevelBPETokenizer

base = Path(__file__).resolve().parent / "models"
materials = {
    "木头": ["a wooden object hitting a wooden surface", "knocking on wood", "wooden planks cracking and splintering", "creaking wooden boards"],
    "玻璃": ["glass breaking and shattering", "glass bottles clinking together", "tapping on a glass window", "shards of glass falling"],
    "石头": ["rocks hitting each other", "heavy stones falling on concrete", "stone scraping against stone", "loose rocks and gravel crunching"],
    "金属": ["a metallic clang", "metal hitting metal", "scraping a metal surface", "metal chains rattling"],
    "塑料": ["plastic objects hitting each other", "a plastic container rattling", "plastic crumpling"],
    "陶瓷": ["a ceramic plate breaking", "porcelain cups clinking"],
    "布料": ["fabric rustling", "clothes moving"],
    "纸张": ["paper crumpling", "tearing a sheet of paper"],
}
effects = {
    "撞击": ["a hard impact", "a heavy object hitting the ground", "a short punch or thud"],
    "破碎": ["objects breaking apart", "a crash and debris falling"],
    "摩擦": ["scraping and rubbing", "a long creaking sound"],
    "脚步": ["footsteps walking", "a person running"],
    "门窗": ["a door opening and closing", "a door slamming shut"],
    "机械": ["a mechanical device operating", "gears and machinery clicking"],
    "交通": ["a vehicle driving past", "car engine revving"],
    "武器": ["a gun firing", "swords fighting", "gunshots"],
    "爆炸": ["an explosion", "a loud blast followed by a rumble"],
    "呼啸": ["a fast swoosh", "a whoosh transition sound effect"],
    "魔法": ["a magical spell sound effect", "sparkling fairy dust"],
    "科幻": ["a sci fi laser sound effect", "a futuristic spaceship"],
    "界面": ["a digital beep", "a short interface notification sound"],
    "水流": ["water splashing", "flowing water", "water dripping"],
    "火焰": ["a fire crackling", "flames roaring"],
    "风雨": ["wind blowing", "rain and thunder"],
    "环境": ["outdoor ambience", "indoor room tone", "city crowd ambience"],
    "动物": ["animals making noises", "birds chirping", "a dog barking"],
    "人声": ["a person talking", "a human voice shouting", "a person breathing"],
    "音乐": ["music playing", "a musical instrument"],
}
music = {
    "底鼓": ["an electronic kick drum", "a deep bass drum beat"],
    "军鼓": ["a snare drum hit", "snare drums"],
    "踩镲": ["a closed hi hat", "an open hi hat"],
    "镲片": ["a crash cymbal", "a ride cymbal"],
    "拍手": ["hand claps", "a clap sample"],
    "打击乐": ["percussion instruments", "a tom drum"],
    "鼓组": ["a rhythmic drum loop", "a drum kit playing a beat"],
    "贝斯": ["a deep electronic bass", "bass guitar"],
    "吉他": ["a guitar playing", "a guitar chord"],
    "键盘": ["piano notes", "electric piano"],
    "弦乐": ["orchestral strings", "a violin playing"],
    "管乐": ["a trumpet playing", "a flute playing"],
    "合成器": ["a synthesizer melody", "a synth lead"],
    "铺底": ["a sustained ambient synth pad", "a musical drone"],
    "人声": ["a person singing", "a vocal sample"],
    "特效": ["a rising electronic sound effect", "a musical transition effect"],
}
if __name__ == "__main__":
    tok = ByteLevelBPETokenizer(str(base/"clap_vocab.json"), str(base/"clap_merges.txt"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    session = ort.InferenceSession(str(base/"clap_text.onnx"), opts, providers=["CPUExecutionProvider"])
    labels = {}
    for family, bank in enumerate([materials, effects, music]):
        for title, texts in bank.items():
            vectors = []
            for desc in texts:
                ids = np.array([[0, *tok.encode("the sound of " + desc).ids, 2]], np.int64)
                vectors.append(session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0][0])
            v = np.mean(vectors, axis=0)
            labels[str(family)+title] = v / np.linalg.norm(v)
    np.savez(base / "labels.npz", **labels)
    print(len(labels), "labels")
