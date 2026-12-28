"""Build extra query prototypes, offline. Use .venv for clap, .gpu-bench for clap2."""
import os
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent / "models"
OUTPUT = ROOT / "discovery"
# Ordered aliases. Compound phrases take priority over a constituent.
PROMPTS = """
玻璃破碎|玻璃碎裂|玻璃打碎|打碎玻璃|碎玻璃|玻璃炸裂|玻璃破裂|玻璃碎|玻璃砸碎|玻璃爆裂|玻璃杯破碎|砸碎玻璃=glass smashing into many small shards
玻璃轻碰|轻碰玻璃|玻璃碰撞|碰杯|玻璃杯碰撞|玻璃杯轻碰|玻璃叮当=two drinking glasses clinking together gently
敲玻璃|敲击玻璃|敲打玻璃|玻璃敲击=tapping on a glass window
玻璃渣|玻璃碎片=small glass shards falling onto a hard floor
木门吱呀|木头吱呀|木板吱呀|木头嘎吱|木板嘎吱=old wooden floorboards creaking
木头断裂|木头开裂|木板断裂|木头碎裂|木板碎裂|树枝折断|木头折断|断木=wood snapping and splintering
木头敲击|敲木头|敲木板|敲击木头|敲击木板|木板敲击|木头撞击|木质敲击|木块碰撞=knocking on a solid piece of wood
木门=wooden door closing
木地板脚步|木板上走路|木质脚步|木板脚步=footsteps on a wooden floor
石头碰撞|石头撞击|石块碰撞|石头敲击=two heavy rocks hitting each other
落石|山崩|石块掉落|岩石坠落=large rocks falling and crashing to the ground
碎石脚步|砂砾脚步|踩碎石|踩在碎石|砂石脚步|石子路=footsteps crunching on gravel
石头摩擦|石块摩擦|石头刮擦=a stone dragging on concrete
金属摩擦|刮金属|金属刮擦|金属刮蹭=harsh grating metal scraping
金属撞击|金属敲击|敲击金属|金属碰撞|铁器碰撞=a sharp resonant metallic clang
铁链|锁链|链条=metal chains rattling
硬币=small coins jingling and dropping
开门=opening a door
摔门|关门|砰地关上|门砰=a door slamming shut
敲门=someone knocking on the door
解锁|上锁|门锁|钥匙=key turning and clicking in a lock
脚步声跑|奔跑|跑步=fast running footsteps
高跟鞋=high heeled shoes walking
草地脚步|踩草|草丛脚步=footsteps walking on grass
雪地脚步|踩雪=footsteps crunching through snow
水滴|滴水=single drops of water dripping
水花|溅水|入水|泼水=water splashing
海浪|海边=ocean waves crashing on the beach
河流|小溪|溪流=stream of water flowing over rocks
水下|水底=muffled underwater bubbling
雷声|打雷|雷鸣=loud thunder rumbling
暴雨|大雨=heavy rain pouring down
小雨|细雨|雨滴=light rain falling softly
风声|刮风|狂风|大风=strong wind howling
篝火|柴火|燃烧=campfire crackling
鸟叫|鸟鸣=birds chirping
狗叫|犬吠=dog barking
猫叫|喵喵=cat meowing
虫鸣|蟋蟀=crickets chirping at night
怪兽|怪物|野兽|咆哮=a large beast growling and roaring
人群|嘈杂人声=crowd of people talking
呼吸|喘气=human breathing heavily
尖叫|惨叫=a person screaming
耳语|低语|悄悄话=a quiet whisper
笑声|大笑=people laughing
街道|街景|城市环境=busy city street ambience with passing traffic
汽车引擎|发动机|引擎声=car engine revving
刹车|轮胎摩擦=car tires screeching
直升机=helicopter rotor blades
飞机飞过|飞机掠过=jet airplane flying overhead
齿轮|发条=mechanical gears whirring and clicking
枪声|开枪|枪响|枪击=a single gunshot
连射|机关枪|机枪=automatic gunfire
换弹|上膛=gun being reloaded
刀剑|剑击|剑碰撞=swords clashing
拔剑|出鞘|拔刀=metal sword being unsheathed
挥剑|挥刀=a sword swishing through the air
拳击|拳头|肉搏|打脸=heavy punches landing on a body
激光|镭射=a futuristic laser gun firing
法术|施法|魔法释放=a fantasy magical spell shimmering
按钮|按键|点击|鼠标=short button click
提示音|通知音|确认音=a short electronic notification chime
低频冲击|低频撞击|低沉撞击|低频重击|低沉的撞击=deep cinematic bass impact
闷响|闷击|闷的撞击=a dull muffled thud
碎裂|碎掉|破裂=an object cracking and breaking into pieces
嘎吱|吱呀|吱嘎=long creaking and squeaking
沙沙|窸窣=soft rustling sound
撕纸|撕裂纸=paper tearing
清脆|叮当|叮咚=bright crisp ringing sound
厚重|低沉|低频|沉重=deep low pitched booming sound
尖锐|刺耳|高频=high pitched piercing sound
混响|回响|长尾=long reverberating echo
干脆|短促|短音=short sharp percussive sound
钢琴=piano notes
小提琴=violin playing
大提琴=cello playing
电吉他=distorted electric guitar
木吉他|原声吉他=acoustic guitar strumming
开镲|开放踩镲=open hi hat
闭镲|闭合踩镲=closed hi hat
鼓循环|鼓组循环|鼓点循环=looping drum beat
反向|倒放=reversed sound effect
上升音|上升特效|上升过渡=electronic rising transition effect
低音下坠|低频下坠=descending bass drop
"""

