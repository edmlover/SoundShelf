"""Local bilingual sound queries over the same text anchors as each audio encoder.

The label bank has 44 anchors, not a general text encoder. More specific nouns
can share a parent anchor, but keep their own metadata synonyms. Timbre words
without a fitting anchor only affect metadata, never an unrelated embedding.
"""
from functools import lru_cache
import re
import unicodedata

import numpy as np

from catalog import HOME, MATERIALS, SFX, SAM
from model_backend import TIERS


# The digit is the family used by build_labels.py. Use both voice anchors
# unless the user specifies singing or speech.
_ALIASES = {
    "0木头": "木 木质 木制 木材 木板 木块 木棍 木桩 木箱 原木 树枝 树木 木地板 木头材质 woodplanks",
    "0玻璃": "玻璃瓶 玻璃杯 玻璃窗 玻璃渣 玻璃材质 水晶 crystal glas",
    "0石头": "石 石块 岩石 石材 石板 砖块 砖头 水泥 混凝土 石子 碎石 砂石 砂砾 鹅卵石 石地 石质 落石 山崩",
    "0金属": "金属质感 金属材质 铁 铁质 铁制 铁块 铁片 铁器 铁链 链条 锁链 硬币 铁板 钢铁 钢板 铝合金 铜制 metl chain chains coin coins",
    "0塑料": "塑胶 塑料瓶 塑料袋 塑料材质 树脂",
    "0陶瓷": "瓷器 瓷片 瓷碗 盘子 陶器 瓷砖 瓦片 plate plates",
    "0布料": "织物 布匹 衣物 衣服 衣料 丝绸 织品 衣袖 丝布",
    "0纸张": "纸箱 纸片 撕纸 翻页 报纸 纸板 书页 纸袋 page",
    "1撞击": "撞 撞上 撞到 碰撞 撞击声 敲 敲击 轻敲 敲打 拍打 打击 击打 冲击 锤击 砸 砸中 "
             "砸到 摔 摔下 落地 掉落 掉下 坠落 摔落 掉 碰击 轻碰 碰 捶打 磕碰 对撞 叩击 拳击 拳头 肉搏 打脸 重击 闷击 闷响 impt hitting knocking clang clank",
    "1破碎": "碎 碎裂 碎掉 摔碎 打碎 砸碎 击碎 粉碎 破裂 开裂 断裂 碎片 碎渣 破坏 崩塌 "
             "炸裂 裂开 散落 碎了 崩裂 碎响 破损 折断 断木 粉碎掉 cracks shattered smashing shards brk crsh",
    "1摩擦": "摩擦声 摩擦音 刮擦 划擦 擦过 剐蹭 刮蹭 拖动 拖拽 滑动 吱呀 嘎吱 吱嘎 蹭 刮 挤压 rubbing scratching dragging",
    "1脚步": "脚步声 走路 行走 跑步 奔跑 脚踩 踩踏 踩在 走在 跑在 步伐 落脚 迈步 踩 拟音脚步 高跟鞋 脚印 foot fs heels",
    "1门窗": "门 开门 关门 关上 摔门 房门 拉门 门锁 锁门 上锁 解锁 钥匙 门把手 窗户 窗 开窗 关窗 大门 lock unlock",
    "1机械": "机器 机械感 装置 齿轮 发条 电机 马达 开关 拉杆 卡扣 机甲 mech mach gear switch mechanism",
    "1交通": "车辆 汽车 引擎 发动机 车流 赛车 火车 飞机 卡车 摩托车 驾驶 行驶 train cars motorcycle plane veh",
    "1武器": "枪声 枪击 开枪 射击 子弹 枪械 枪响 刀剑 刀 剑 剑刃 挥剑 兵器 手枪 步枪 上膛 枪战 gunshots weap",
    "1爆炸": "爆破 爆炸声 炸开 爆裂 炸弹 爆燃 爆炸冲击波 轰炸 引爆 爆炸音效 expl bomb boom",
    "1呼啸": "呼啸声 咻 破风 破空 划过 掠过 飞过 飞掠 嗖一声 嗖 甩动 挥动 风切 刷过 swsh woosh swooshes",
    "1魔法": "法术 魔幻 魔力 施法 咒语 技能 巫术 仙术 奇幻 闪耀 闪烁 魔法阵 fantasy enchantment sparkle",
    "1科幻": "激光 镭射 科技感 未来感 未来主义 机器人 飞船 太空 星际 赛博朋克 cyberpunk spaceship lasers",
    "1界面": "按钮 按键 鼠标 提示音 提示 确认 取消 点击 弹窗 通知 菜单 游戏界面 电子音 哔 滴滴 feedback popup buttons",
    "1水流": "水 水声 流水 水滴 滴水 水花 溅水 泼水 液体 水下 水底 水泡 气泡 入水 海浪 河流 小溪 溪流 瀑布 海水 watr drip drips splashing waterfall",
    "1火焰": "火 火焰声 火声 火苗 燃烧 篝火 烈火 柴火 火焰燃烧 着火 大火 火堆 火球 火花 campfire fireplace",
    "1风雨": "暴风雨 雷雨 风暴 雷暴 雷电 狂风暴雨 雷鸣闪电 thunderstorm",
    "1环境": "环境音 环境声 氛围 氛围音 背景声 底噪 房间音 空间感 城市 森林 户外 人群 场景 环境氛围 amb atmos soundscape",
    "1动物": "动物叫声 鸟叫 鸟鸣 鸟儿 狗叫 犬吠 猫叫 虫鸣 昆虫 蟋蟀 狼嚎 野兽 生物 怪物 怪兽 兽吼 咆哮 吼叫 anim creature monster roar",
    "1人声 2人声": "人声 人音 嗓音 人类声音 唱歌 歌声 说话 对话 讲话 语音 旁白 speech talk dialogue whisper",
    "1音乐": "乐曲 配乐 背景音乐 乐器 音乐片段 旋律 music instrument instrumental melody bgm",
    "2底鼓": "大鼓 踢鼓 低音鼓 大鼓鼓点 贝斯鼓 bassdrum",
    "2军鼓": "小鼓 小军鼓 响弦鼓 边击",
    "2踩镲": "踩嚓 踩钹 闭镲 开镲 开放镲 闭合镲 开合镲 开放踩镲 闭合踩镲 哈特",
    "2镲片": "吊镲 叮叮镲 水镲 铜钹 镲 钹",
    "2拍手": "拍手声 击掌 鼓掌 响指 掌声 拍掌 clapping handclap",
    "2打击乐": "打击乐器 通鼓 嗵鼓 手鼓 沙锤 摇铃 铃鼓 康加鼓",
    "2鼓组": "鼓 鼓点 鼓声 架子鼓 节奏 鼓机 鼓花 鼓采样 打鼓 beats drumloops",
    "2贝斯": "贝司 低音贝斯 电贝司 合成贝斯 低音线 bassguitar",
    "2吉他": "电吉他 木吉他 原声吉他 尤克里里 古典吉他 吉它 guitars",
    "2键盘": "钢琴 电钢琴 电钢 风琴 琴键 管风琴 钢琴声 pianos",
    "2弦乐": "弦乐器 提琴 小提琴 大提琴 中提琴 二胡 弦乐组",
    "2管乐": "管乐器 铜管 木管 长笛 笛子 号角 小号 萨克斯 管乐组 saxophone",
    "2合成器": "合成音 电子合成器 合成主音 主音 琶音 拨弦 锯齿波 synthesizer arpeggio",
    "2铺底": "长铺底 氛围铺底 音垫 铺垫 持续音 氛围垫 氛围铺底音",
    "2特效": "过渡 转场 上升 下落 上升音 过渡音效 故障音 risers stinger transitions transition",
}

# Finer distinctions take precedence over the wider families for explicit
# queries, e.g. rain and wind share an anchor but have different file names.
_DETAILS = {
    "1风雨": [
        "雨声 雨 下雨 小雨 大雨 暴雨 细雨 雨滴 雨水 雨点 阵雨 rain rainfall raining drizzle",
        "风声 风 吹风 大风 狂风 微风 阵风 刮风 风吹 wind gust windy breeze",
        "雷声 雷 打雷 雷鸣 闪电 thunder lightning",
    ],
    "1人声": [
        "说话 对话 独白 语音 讲话 旁白 台词 说话声 speech dialogue talking talk narration",
        "呼吸 喘息 喘气 吸气 吐气 呼气 breath breathing inhale exhale",
        "尖叫 喊叫 大喊 呐喊 惨叫 scream screaming shout yelling",
        "笑声 大笑 笑 laugh laughter giggle", "耳语 低语 悄悄话 whisper whispering",
    ],
    "2人声": ["歌声 歌唱 唱歌 演唱 合唱 和声 人声切片 singing choir vox vocalchop"],
    "1动物": ["鸟鸣 鸟叫 鸟儿 鸟叫声 鸟 bird birds chirp chirping birdsong",
              "犬吠 狗叫 狗叫声 狗 dog bark barking", "猫叫 猫叫声 喵喵 猫 cat meow"],
    "1武器": ["枪声 枪响 枪 枪击 枪械 开枪 射击 枪战 步枪 手枪 gun guns gunshot gunshots pistol rifle shotgun",
              "刀剑 刀 剑 剑刃 挥剑 挥刀 拔剑 拔刀 出鞘 刀锋 刀刃 长剑 sword blade knife swords",
              "机枪 机关枪 连射 扫射 machinegun automatic", "换弹 上膛 reload reloading"],
    "1环境": ["森林 树林 雨林 丛林 forest woods jungle rainforest", "城市 街道 街景 街头 闹市 城区 city urban street",
             "人群 人潮 嘈杂 crowd crowds chatter"],
    "1水流": ["海浪 浪花 波浪 海水 海洋 海边 ocean sea waves surf",
             "滴水 水滴 水滴声 滴答 drip drops dripping",
             "水花 泼水 入水 溅水 splash splashing"],
    "1交通": ["汽车 车辆 赛车 轿车 car cars vehicle", "飞机 飞机声 客机 战机 aircraft airplane plane jet",
             "引擎 发动机 马达 engine motor rev revving", "刹车 轮胎 brake braking tire", "直升机 helicopter"],
    "": [
        # These qualities are metadata matches, with no invented CLAP label.
        "低沉 低频 低音 重低音 超低频 低鸣 轰鸣 隆隆 浑厚 深沉 深邃 deep low lowend sub subbass rumble braam bassy",
        "清脆 清亮 脆响 明亮 亮丽 透亮 晶莹 叮当 叮咚 crisp bright clear shiny",
        "沉闷 闷 暗淡 暗 哑音 压抑 浑浊 dull dark muted muffled",
        "尖锐 刺耳 尖细 高频 锐利 sharp shrill high piercing",
        "柔和 轻柔 轻盈 轻微 细腻 轻 轻声 轻轻 温柔 安静 soft light gentle quiet subtle",
        "厚重 沉重 有力 用力 强烈 生猛 重 重型 巨大 强劲 猛烈 heavy huge strong hard massive powerful",
        "短促 短 短暂 干脆 短音 瞬间 短小 short tight staccato quick",
        "长音 长 悠长 持续 长尾 长尾音 绵长 延音 连续 sustained long sustain continuous tail",
        "干声 干燥 干 dry", "干净 纯净 clean pure",
        "混响 回响 回声 空旷 湿声 空灵 空洞 空间 reverb reverberant echo wet spacious hollow",
        "失真 破音 饱和 过载 distortion distorted saturated overdrive",
        "粗糙 颗粒感 沙哑 颗粒 毛刺 rough gritty granular grainy raspy",
        "温暖 温润 暖 warm", "冰冷 冷 冷峻 cold icy",
        "恐怖 惊悚 阴森 诡异 可怕 horror creepy scary spooky eerie",
        "可爱 萌 俏皮 卡通 cute cartoon playful",
        "高速 快速 迅速 快 fast rapid speedy", "缓慢 慢速 慢 slow slowly",
        "远处 远 远景 远距离 distant far", "近处 近 近景 近距离 close near",
        "循环 循环段 loop loops loopable", "单发 单次 一次 单击 oneshot single",
        "倒放 反向 逆向 reverse reversed", "立体声 双声道 stereo", "单声道 mono",
        "泥土 泥地 dirt soil mud", "草地 草丛 草 grass", "雪地 雪 snow", "沙子 沙地 沙粒 sand", "冰块 冰 冰面 冰冻 ice frozen",
        "沙沙 窸窣 rustling rustle", "树叶 落叶 leaves leaf",
        "橡胶 胶皮 rubber", "铃铛 铃声 风铃 钟声 bell bells chime chimes",
    ],
}