def save(model, vectors):
    vectors = np.asarray(vectors, dtype=np.float32)
    assert np.isfinite(vectors).all() and len(vectors) == len(aliases)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    OUTPUT.mkdir(exist_ok=True)
    np.savez(OUTPUT / (model + '.npz'), aliases=aliases, vectors=vectors)
    print(model, vectors.shape, flush=True)

if __name__ == "__main__":
    aliases, phrases = zip(*(line.split('=') for line in PROMPTS.strip().splitlines()))
    phrases = ['the sound of ' + x for x in phrases]
    if sys.argv[1] == "clap":
        import onnxruntime as ort
        from tokenizers import ByteLevelBPETokenizer
        tok = ByteLevelBPETokenizer(str(ROOT/'clap_vocab.json'), str(ROOT/'clap_merges.txt'))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        session = ort.InferenceSession(str(ROOT/'clap_text.onnx'), opts, providers=['CPUExecutionProvider'])
        def encode(text):
            ids = np.array([[0,*tok.encode(text).ids,2]],np.int64)
            return session.run(None,{'input_ids':ids,'attention_mask':np.ones_like(ids)})[0][0]
        save("clap", [encode(text) for text in phrases])
    else:
        os.environ["HF_HUB_OFFLINE"] = "1"
        import json, torch, open_clip
        torch.set_num_threads(3)
        # Each local CLAP2 export uses the same r50k vocabulary and special-token IDs.
        def spec(folder):
            cfg = json.loads((folder/'open_clip_config.json').read_text())['model_cfg']['text_cfg']
            return {k:v for k,v in cfg.items() if k.startswith(('tokenizer','tiktoken')) or k.endswith('_id') or k in ('context_length','vocab_size')}
        shared = ROOT / 'clap2L'
        tok = open_clip.get_tokenizer('local-dir:' + shared.as_posix())
        for key in ('xxs','xs','small','medium','large'):
            base = ROOT/'clap2L' if key == 'large' else ROOT/'clap2-benchmark'/key
            uri = 'local-dir:' + base.as_posix()
            model, _ = open_clip.create_model_from_pretrained(uri)
            assert spec(base) == spec(shared)
            with torch.inference_mode():
                emb = [model.encode_text(tok(phrases[i:i+8]),normalize=True).cpu() for i in range(0,len(phrases),8)]
            save(key, torch.cat(emb).numpy())
            del model