def _lexicon():
    aliases = {}
    for keys, extra in _ALIASES.items():
        name = keys.split()[0][1:]
        words = [name, *extra.split()]
        for key in keys.split():
            words.extend((MATERIALS, SFX, SAM)[int(key[0])].get(name, "").split())
        words.extend({"踩镲": ["hi hat"], "底鼓": ["kick drum", "bass drum"], "科幻": ["sci fi"]}.get(name, []))
        group = (name, tuple(keys.split()), tuple(dict.fromkeys(words)))
        for word in words:
            aliases.setdefault(word, group)
    for key, details in _DETAILS.items():
        for phrase in details:
            words = tuple(phrase.split())
            for word in words:
                aliases[word] = words[0], tuple(key.split()), words
    return aliases


_LEX = _lexicon()
_NEGATE = set("不要 排除 去掉 过滤掉 去除 不含 不带 没有 不能有 除了 非 无 别带 别有 不要有 不想要 避开 no not without exclude except -".split())
_JOIN = set("和 以及 或者 或 还有 与 及 、 and or".split())
_FILLER = set((
    "帮我 请 给我 我想要 我需要 我想 找到 搜一下 查找 搜索 想找 找 寻找 想听 听一下 类似 类似于 像 有点 带有 "
    "带 点 一点 一种 一个 一段 一些 一下 很 特别 非常 比较 稍微 更 更加 要 需要 有 地面 地上 声音 的声音 音效 被 听起来 "
    "素材 采样 样本 的 地 上 在 从 下 里 时 了 声 音 感 感觉 着 是 但 但是 而是 带着 这种 那种 不太 太 "
    "a an the for in of on like with is sounds sound sample samples effect effects sfx"
).split())
# Longest Chinese words first. English aliases are matched as whole words.
_HAN = re.compile(r"[\u3400-\u9fff]")
_KNOWN = set(_LEX) | _NEGATE | _JOIN | _FILLER
_WORDS = sorted((w for w in _KNOWN if _HAN.match(w)), key=len, reverse=True)
_TOKEN = re.compile("|".join(_WORDS) + r"|[a-z0-9]+|[\u3400-\u9fff]|.", re.S)


def _tokens(text):
    unknown = []
    for match in _TOKEN.finditer(text):
        word = match.group()
        if _HAN.match(word) and word not in _KNOWN:
            unknown.append(word)
            continue
        if unknown:
            yield "".join(unknown)
            unknown.clear()
        yield word
    if unknown:
        yield "".join(unknown)


@lru_cache(maxsize=len(TIERS) + 1)
def _bank(model):
    directory = HOME / "models"
    path = directory / "labels.npz" if model == "clap" else directory / "clap2-labels" / f"{model}.npz"
    with np.load(path, allow_pickle=False) as archive:
        return {key: archive[key].astype(np.float32, copy=False) for key in archive.files}


def _vector(groups, excluded, model):
    # Each distinct anchor gets one vote, even if a query repeats a synonym.
    # A negative anchor is a small correction. Never subtract one of the
    # positive anchors (e.g. "wind, no rain" shares the same parent anchor).
    at = list(dict.fromkeys(keys for keys, _ in groups.values() if keys))
    if not at:
        return None
    bank = _bank(model)
    included = {key for keys in at for key in keys}
    against = list(dict.fromkeys(key for keys, _ in excluded.values() for key in keys if key not in included))
    v = np.mean([np.mean([bank[k] for k in keys], axis=0) for keys in at], axis=0)
    if against:
        v -= 0.3 * np.mean([bank[k] for k in against], axis=0)
    return v / np.linalg.norm(v)


def parse(text, model="clap"):
    """Parse one search without touching the catalog or loading model weights.

    A negator applies to the next phrase and explicitly joined exclusions.
    Unknown names remain literal metadata searches, including non-Latin tags.
    """
    if model not in ("clap", *TIERS):
        raise ValueError("未知的检索模型")
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"\b(?:hi[- _]+hats?|sci[- _]+fi|one[- _]+shot)\b",
                  lambda m: re.sub("[- _]", "", m[0]), text, flags=re.ASCII)
    text = re.sub(r"(?<=[a-z0-9])-(?=[a-z0-9])", " ", text)
    groups, excluded, positive = {}, {}, []
    negate = was_negative = False
    for word in _tokens(text):
        if word in _NEGATE:
            negate, was_negative = True, False
            continue
        if word in _JOIN:
            negate = negate or was_negative
            was_negative = False
        elif word in ",。.!?！？;；\n" or word in ("但", "但是", "而是", "要", "需要"):
            negate = was_negative = False
        elif was_negative and (word.isspace() or word in ("的", "的声音")):
            negate = False
        elif word not in _FILLER and word.isalnum():
            title, keys, terms = _LEX.get(word, (word, (), (word,)))
            (excluded if negate else groups)[title] = keys, terms
            was_negative = negate
        if not negate:
            positive.append(word)
    for key in excluded:
        groups.pop(key, None)
    return {
        "positive": "".join(positive).strip(" ,。.!?！？;；、\n"),
        "vector": _vector(groups, excluded, model),
        "concepts": [*groups, *("排除" + key for key in excluded)],
        "terms": [list(words) for _, words in groups.values()],
        "exclude": list(dict.fromkeys(word for _, words in excluded.values() for word in words)),
    }
