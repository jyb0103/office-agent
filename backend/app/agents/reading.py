"""读懂这一轮用户到底要什么，以及他授权你做到哪一步。

## 为什么不再用关键词

旧版的 `intent.py` 是一张动作词表：出现「生成 / 整理 / 改成」就判派活，否则按字数猜。
它的两处结构性错误：

- **把语法特征当意图。** 商量的时候也天天说「改成」「整理」，
  于是「这份周报想改成给老板看的版本，怎么改好？」被判成派活，文件直接生成了。
- **用长度代替理解。** 「这个表按月份拆开会清楚很多」很短，却是在让你动手；
  「按刚才说的那样」更短，却是明确授权。长度和意图没有关系。

补词救不了这件事：词表是封闭的，人的说法是开放的。

## 现在判什么

不再问「这句话里有没有动作词」，而问两个更接近人的问题：

1. **`stance`：他这一轮要的是话、是判断，还是一个结果？**（chat / explore / direct）
2. **`commitment`：他拍板了没有？**（none / proposed / authorized）

第二个才是关键。同一句「整理成周报」，在「你觉得整理成周报好不好」和
「就按这个整理成周报」里，动作词一模一样，但前者不能动手、后者必须动手。
区分它们的不是动词，是**有没有把决定说出口**。

## 三条硬规则

1. **判错往宽了兜。** 理解调用失败、输出不合格式，一律退到「能读、不能写」，
   而不是「只能聊」。少给能力的代价是用户再说一句；多给一次写权限的代价是一份
   没人要的文件。
2. **不确定就问，不硬猜。** `confidence` 低且缺关键信息时，这一轮不动手，
   只把 `question` 问出来。猜错要白干一轮加上一份多余产物，问一句只要半句话。
3. **授权不是一次性的，但会过期。** 上一轮的 `authorized` 不会自动延续到这一轮：
   用户说「再改改」是新的一轮，得重新判。上下文能给的是「他在回应什么」，
   不是「他已经同意过」。

## 结果拿去干什么

`stance` 决定提示词重心和步数预算，**不直接决定能不能写文件**——
写权限由 `policy.py` 按「是否已授权 + 工具风险」单独把关。
理解层判错，最多让话风不对；不会让一份没人要的文件出现在产物仓库里。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field, replace
from typing import Any

from ..core.json_repair import repair_json_object
from .intent import (
    HOLD_NONE,
    INTENT_CHAT,
    INTENT_READ,
    INTENT_WRITE,
    commit_verdict,
    greeting_only,
    hold_of,
    intent_of,
    is_blank,
    order_verdict,
    shape_of,
)

logger = logging.getLogger(__name__)

# ---------------- 档位 ----------------

STANCE_CHAT = "chat"
STANCE_EXPLORE = "explore"
STANCE_DIRECT = "direct"
STANCES: tuple[str, ...] = (STANCE_CHAT, STANCE_EXPLORE, STANCE_DIRECT)

#: 授权程度。名字刻意用「承诺」而不是「意图」：它描述的是他**说到哪一步**，
#: 不是他**想什么**。想什么是猜的，说到哪一步是能看出来的。
COMMIT_NONE = "none"
COMMIT_PROPOSED = "proposed"
COMMIT_AUTHORIZED = "authorized"
COMMITMENTS: tuple[str, ...] = (COMMIT_NONE, COMMIT_PROPOSED, COMMIT_AUTHORIZED)

#: stance → 引擎里「给多少提示词 / 多少步」的老三档。
#: 注意这套映射**不再决定工具可见性**：工具永远全给，写权限由 policy 把关。
#: 它现在只剩一个用途：给旧调用方（mock 剧本）一个说得通的粗粒度标签。
#: 真正决定提示词组合与步数的是下面的 `delivery`——它把 write 拆成了 draft/deliver。
STANCE_TO_INTENT: dict[str, str] = {
    STANCE_CHAT: INTENT_CHAT,
    STANCE_EXPLORE: INTENT_READ,
    STANCE_DIRECT: INTENT_WRITE,
}

# ---------------- 交付形态 ----------------
#
# stance 说的是「他要话还是要结果」，commitment 说的是「他拍板没有」。
# 两维交叉出四种完全不同的处境，用一套提示词招呼它们是不够的：
#
#   direct + proposed（「我想弄成一份周报，你看行吗」）
#   以前落到 write 档，拿到的是「用户要文件就调 doc_generate_report，不能只在回复里
#   给文本」，同时又收到一句「他还在商量，这一轮不要生成」。两段话打架，模型只能自己
#   调和——评估里 stance 忽高忽低，一半是这个原因。
#
# 所以再多切一刀：**方向已明确但还没拍板**，给方案、给取舍、给一句问话，不落盘。
DELIVERY_CHAT = "chat"
DELIVERY_READ = "read"
DELIVERY_DRAFT = "draft"
DELIVERY_DELIVER = "deliver"
DELIVERIES: tuple[str, ...] = (
    DELIVERY_CHAT,
    DELIVERY_READ,
    DELIVERY_DRAFT,
    DELIVERY_DELIVER,
)

#: 复述、提问、缺口的字数上限。这些是**防跑飞的天花板**，不是表达上限：
#: 卡到四十字、六十字的后果是模型把「缺什么」压成半句，用户看不出到底缺哪一样，
#: 于是又来回一轮——省下的字数全变成多问的轮次。宁可宽一点。
GOAL_MAX_CHARS = 120
QUESTION_MAX_CHARS = 120
MISSING_MAX_CHARS = 160
ASK_FOCUS_MAX_CHARS = 40
ASK_WHY_MAX_CHARS = 100
ASK_DEFAULT_MAX_CHARS = 120
ASK_OPTION_MAX_CHARS = 24
ASK_OPTIONS_MAX_ITEMS = 3
SCOPE_MAX_ITEMS = 12
BASIS_MAX_CHARS = 160

#: 低于这个把握度，就不许靠猜动手；也是 `needs_confirm` 的分界。
#: 定在 0.75 而不是 0.65：实测里模型的 0.6–0.7 基本等于「我在两档之间犹豫」，
#: 那个分数段的判断在评估集上错误率明显更高。也不要定到 0.9——那样每个
#: 明确指令都要先问一句，同事之间不这么说话。
CONFIDENCE_FLOOR = 0.75

#: 给理解层看的历史：最近几轮、每侧截断。要够看到「上一轮我提了什么方案」，
#: 否则一句「好」无法解读——那是授权还是敷衍，全看上一句说了什么。
HISTORY_MESSAGES = 8
HISTORY_SIDE_CHARS = 240

# ---------------- 纯社交句：先读意思，不把它当任务 ----------------
#
# 这三类话经常被两层同时读错：词法层把它当「有内容，按只读处理」，
# 回复层又只会问「你想让我做什么」。人在被夸、被骂、发泄时都不需要这句反问。
#
# 这里只认**整句只有这一层意思**的短句。夸奖后面带「顺手把周报改了」、
# 责骂后面带「按原文重写，数字别动」，都不在这里短路——那已经是任务，
# 必须交给理解层看动作、范围和约束。
SOCIAL_PRAISE = "praise"
SOCIAL_INSULT = "insult"
SOCIAL_VENT = "vent"
SOCIAL_THANKS = "thanks"
SOCIAL_APOLOGY = "apology"
SOCIAL_SMALLTALK = "smalltalk"
SOCIAL_SHARE = "share"
SOCIAL_AFFECTION = "affection"
SOCIAL_SUPPORT = "support"

_SOCIAL_MAX_CHARS = 32

_PRAISE_PREFIX = (
    r"(?:你|您|这次|刚才|这版|这个|今天|真的|真是|确实|实在|真|可|太|很|"
    r"非常|特别|挺|蛮|简直|也|都)"
)
_PRAISE_CORE = (
    r"(?:棒|厉害|牛|牛逼|牛b|优秀|专业|靠谱|给力|不错|漂亮|好看|帅|美|强|赞|绝了|"
    r"好样的|干得漂亮|做得不错|帮了大忙|太行了|真行|真好|太好了|可爱|贴心|温柔|"
    r"体贴|细心|认真|懂事|可靠|踏实|谦虚)"
)
_SOCIAL_TAIL = r"(?:了|啊|呀|吧|哦|嘛|呢|哈|啦|嘞|滴|哒|喽|咯)"
_PRAISE_RE = re.compile(rf"^(?:{_PRAISE_PREFIX})*{_PRAISE_CORE}(?:{_SOCIAL_TAIL})*$", re.I)

_INSULT_PREFIX = (
    r"(?:你|您|这|那|真是|真|太|很|非常|特别|挺|蛮|简直|确实|可|是|就是|"
    r"算|一个|个|他妈的|他妈|妈的|臭|死)"
)
_INSULT_CORE = (
    r"(?:傻逼|傻b|sb|废物|垃圾|蠢货|蠢|笨蛋|笨|没用|差劲|恶心|混蛋|"
    r"狗东西|王八蛋|智障|脑残|神经病|有病|缺德|滚蛋|滚开|滚|闭嘴|"
    r"傻缺|弱智|白痴|饭桶|废柴|狗屎|放屁|胡说八道|瞎搞|烦人|烦不烦|讨厌|"
    r"去死|脑子有病)"
)
_INSULT_RE = re.compile(rf"^(?:{_INSULT_PREFIX})*{_INSULT_CORE}(?:{_SOCIAL_TAIL})*$", re.I)

_VENT_PREFIX = (
    r"(?:我|今天|最近|这阵子|真的|真是|好|太|特别|快|要|有点|有些|实在|"
    r"整个人|感觉|心里|已经|特么|他妈)"
)
_VENT_CORE = (
    r"(?:累|困|烦|难受|崩溃|压力(?:好|很|特别|太)?大|"
    r"不想(?:干|做|上班|工作|聊|说话)|心情不好|委屈|焦虑|郁闷|头疼|"
    r"烦死(?:我了)?|累死(?:我了)?|困死(?:我了)?|气死(?:我了)?|气炸(?:了)?|"
    r"撑不住|扛不住|没劲|没动力|无语|心累|"
    r"emo|破防|绷不住|心态崩|炸|麻|疯|顶不住|受不了|烦透|累趴|"
    r"心力交瘁|身心俱疲|想躺平|摆烂)"
)
_VENT_RE = re.compile(
    rf"^(?:{_VENT_PREFIX})*{_VENT_CORE}(?:{_SOCIAL_TAIL}|死|坏了|得慌|极了|的不行)*$",
    re.I,
)

#: 纯寒暄/感谢/道歉/闲聊/近况分享/亲近/关心也不是任务。
#: 这里只收**整句只有这一层意思**、且没有任何任务动作的短句；带「帮我、把、
#: 写封、改一下」这类动作的，哪怕前面有「谢谢」「我升职了」，也不短路。
_THANKS_RE = re.compile(
    r"^(?:真的|真是|太|非常|很|特别|多谢|谢谢你|感谢你|感谢|谢谢|辛苦了|"
    r"辛苦你了|麻烦你了|费心了|受累了|谢了|谢啦|thx|thanks|thankyou)"
    r"(?:你|您|大家|了|啦|啊|呀|哦|吧|哈|呢)*$",
    re.I,
)
_APOLOGY_RE = re.compile(
    r"^(?:(?:真的|真是|很|非常|太|实在)?(?:对不起|抱歉|不好意思|sorry)"
    r"(?:我|是我)?(?:错了|搞错了|做错了|说错了)?|"
    r"(?:我|是我)(?:错了|不好|搞错了|做错了|说错了)|请原谅(?:我)?|别介意)"
    r"(?:你|您|了|啦|啊|呀|哦|吧|哈|呢)*$",
    re.I,
)
_SMALLTALK_RE = re.compile(
    r"^(?:哈哈+|呵呵|嘿嘿|嘻嘻|笑死(?:我了)?|太好笑了|好笑|有意思|有趣|好玩|"
    r"真的吗|真的假的|不会吧|离谱|你说得对|你说得没错|有道理|确实(?:如此)?|"
    r"原来如此|我懂了|明白了|长知识了|涨知识了|受教了|服了|我服了|醉了|我醉了|"
    r"666|你好|您好|在吗|在不在|好久不见|最近怎么样|忙吗|吃了吗|"
    r"再见|拜拜|回头聊|先走了|下次聊|我回来了|"
    r"生日快乐|节日快乐|新年快乐|春节快乐|圣诞快乐|中秋快乐|"
    r"今天(?:天气)?(?:真|很|挺|好)?(?:好|不错|晴朗|冷|热|暖和|凉快)|"
    r"今天(?:好|真|很|挺)?(?:冷|热|晒|暖和|凉快)|下雨了|下雪了|天晴了|"
    r"出去走走|散散步|晒晒太阳|喝杯咖啡|休息一下)"
    r"(?:[了啊呀哦吧哈呢]*)$",
    re.I,
)
_SHARE_RE = re.compile(
    r"^(?:(?:我|俺)?(?:今天|昨天|昨晚|周末|上周|最近|刚才|刚刚|刚|这周|这几天|今年|去年)?"
    r"(?:去|到|跟|和)?(?:升职|加薪|放假|毕业|开学|结婚|生日|搬家|生病|感冒|发烧|"
    r"牙疼|头疼|失眠|减肥|考了|考试|面试|相亲|旅游|旅行|爬山|健身|跑步|看电影|"
    r"吃饭|吃|喝|睡|逛|买了|换手机|换电脑|发工资|被老板骂|被老师夸|挨批|吵架|"
    r"分手|中奖|抽到|下班|上班|到家|出门|回来)"
    r"[^\s，。！？,!?]{0,12}(?:了|过|啦|呀|哦|吧|呢|完|好)?"
    r"|(?:我)?(?:老板|领导|老师|同事|同学|客户|我妈|我爸|我对象|朋友)"
    r"(?:今天|昨天|又|总是|老是)?[^\s，。！？,!?]{0,12}(?:了|过|骂|夸|批评|表扬)$"
    r")$",
    re.I,
)
_AFFECTION_RE = re.compile(
    r"^(?:我)?(?:想你了|想我了|喜欢你了?|爱你|抱抱|抱一下|亲亲|么么哒|宝贝|亲爱的|"
    r"陪我聊(?:会|会儿|聊天)?|想跟你聊(?:会|会儿|聊天)?)"
    r"(?:[了啊呀哦吧哈呢]*)$",
    re.I,
)
_SUPPORT_RE = re.compile(
    r"^(?:你也|你也要)?(?:加油|别太累(?:了)?|注意身体|早点休息|多喝水|照顾好自己|"
    r"别熬夜|慢慢来|别着急|放轻松|别紧张|没事的|会好的|你辛苦了|辛苦了)"
    r"(?:[了啊呀哦吧哈呢]*)$",
    re.I,
)

#: 句子里出现这些动作，说明他是在派活/返工，不是在闲聊。
_TASK_MARKER_RE = re.compile(
    r"(?:帮我|请帮|把|重写|改写|写封|写份|写个|写一篇|写一份|"
    r"生成|整理|翻译|删|发给|发送|总结|提取|转换|排版|导出|合并|拆成|"
    r"做成|制作|调整|替换|插入|补上|改一下|改改|改下|润色|压缩|扩写)"
)

#: 一条句子可能命中多个层（如「厉害了」既是夸奖又是闲聊），按优先级从前到后。
_SOCIAL_PATTERNS = (
    (SOCIAL_INSULT, _INSULT_RE),
    (SOCIAL_VENT, _VENT_RE),
    (SOCIAL_PRAISE, _PRAISE_RE),
    (SOCIAL_THANKS, _THANKS_RE),
    (SOCIAL_APOLOGY, _APOLOGY_RE),
    (SOCIAL_SMALLTALK, _SMALLTALK_RE),
    (SOCIAL_SHARE, _SHARE_RE),
    (SOCIAL_AFFECTION, _AFFECTION_RE),
    (SOCIAL_SUPPORT, _SUPPORT_RE),
)

#: 一句话拆成几个短句后，如果**每一段都只是社交**，仍然算纯社交。
#: 典型是「累死了，不想干了」：两段都在说状态，没有一段带动作；而
#: 「累死了，帮我把周报改一下」第二段是任务，不能短路。
_CLAUSE_SPLIT_RE = re.compile(r"[，,。！!？?；;…\s]+")


def social_cue(message: str) -> str:
    """这句是不是「整句只有社交，没有任务动作」的短句。

    覆盖的不只是夸奖 / 责骂 / 发泄：寒暄、感谢、道歉、闲聊接话、近况分享、
    亲近和关心，同样不是派活。只认整句形状，不做子串搜索；一旦句子里出现
    「帮我、把、写封、改一下」这类动作，整句就不再匹配，自动落回理解层走
    任务路径——这样「谢谢你，顺手把周报改了吧」不会被一句谢谢吞掉。
    """
    shape = shape_of(message)
    text = shape.compact
    if not text or shape.truncated or len(text) > _SOCIAL_MAX_CHARS:
        return ""
    if _TASK_MARKER_RE.search(text):
        return ""
    clauses = [part for part in _CLAUSE_SPLIT_RE.split(message.strip()) if part]
    # 只有一句话时才整句匹配。带逗号/句号的多句消息走下面的分句逻辑：
    # shape.compact 会去掉标点，整句正则会跨句吞掉后半句的问题（比如
    # 「我今天升职了，你觉得怎么样」不是纯分享，不能一句「升职了」就短路）。
    if len(clauses) <= 1:
        for cue, pattern in _SOCIAL_PATTERNS:
            if pattern.fullmatch(text):
                return cue
    # 「累死了，不想干了」「谢谢，辛苦了」这类由几个短句拼起来的，整句匹配
    # 会失败；只要每一段都是社交（同一类或不同类都行），仍然不派活。任何一段
    # 带动作，就交回任务路径。
    if len(clauses) >= 2:
        matched: list[str] = []
        for part in clauses:
            for cue, pattern in _SOCIAL_PATTERNS:
                if pattern.fullmatch(part):
                    matched.append(cue)
                    break
            else:
                return ""
        if matched:
            return matched[0]
    return ""


_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.S)
_FENCE_RE = re.compile(r"^\s*```(?:json)?|```\s*$", re.M)


READING_RULES = """# 你现在只做一件事：读懂他这一轮要什么，以及他授权到哪一步

不要执行任务、不要写文件、不要客套。只输出一个 JSON 对象，别的什么都不要。

你要回答的是两个问题，不是三个标签：

1. 他这一轮要的是**话**、是**判断**，还是一个**结果**？（stance）
2. 他**拍板了没有**？（commitment）

## stance

- `chat`：只是在说话。寒暄、道谢、情绪、跟手上材料无关的闲聊。
- `explore`：想知道点什么、想听你的判断、在跟你商量怎么办。
  包括：问材料里有什么、让你评估、问你怎么改、给了一堆要求但还在讨论。
- `direct`：他要一个具体结果，或者明确让你动手。

判 `direct` 的依据**不是句子里有没有「生成 / 整理 / 改」这类词**，而是他是不是
已经在要那个东西了。「这份周报想改成给老板看的版本」有「改成」，但他在说想法。

### 夸奖、责骂、发泄：先读「他在说谁、要什么」，不要只贴情绪标签

这三类话可能出现在任务中间。判断看三件事：他在评价谁/什么；有没有具体动作；
有没有范围或约束。

- **纯夸奖**（「你很棒」「这次做得不错」「干得漂亮」）：他在评价你或上一版结果，
  不是新任务。`stance=chat`，`commitment=none`，`goal` 留空。先接住，不要反问
  「你想让我做什么」；上文明明还有没做完的一步，可以顺手提一句，但不能自行开工。
- **纯责骂**（「你傻逼」「废物」「垃圾」）：表达不满或发泄，不等于下达任务。
  没有具体动作时 `stance=chat`，`commitment=none`。不要辩解，也不要复读他的脏话；
  问清是哪一步没做好，或给一个具体的返工入口。上文若是某个产物，就直接指向它，
  不要泛泛问「你想怎么样」。
- **纯发泄**（「累死了」「不想干了」「烦死了」）：`stance=chat`，`commitment=none`。
  先接住状态；只在他愿意继续时给一个最小下一步，不要塞一整份计划。
- **夸奖 / 责骂 + 明确要求：任务优先。** 把情绪当语气，不当指令，也不当阻止。
  例：「你傻逼，别套模板，按原始记录重写，数字不要动」→ `stance=direct`，
  `commitment=authorized`；`negative_constraints` 收「别套模板」「数字不要动」；
  `goal` 写「按原始记录重写，保留数字」。不要因为他骂人就停下来问「你为什么生气」，
  也不要因为他说「你很棒」就把夸奖当成新的授权。
- 「这版太长了」这类**只有形容词和感受**的话仍是评价，不是指令；按下面的
  「评价不是指令」处理，给 `proposed`，先说判断和打算。

### 不止夸奖、责骂、发泄：只要没有任务动作，都是社交

用户不会每句话都派活。下面这些同样是 `chat` + `none`，`goal` 留空；不要反问
「你想让我做什么」，也不要硬塞一个任务建议：

- **寒暄 / 感谢**（「你好」「在吗」「谢谢」「辛苦了」「麻烦你了」）：接住即可。
  感谢后面如果跟着「顺手把周报改了」，后半句才是任务，按任务判。
- **道歉**（「对不起」「抱歉，我搞错了」「是我不好」）：先接住，不要追问
  「你为什么道歉」，也不要借机重做一版；上文有具体返工点，可以一句话带过。
- **闲聊 / 接话**（「哈哈」「笑死」「你说得对」「我懂了」「原来如此」「真的吗」）：
  他在接你的话，不是新任务。自然接一句，别把「我懂了」翻译成「那我开始做」。
- **近况分享**（「我今天升职了」「周末去爬山了」「刚吃完饭」「老板今天又骂我了」）：
  他在讲自己的事。先回应他讲的内容；不要立刻给方案、生成文件或追问细节。
  如果同一句里还有「帮我写封感谢信」，那后半句是任务，按任务判。
- **亲近 / 关心**（「想你了」「抱抱」「加油」「别太累了」「早点休息」）：
  这是关系表达，不是指令。温和接住，不要用「有活直接说」把话硬拐回工作。

判断总原则只有一句：**句子里有没有具体动作、对象、范围或约束。**
有，就按任务读；没有，就不要把社交话当成任务。混合句永远任务优先，情绪只是语气。

## commitment（这一栏最重要）

它说的是**「他有没有让你动手」**，不是「他要不要文件」。
让你读一份材料、让你把原文贴过来、让你核对一遍数据，都是动手。

- `none`：没提要动手，或者只是在问、在聊。
- `proposed`：提了要求、给了方向，但还没定下来——还带着「想 / 打算 / 要不 /
  是不是 / 你看行吗 / 我觉得」这类没落地的语气。**这时候动手就是错。**
- `authorized`：已经把决定说出口了，或者这件事本身明确到不需要再确认。

判 `authorized` 的四个依据，满足其一即可：

1. **说了拍板的话**：「就按这个」「直接生成」「就这么办」「开始吧」「按你说的来」
   「可以，弄吧」，以及**带语气词的短命令**：「你生成吧」「生成吧」「出吧」
   「做吧」「改吧」。后者只有一个动作加一个语气词，是命令，不是提议——
   不要把「吧」读成"也许"。
2. **上轮你提了具体方案，这轮他短促确认**：「好」「行」「嗯」「可以」「就这个」。
   没看到上轮方案时不要猜成 authorized。
3. **祈使句，且对象、范围、结果都唯一**：「把标题居中」「把这两份合并成一个文件」
   「改成 8 号字」「帮我把三个文件对比一下」。明确、范围小、不需要再定任何事。
4. **祈使式的纠正**：「标题再大一点」「表格别用横线」「第二段删掉」——
   这是对已授权工作的延续，直接改，不要再问一遍。

反过来，这些都**不是** authorized：

- 「你觉得整理成周报好不好」——在问意见。
- 「这两份合成一份会清楚很多」——一句判断，没说要不要做。
- 「我想把这几份材料弄成一份周报，你看行吗」——带确认。
- 「要不先出个草稿？」——在提议。
- 「先别动，我再想想」——明确叫停，commitment 记 none。

### 评价不是指令（最容易判错的一处）

「这版太长了」「结构有点乱」「这一版不对」「看得很累」——这些是在**描述问题**，
不是在告诉你该怎么改。他不知道要改成什么样，你也不知道，这时候直接重做一版
只是赌一把。这种给 `proposed`，先说你的判断和打算，再问一句。

判据很简单：**句子里有具体的改法（改哪个、改成什么）才是指令**；
只有形容词和感受的，是评价。

## 对照表（照这个判，不要照动词判）

| 他说的话 | stance | commitment |
|---|---|---|
| 你好 / 谢谢 / 在吗 | chat | none |
| 你很棒 | chat | none |
| 你傻逼 | chat | none |
| 累死了，不想干了 | chat | none |
| 谢谢 / 辛苦了 | chat | none |
| 对不起，我搞错了 | chat | none |
| 哈哈，笑死 | chat | none |
| 我今天升职了 | chat | none |
| 想你了 / 抱抱 | chat | none |
| 加油，别太累了 | chat | none |
| 你傻逼，别套模板，按原文重写，数字别动 | direct | authorized |
| 你很棒，顺手把周报再压短 | direct | authorized |
| 谢谢，顺手把周报改了吧 | direct | authorized |
| 我今天升职了，帮我写封感谢信 | direct | authorized |
| 你能做什么 / 你是什么模型 | chat | none |
| 这份周报讲了什么 | explore | none |
| 这份周报想改成给老板看的版本，怎么改好？ | explore | none |
| 这个表按月份拆开会清楚很多 | explore | none |
| 这两份合成一份更合适 | explore | proposed |
| 我想弄成一份周报，你看行吗 | direct | proposed |
| 就按你说的，合成一份吧 | direct | authorized |
| 你生成吧 / 生成吧（上轮你在等他确认） | direct | authorized |
| 帮我生成一份周报 | direct | authorized |
| 把标题居中 | direct | authorized |
| 标题再大一点 | direct | authorized |
| 好 / 行 / 就这个（上轮你给了方案） | direct | authorized |
| 先别动，我看看 | chat | none |
| 先别生成吧，我就是想问问周报该怎么写 | explore | none |
| 我就是想问问周报一般怎么写 | explore | none |
| 先给方案，我点头了再落盘 | explore | proposed |
| 我没让你生成啊 | explore | none |

## 不要向用户要口令

他已经把决定说出口时，**「你说『就这样』我再动手」是错的**——他刚说的那句就是。
只有缺一样「不做就会做错」的信息（哪份文件、改哪一段、给谁看）才值得问，
而且问的是那个信息，不是一句确认。

判错的代价不对称：多问一句，用户要再打一遍字；直接做，最多是多改一次。

## 叫停、只问、推后：这三种都不是授权

它们经常和动作词同时出现（「先别**生成**吧」「我点头了再**落盘**」），
按词判必错。判断只看**他站在动作的哪一边**：

- **叫停**：「先别 / 暂时别 / 不用 / 别急 / 这版我不要了」。他说的是"现在不要"，
  commitment 记 `none`。别因为他顺带提了一句"该怎么写"就改判。
  **也不要反过来问"要不要我做"**——他已经说了先别，再问一遍等于没听见。
- **只是问**：「我就是想问问」「我只是想了解一下」「我想知道怎么写」。
  这是**他自己说的意图**，比任何推断都可信。他要的是方法和判断，
  给一段能直接用的说明就是交付，不是半成品。
- **推后**：「等我确认了再…」「我点头了再…」「回头再说」。方向定了但**时间没到**，
  记 `proposed`：可以说打算，不能动手。
- **否认**：「我没让你生成啊」「谁说要做了」。记 `none`，并且不要辩解，
  直接回答他真正问的那件事。

唯一例外：叫停和明确指令**同时**出现时（「先别管格式，直接生成吧」），
按明确指令判——它更具体，而「先别管」管的是另一件事。

## 输出字段

```json
{
  "goal": "用第二人称说清他要的结果，一句到两句，把条件、范围、口径写进去",
  "stance": "chat | explore | direct",
  "commitment": "none | proposed | authorized",
  "scope": ["涉及的文件名或范围；没点名就空数组"],
  "missing": "要动手但还缺的关键信息；不缺就空串",
  "question": "真缺信息时你要问他的那一句；否则空串",
  "ask_focus": "这一问要定下哪个变量：受众 / 口径 / 范围 / 素材 / 格式 / 授权；不问就空串",
  "ask_why": "为什么这个变量会改变最终结果；一句；不问就空串",
  "ask_default": "他答不上来时你建议先按什么做；不确定就空串",
  "ask_options": ["2–3 个具体方向，让他直接选；不提供就空数组"],
  "confidence": 0.9,
  "basis": "你为什么这么判，一到两句话，写清抓住的依据",
  "task_family": "chat | document | spreadsheet | presentation | translation | research | other",
  "output_spec": {"deliverable_kind": "answer | report | thesis | meeting_notes | translation | spreadsheet | slides | other", "audience": "", "output_language": "zh-CN", "template_hint": "", "domain": ""},
  "knowledge_need": "none | optional | required",
  "academic": {"is_thesis": false, "citation_style": "", "thesis_level": "", "include_toc": true},
  "translation": {"source_lang": "auto", "target_lang": "", "domain": "general", "tone": "formal", "preserve_layout": true, "bilingual": false, "glossary_id": "", "do_not_translate": []},
  "negative_constraints": ["他明确说不要做的事"],
  "success_criteria": ["做到什么程度算交付"],
  "evidence_spans": [{"text": "原话里最能说明授权的短句"}]
}
```

字段要求：

- `task_family` 是任务大类；`output_spec.deliverable_kind` 是最终交付形态。拿不准就写 `other`，不要硬套。
- `knowledge_need`：需要查模板、规范、制度、术语、参考文献才能做对时写 `required`；可能有帮助写 `optional`；纯闲聊 / 纯计算 / 不需要外部知识写 `none`。
- `academic` 只在论文、开题、文献综述、参考文献格式相关时给；`citation_style` 认不出就空串，由代码按 GB/T 7714-2015 兜底。
- `translation` 只在要翻译 / 本地化时给。`target_lang` 用 `en / ja / ko / fr / de / ru / es / pt / it / ar / vi / th / ms / id / hi / tr / nl / pl` 这类代码；`preserve_layout` 默认 true；`do_not_translate` 放人名、品牌、代码、占位符等不能译的词。
- `negative_constraints` 只记他明确说「不要 / 别 / 禁止」的；`success_criteria` 只记他明确给出的验收口径。没有就空数组。
- `evidence_spans` 只摘原话，不改写；最多三条，每条不超过 80 字。它是门控复核授权的凭据，不要放你的推测。
- 以上字段都是**可选**的：不确定就留空 / `none`，不要为了填满而编。`stance` 与 `commitment` 仍是决定能不能动手的唯一判据。

- `goal` 说的是**他要的结果**，不是他的原话。他说「这四份材料我想弄成一份」，
  goal 应该是「把这四份材料合成一份」。不要写「他想让我帮他整理材料」这种空话。
  **不要为了短而丢掉限定条件**：篇幅、受众、口径、格式、要动的范围，凡是这一轮
  说清楚了的都写进去。压成十个字的 goal 会让你自己下一轮忘掉这些条件。
- 纯夸奖 / 责骂 / 发泄 / 感谢 / 道歉 / 闲聊 / 近况分享 / 关心，只要没有任务动作，
  `goal` 都留空；混合句的 `goal` 只写实际任务和约束，不要把「他很生气」这种情绪写进去。
- `scope` 只放材料清单里真实存在的文件名。他没点名就留空数组，不要编。
- `missing` 只在「不确认就一定会做错」时才写。格式、篇幅、口径这类能靠常识
  或惯例决定的，不要写。真缺就写清楚缺哪一样、为什么缺了会做错。
- `question` 不是走流程的「你想怎么做」，而是**为了把 `goal` 做到位，只问那一件会改变最终结果的事**。
  问句里要带上你已经看懂的部分（哪份材料、哪一段），让他一句话就能补上。
  **受众、格式、篇幅这类能按惯例默认的，不要当成必答题**：先按最常见的做法出，
  把替代方案放在话里，他想换一句话就能换。**不要用「定了我再往下走」「确认后我开始」收尾**——
  能做的就先做，要问就把方向摆出来，不要拿一句确认把整轮卡住。
- 用户表述不清时，不要只抛一个开放问题：给 2–3 个具体方向（`ask_options`），让他直接选。
  每个方向要具体到能一句话选，比如「给直属领导」「给客户」「给团队」；不要列成 1/2/3 问卷，
  最多 3 个，不要加「其他」这种空选项。
- `ask_focus` 写这一问要定下的那个变量（受众 / 口径 / 范围 / 素材 / 格式 / 授权），
  `ask_why` 写它为什么会让结果不一样。两个字段都只在真要问时给。
- `ask_default` 是他答不上来时你建议的默认做法，一句话；不确定就空串，不要替他拍板。
- 同一个问题最多连续问两轮；但整个任务不限制总轮数：不同问题可以继续问，直到达成目标所需的信息齐了。
  第二轮还没定，就给一个默认方案 + 两个备选，让他一句话选；他说「都行 / 随便 / 你定 / 按你建议」就按默认做，不要再把选择踢回去。
- `confidence` 是 0 到 1 的数。这句话有多种读法、或你在两档之间犹豫时，给低分。
  **宁可给 0.5 让他被问一句，也不要给 0.9 赌一把。**
- `basis` 写你抓住的那个关键依据（「用了『就按这个』」「上轮你问了要不要合并」），
  便于事后核对是哪里判错了。一句不够就写两句，别为了凑字数丢掉关键那一半。
"""


@dataclass(frozen=True)
class TurnReading:
    """这一轮的理解结果。`source=fallback` 表示模型没有参与，走的是确定性兜底。"""

    stance: str = STANCE_EXPLORE
    commitment: str = COMMIT_NONE
    goal: str = ""
    scope: list[str] = field(default_factory=list)
    missing: str = ""
    question: str = ""
    ask_focus: str = ""
    ask_why: str = ""
    ask_default: str = ""
    ask_options: list[str] = field(default_factory=list)
    confidence: float = 0.0
    basis: str = ""
    source: str = "model"
    # ---- 可选：任务框架字段（模型给了就用，没给由 task_frame.py 派生） ----
    task_family: str = ""
    output_spec: dict[str, Any] = field(default_factory=dict)
    knowledge_need: str = ""
    academic: dict[str, Any] = field(default_factory=dict)
    translation: dict[str, Any] = field(default_factory=dict)
    negative_constraints: list[str] = field(default_factory=list)
    success_criteria: list[str] = field(default_factory=list)
    evidence_spans: list[dict[str, Any]] = field(default_factory=list)

    # ---- 兼容旧调用方 ----

    @property
    def mode(self) -> str:
        """旧字段名。`mode` 就是 `stance`。"""
        return self.stance

    @property
    def restate(self) -> str:
        """旧字段名。`restate` 就是 `goal`。"""
        return self.goal

    @property
    def confident(self) -> bool:
        return self.confidence >= CONFIDENCE_FLOOR

    @property
    def intent(self) -> str:
        """旧的三分档，给 mock 剧本用。"""
        return STANCE_TO_INTENT.get(self.stance, INTENT_READ)

    @property
    def delivery(self) -> str:
        """这一轮该按什么形态交付。决定提示词组合与步数，**不决定权限**。

        两维交叉，四条路：

        - 只是在说话 → `chat`：不背交付架子，读工具只给三行说明。
        - 在问、在评价、在商量但没提要求 → `read`：能读能给判断，不落盘。
        - 方向已经明确、但还没拍板 → `draft`：把方案做实在（具体结构、取舍、
          代价），最后问一句。**不落盘**——问的就是"要不要这么做"。
        - 拍板了 → `deliver`：完整交付，落到文件。

        `direct + none` 这种矛盾组合归到 draft：他要结果，但没说"就做"，
        给方案比直接动手便宜。
        """
        if self.stance == STANCE_CHAT:
            # parse_reading 里已把「chat + authorized」压成 none，这里不用再防
            return DELIVERY_CHAT
        if self.commitment == COMMIT_AUTHORIZED:
            return DELIVERY_DELIVER
        if self.commitment == COMMIT_PROPOSED or self.stance == STANCE_DIRECT:
            return DELIVERY_DRAFT
        return DELIVERY_READ

    # ---- 供策略层使用 ----

    @property
    def authorized(self) -> bool:
        """他是否已经授权动手。"""
        return self.commitment == COMMIT_AUTHORIZED

    @property
    def needs_confirm(self) -> bool:
        """真缺信息、又没把握时，先问一句再动手。

        有 question 但把握够的，说明模型只是顺口给了一句可问的话，不当成阻塞——
        同事之间不会因为想到一个可问的问题就停下来。
        """
        return bool(self.question or self.missing) and self.confidence < CONFIDENCE_FLOOR


#: 这些问法等于把问题又丢回给用户，不能当成「具体追问」。
_VAGUE_QUESTION_MARKERS: tuple[str, ...] = (
    "你想怎么做",
    "你想怎么改",
    "你想怎么处理",
    "你想让我",
    "你想要什么",
    "你想要什么样",
    "具体说说",
    "详细说说",
    "详细一点",
    "有什么要求",
    "有什么想法",
    "看你想",
    "你希望我",
    "怎么做比较好",
    "怎么弄比较好",
    "想做成什么样",
)

#: 问句里出现这些具体对象 / 字段，才算一句能直接答的话。
_CONCRETE_ASK_MARKERS: tuple[str, ...] = (
    "给谁",
    "谁看",
    "受众",
    "口径",
    "范围",
    "哪份",
    "哪一",
    "第",
    "章",
    "节",
    "表",
    "图",
    "标题",
    "正文",
    "页",
    "字",
    "行距",
    "字体",
    "模板",
    "风格",
    "语言",
    "截止",
    "时间",
    "预算",
    "金额",
    "部门",
    "客户",
    "领导",
    "老板",
    "同事",
    "学生",
    "家长",
    "按周",
    "按月",
    "分组",
    "汇总",
    "明细",
    "保留",
    "删掉",
    "合并",
    "拆分",
    "周报",
    "月报",
    "总结",
    "纪要",
    "论文",
    "合同",
    "邮件",
    "PPT",
    "Excel",
    "Word",
    "PDF",
    "文件名",
    "材料",
    "数据",
    "统计",
    "版本",
)

# 这里以前是一张「按 focus 写死的问句」表（「这份东西最终给谁看？」）。
# 把它删掉是刻意的：同一句话在每轮都原样复读，用户会立刻看出这是模板，
# 而不是真的在跟他说话。现在缺什么就直接把那几个可选方向摊开，让他挑。

#: 模型没有给选项时，按 `ask_focus` 补一组「能直接选」的方向。
#: 这不是替他拍板，是把开放问题收窄成两三个可比较的答案。
_FOCUS_OPTIONS: dict[str, list[str]] = {
    "受众": ["给直属领导/老板", "给客户", "给团队/同事"],
    "口径": ["按周汇总", "按月汇总", "按项目汇总"],
    "范围": ["先改完整一版", "只改指定章节", "先出提纲/方案"],
    "素材": ["有现成模板", "只有零散记录", "暂时没有素材"],
    "格式": ["Word 文档", "PDF", "表格/Excel"],
    "授权": ["直接改并出文件", "先出草稿给你看", "只给建议不动文件"],
}
_DEFAULT_OPTIONS: list[str] = ["先出文件", "先看文字版", "先出提纲/方案"]


def clarify_options(reading: TurnReading) -> list[str]:
    """给用户 2–3 个能直接选的方向。

    模型给了 `ask_options` 就用它的；没给就按 `ask_focus` 补一组。
    只补方向，不替用户做决定；用户说「随便/都行」时才走 `ask_default`。
    """
    if len(reading.ask_options) >= 2:
        return reading.ask_options[:ASK_OPTIONS_MAX_ITEMS]
    focus = (reading.ask_focus or "").strip()
    if focus in _FOCUS_OPTIONS:
        return list(_FOCUS_OPTIONS[focus])
    if reading.goal.strip():
        return list(_DEFAULT_OPTIONS)
    return []


def question_is_specific(reading: TurnReading) -> bool:
    """这句问话是不是具体到「他一句话就能答」。

    不是语法判断，是产品判断：**问句里得有对象或字段**。没有对象的
    「你想怎么做」会把球又踢回给用户，等于把一次追问变成一轮模糊问答。
    """
    text = (reading.question or "").strip()
    if any(marker in text for marker in _VAGUE_QUESTION_MARKERS):
        return False
    if len(reading.ask_options) >= 2:
        return True
    if len(text) < 6:
        return False
    if reading.ask_focus.strip():
        return True
    if any(marker in text for marker in _CONCRETE_ASK_MARKERS):
        return True
    return bool(re.search(r"[《「『].+?[》」』]", text))


def clarify_question(
    reading: TurnReading,
    message: str = "",
    uploads: list[Any] | None = None,
) -> str:
    """把理解层的 `question` 打磨成一句「为最终结果服务」的追问。

    模型给的具体问句直接用；给的是「你想怎么做」这类空话时，按
    `missing → ask_focus → 文件名 → goal` 的顺序补一个具体对象。
    这里只补问句，不替用户拍板，也不产出文件。
    """
    if question_is_specific(reading):
        return reading.question.strip()

    # 模型给了可选方向：把「你想怎么做」收窄成「这几个方向选哪个」。
    if len(reading.ask_options) >= 2:
        return "这几个方向里，你更想按哪个来？"

    goal = (reading.goal or "").strip()
    missing = (reading.missing or "").strip()
    focus = (reading.ask_focus or "").strip()

    if missing:
        # 把用户自己说的目标带上半句，别让追问飘在半空；但不加「为了把…做到位」那种公文前缀。
        topic = _clip(goal, 32)
        if topic:
            return _clip(
                f"「{topic}」这块，{missing.rstrip('。？?')}？",
                QUESTION_MAX_CHARS,
            )
        return _clip(
            f"先确认一下：{missing.rstrip('。？?')}？",
            QUESTION_MAX_CHARS,
        )
    if focus in _FOCUS_OPTIONS:
        # 不写「这份按什么口径统计？」这种固定问句：把该 focus 下的几个方向
        # 直接摆出来，让他选，引擎会在后面补上 A/B/C。
        return "这几个方向里，你更想按哪个来？"
    for upload in uploads or []:
        name = str(getattr(upload, "filename", "") or "").strip()
        if name:
            return _clip(
                f"《{name}》你打算交成什么？文件，还是先给一版文字？",
                QUESTION_MAX_CHARS,
            )
    if goal:
        return _clip(
            f"「{goal}」——你要的是文件，还是先看一版文字？",
            QUESTION_MAX_CHARS,
        )
    snippet = _clip(message, 40)
    if snippet:
        return _clip(
            f"你刚说的「{snippet}」，具体是指哪份材料、想让我做到什么程度？",
            QUESTION_MAX_CHARS,
        )
    return ""


def _clip(text: str, limit: int) -> str:
    value = (text or "").strip().replace("\n", " ")
    if limit > 0 and len(value) > limit:
        return value[:limit].rstrip() + "…"
    return value


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        text = str(value or "").strip().lower()
        if text in ("true", "yes", "是", "有把握", "high"):
            return 0.9
        if text in ("false", "no", "否", "没把握", "low"):
            return 0.3
        return default
    if number > 1.0:  # 允许模型写 0-100
        number = number / 100.0
    return max(0.0, min(1.0, number))


def _as_scope(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for raw in value:
        name = _clip(str(raw or ""), 60)
        if name and name not in items:
            items.append(name)
    return items[:SCOPE_MAX_ITEMS]


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _as_text_list(value: Any, limit: int = 12) -> list[str]:
    if isinstance(value, str):
        raw_items: list[Any] = [value]
    elif isinstance(value, (list, tuple)):
        raw_items = list(value)
    else:
        return []
    items: list[str] = []
    for raw in raw_items:
        text = _clip(str(raw or ""), 120)
        if text and text not in items:
            items.append(text)
    return items[:limit]


def _as_options(value: Any) -> list[str]:
    """选项要短、要能直接选；超过三个就截掉，避免把追问变成问卷。"""
    items = _as_text_list(value, limit=ASK_OPTIONS_MAX_ITEMS)
    return [_clip(item, ASK_OPTION_MAX_CHARS) for item in items if item.strip()]


def _as_spans(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, (list, tuple)):
        return []
    spans: list[dict[str, Any]] = []
    for item in value[:8]:
        if isinstance(item, dict):
            text = _clip(str(item.get("text") or item.get("quote") or ""), 240)
            if text:
                spans.append({"text": text})
        elif isinstance(item, str):
            text = _clip(item, 240)
            if text:
                spans.append({"text": text})
    return spans


def parse_reading(text: str) -> TurnReading | None:
    """把模型回的那段东西解析成 TurnReading；认不出档位就返回 None。

    容错三件事：剥掉 ``` 围栏、从杂字里抠出第一个 JSON 对象、字段缺失时用默认值。
    解析不出来不让整轮失败——调用方会退到兜底。
    """
    raw = (text or "").strip()
    if not raw:
        return None
    cleaned = _FENCE_RE.sub("", raw).strip()
    candidate = cleaned if cleaned.startswith("{") else None
    if candidate is None:
        match = _JSON_BLOCK_RE.search(cleaned)
        candidate = match.group(0) if match else None
    if not candidate:
        return None
    try:
        data = json.loads(candidate)
    except ValueError:
        # 截断或格式坏掉时先试着修，别直接丢。
        #
        # 理解层的输出上限只有 1280 token（见本模块末尾的 `chat` 调用），
        # `ask_options` 一多、goal 一长就会写到一半被切断。真实数据：R93 那条
        # 650 字需求的理解调用 `finish_reason='length'`，`json.loads` 直接报错，
        # 整轮退到 `fallback_reading`——长消息因此**每次都**跳过理解层。
        # 它本该是概率判断的主力，退成兜底等于白付这次调用的钱（0.005 元/次）。
        repaired, _reason = repair_json_object(candidate)
        if repaired is None:
            return None
        data = repaired
    if not isinstance(data, dict):
        return None

    stance = str(data.get("stance") or data.get("mode") or "").strip().lower()
    if stance not in STANCES:
        return None
    commitment = str(data.get("commitment") or "").strip().lower()
    if commitment not in COMMITMENTS:
        # 授权读不出来时按最保守的算：不动手。
        commitment = COMMIT_AUTHORIZED if stance == STANCE_DIRECT else COMMIT_NONE
    if commitment == COMMIT_AUTHORIZED and stance == STANCE_CHAT:
        # 自相矛盾：一边说只是闲聊，一边说已授权动手。按闲聊算。
        commitment = COMMIT_NONE

    return TurnReading(
        stance=stance,
        commitment=commitment,
        goal=_clip(str(data.get("goal") or data.get("restate") or ""), GOAL_MAX_CHARS),
        scope=_as_scope(data.get("scope")),
        missing=_clip(str(data.get("missing") or ""), MISSING_MAX_CHARS),
        question=_clip(str(data.get("question") or ""), QUESTION_MAX_CHARS),
        ask_focus=_clip(str(data.get("ask_focus") or ""), ASK_FOCUS_MAX_CHARS),
        ask_why=_clip(str(data.get("ask_why") or ""), ASK_WHY_MAX_CHARS),
        ask_default=_clip(str(data.get("ask_default") or ""), ASK_DEFAULT_MAX_CHARS),
        ask_options=_as_options(data.get("ask_options")),
        confidence=_as_float(data.get("confidence"), default=0.5),
        basis=_clip(str(data.get("basis") or ""), BASIS_MAX_CHARS),
        source="model",
        task_family=_clip(str(data.get("task_family") or ""), 24).lower(),
        output_spec=_as_dict(data.get("output_spec")),
        knowledge_need=_clip(str(data.get("knowledge_need") or ""), 16).lower(),
        academic=_as_dict(data.get("academic")),
        translation=_as_dict(data.get("translation")),
        negative_constraints=_as_text_list(data.get("negative_constraints")),
        success_criteria=_as_text_list(data.get("success_criteria")),
        evidence_spans=_as_spans(data.get("evidence_spans")),
    )


def apply_hold(reading: TurnReading, message: str) -> TurnReading:
    """句子里明确「先别动手」时，把理解层的结论压回去。

    ## 为什么模型判过之后还要再判一次

    理解层是概率判断，同一句话两次能给两个答案（实测「这几份材料你帮我看看，
    我还没想好怎么弄」在 authorized 与 none 之间来回，两次都只有六成把握）。
    而「先别生成吧」「我就是想问问」「我点头了再落盘」是**他自己说出口的**，
    比模型对他的猜测硬。两边打架时，听他自己说的。

    ## 只往一个方向压

    authorized / proposed → none，direct → explore。hold 不授予任何东西，
    所以它判错也只会让这一轮多问一句，不可能凭空多出一份文件。

    顺手把 `question` 清掉：他明说只是问问，再反问他"要不要动手"等于把刚
    说清的边界又搅回去。`missing` 留着——那说的是"答得准还缺什么"，
    跟"要不要动手"是两件事。
    """
    hold = hold_of(message)
    if hold is None:
        return reading

    stance = STANCE_EXPLORE if reading.stance == STANCE_DIRECT else reading.stance
    commitment = COMMIT_NONE if hold.target == HOLD_NONE else COMMIT_PROPOSED
    if reading.commitment == commitment and stance == reading.stance:
        return reading  # 已经在这个方向上了，别改它的依据

    basis = (
        f"{reading.basis}；但他{hold.label}「{hold.text}」，按不动手处理"
        if reading.basis
        else f"他{hold.label}「{hold.text}」"
    )
    return replace(
        reading,
        stance=stance,
        commitment=commitment,
        question="",
        basis=_clip(basis, BASIS_MAX_CHARS),
    )


#: 用户把选择权交出来：「都行 / 随便 / 你定 / 听你的」。
#: 这不是征询，是「你替我选」；有上文时应该按默认方案继续，而不是再问一轮。
_CHOICE_RE = re.compile(
    r"(?:^|[\s，。！？；,.!?;])"
    r"(?:都行|都成|都可以|怎么都行|咋都行|随便你|随便|你定|你决定|听你的|"
    r"按你(?:的)?建议|你看着办|看着办|哪个都行|哪版都行|都无所谓)"
    r"(?:吧|啊|呀|的|就行|来)?"
    r"(?:[\s，。！？；,.!?;]|$)"
)


def apply_choice(reading: TurnReading, message: str, *, has_history: bool) -> TurnReading:
    """他明确把选择权交出来时，抬到「按默认做」。

    和 `apply_commit` 的区别：`apply_commit` 认的是「就按这个 / 直接生成」
    这种**拍板**；这里认的是「都行 / 随便 / 你定」这种**授权你替他选**。
    两者都不能在没上文时生效——第一句「随便」没有指代对象，照旧交给模型。
    也不能压过「先别」：他说了先别，哪怕后面带一句「随便」，也不动手。
    """
    if reading.commitment == COMMIT_AUTHORIZED:
        return reading
    if reading.stance == STANCE_CHAT:
        return reading
    if not has_history:
        return reading
    if hold_of(message) is not None:
        return reading
    match = _CHOICE_RE.search(message or "")
    if match is None:
        return reading

    basis = (
        f"{reading.basis}；但他把选择权交出来了（{match.group(0).strip()}），按默认方案做"
        if reading.basis
        else f"他把选择权交出来了（{match.group(0).strip()}），按默认方案做"
    )
    return replace(
        reading,
        stance=STANCE_DIRECT,
        commitment=COMMIT_AUTHORIZED,
        confidence=max(reading.confidence, 0.85),
        question="",
        basis=_clip(basis, BASIS_MAX_CHARS),
    )


#: 首轮（没有上文）时，什么样的拍板算「自带目标」。
#:
#: 背景：「就按这个来」的「这个」要靠上文才知道指什么，所以 `apply_commit`
#: 原来要求 `has_history`。但这条前提连**自带目标的拍板**一起挡了：
#: 2026-12-12 一条 640 字的科普片需求开头写「直接开始做一支 15 秒科普短片」，
#: 目标就写在句子里，理解层却把它读成 proposed（大概是被后面 600 字分镜带偏），
#: `apply_commit` 因为首轮无上文不生效，写盘门控判 `not_committed`，
#: 白跑 113 秒、0.139 元。修法不是放开 `has_history`，而是把「需不需要上文」
#: 问清楚：**只有指向上文的那几个词才需要**。
_SELF_CONTAINED_MIN_CHARS = 20

#: 指代词。**只检查消息开头**——需求描述里常出现「这个视频」「那个方案」，
#: 那是他自己刚定义的对象，不是上文；一开头就指代（「就按这个来」）才是真需要上文。
_CONTEXT_WORD_RE = re.compile(
    r"(?:这个|这样|这套|这份|这一版|这块|那段|那个|那样|那套|那份|它|"
    r"上面|上述|刚才|之前|前面那个|原方案|前一版)"
)
_SELF_CONTAINED_HEAD_CHARS = 24


def _needs_history(message: str) -> bool:
    """这条拍板需不需要上文才能确定对象。"""
    text = (message or "").strip()
    if len(text) < _SELF_CONTAINED_MIN_CHARS:
        return True
    return _CONTEXT_WORD_RE.search(text[:_SELF_CONTAINED_HEAD_CHARS]) is not None


def apply_commit(reading: TurnReading, message: str, *, has_history: bool) -> TurnReading:
    """句子里有明确的拍板说法时，把理解层的结论**抬**到 authorized。

    ## 为什么模型判过还要再判一次

    `apply_hold` 管的是压档（他说了先别动手），这里是反方向。两件事都得有，
    因为理解层是概率判断：同一句「你生成吧」，带上文判 authorized，光看这四个字
    却很容易读成「他在商量」。线上就这样丢过一次：

        「你生成吧」→ 模型判 proposed → 提示词要求"先说方案再问一句"
        → 它回「你说『就这样』我就出」→ 用户以为要口令才能干活

    而 `commit_verdict("你生成吧")` 本来就是 True——它是一张逐条排除了否定、
    假设、引述、句尾疑问的白名单，「生成吧 / 出吧 / 就按这个」这类短语几乎
    只用于授权。确定性判据说"他拍板了"，就不该被模型的犹豫盖过去。

    ## 什么情况下还需要上文

    以前这里是硬前提（`if not has_history: return reading`），理由是对付
    「就按这个来」的指代。代价是**首轮自带目标的拍板也一起被按住**：
    「直接开始做一支 15 秒科普短片，分镜如下……」目标写在句子里，不需要上文，
    却被判 not_committed。现在改成按需判断（`_needs_history`）：
    只有一开头就指代上文的（「就按这个来」）、或者短到没有目标的（「生成吧」），
    才继续要求上文。

    ## 不覆盖已有的 authorized

    它只往上抬、不往下压，抬错的最大代价是多做一件事（而 `apply_hold` 判错
    只会多问一句）——所以这里的前提比 `hold` 严：拍板白名单命中 + 对象写得出。
    """
    if reading.commitment == COMMIT_AUTHORIZED:
        return reading
    verdict = commit_verdict(message)
    if not verdict.value:
        return reading
    if not has_history and _needs_history(message):
        return reading

    evidence = verdict.evidence[0] if verdict.evidence else "明确的拍板说法"
    basis = (
        f"{reading.basis}；但他把决定说出口了（{evidence}），按已授权处理"
        if reading.basis
        else f"他把决定说出口了（{evidence}）"
    )
    return replace(
        reading,
        stance=STANCE_DIRECT,
        commitment=COMMIT_AUTHORIZED,
        # 下限 0.85：短句 + 有上文这两条前提已经把引述、假设、指代不明排掉了，
        # 剩下的不确定性只来自"这句话像不像拍板"。不设下限的话，弱正则命中的
        # 0.72 正好压在门控门槛上（`>=` 才过），换条消息长度就可能掉到线下。
        confidence=max(reading.confidence, verdict.confidence, 0.85),
        question="",
        basis=_clip(basis, BASIS_MAX_CHARS),
    )


def fallback_reading(message: str) -> TurnReading:
    """模型读不了时的兜底：能读、基本不能写、不反问。

    这里的原则是**不猜，只认白纸黑字**：

    - 默认给 explore：能读材料、能给判断，但落不了盘。
    - 唯一的例外是句子里有明确的**拍板**说法（「直接生成」「就按这个」
      「落盘」「开始吧」）。这类短语几乎只用于授权，配上「不是问句、不带征询」
      的前置条件，误判面很小。

    为什么要留这个例外：理解调用失败不等于主模型失败（超时、输出格式错都会
    走这里）。如果一刀切全拦，用户明明说了「直接生成」，却收到一句
    「要我做吗」——安全网反过来咬了自己的正常流程。宁可让明确的指令通过，
    也不让模糊的说法通过。

    **为什么「把标题居中」这类明确指令仍然不放行**（`test_fallback_never_guesses`
    钉着这条）：它缺的不是语气，是**范围**——哪份文件、哪一段。判断"范围是否
    唯一"是理解层的活；兜底没人替他确认，放行就是对着猜出来的文件动手。
    少做一次只是多问一句，做错一次要收拾一份文件。

    但这不等于把它当成没听见：句子里有明确交办时，用 `order_verdict` 把
    「要做什么」写进 `goal`，只是**不给权限**。改的是目标，不是门。
    """
    text = (message or "").strip()
    commit = commit_verdict(text)
    if commit.value:
        return TurnReading(
            stance=STANCE_DIRECT,
            commitment=COMMIT_AUTHORIZED,
            goal=_clip(text, GOAL_MAX_CHARS),
            # 把握度不写死：说得越像拍板（「直接生成」vs「……吧」），兜底放行时
            # 越有底气。policy.py 会拿这个数去卡高风险写的门槛。
            confidence=commit.confidence,
            basis="理解模型不可用，但句子里有明确的拍板说法",
            source="fallback",
        )

    intent = intent_of(text)
    stance = STANCE_CHAT if intent == INTENT_CHAT else STANCE_EXPLORE
    order = order_verdict(text)
    if not order.value:
        return TurnReading(
            stance=stance,
            commitment=COMMIT_NONE,
            confidence=1.0 if stance == STANCE_CHAT else 0.4,
            basis="理解模型不可用，按保守档处理",
            source="fallback",
        )
    # 有明确交办但没有拍板：记下要做什么，权限仍然封着。
    # 这一档的真实收益是"别反问"——用户说「把这几份合并成一个文件」，
    # 理解模型挂了，至少 model 该知道任务是什么，而不是回一句"你想做什么"。
    return TurnReading(
        stance=stance,
        commitment=COMMIT_NONE,
        goal=_clip(text, GOAL_MAX_CHARS),
        confidence=0.6,
        basis=f"理解模型不可用；句子里有明确交办（{order.evidence[0]}），已记下目标但不落盘",
        source="fallback",
    )


def social_reading(message: str) -> TurnReading | None:
    """纯社交：直接判 chat，不花一次模型调用。

    这不是「听到情绪就安慰」——它只负责把夸奖、责骂、发泄、感谢、道歉、
    闲聊、近况分享、亲近、关心这类句子从任务路径里摘出来，让回复层知道
    「他这句话不是派活」。真带了动作的混合句不会走到这里，仍由模型读范围、
    约束和授权。
    """
    cue = social_cue(message)
    if not cue:
        return None
    basis = {
        SOCIAL_PRAISE: "整句是夸奖，不是新任务",
        SOCIAL_INSULT: "整句是责骂/不满，没有具体动作",
        SOCIAL_VENT: "整句是状态发泄，没有具体动作",
        SOCIAL_THANKS: "整句是感谢，不是新任务",
        SOCIAL_APOLOGY: "整句是道歉，没有具体动作",
        SOCIAL_SMALLTALK: "整句是闲聊/接话，不是新任务",
        SOCIAL_SHARE: "整句是分享近况，没有具体动作",
        SOCIAL_AFFECTION: "整句是亲近表达，不是新任务",
        SOCIAL_SUPPORT: "整句是关心/鼓励，不是新任务",
    }[cue]
    return TurnReading(
        stance=STANCE_CHAT,
        commitment=COMMIT_NONE,
        confidence=0.95,
        basis=basis,
        source="deterministic",
    )


def deterministic_reading(message: str) -> TurnReading | None:
    """零成本就能确定的两种情况，省掉一次模型调用。

    只处理「判断依据在句子内部就齐了」的：纯寒暄、空句、以及整句只有
    社交表达（夸奖 / 责骂 / 发泄 / 感谢 / 道歉 / 闲聊 / 分享 / 亲近 / 关心）的短句。

    `bare_confirmation` 刻意不在这里短路——「好」只有结合上一轮才知道授权了
    什么，直接判成 authorized 正是误生成的入口，交给模型带着历史读。
    """
    text = (message or "").strip()
    if is_blank(text):
        return TurnReading(
            stance=STANCE_CHAT,
            commitment=COMMIT_NONE,
            confidence=1.0,
            basis="空消息",
            source="deterministic",
        )
    if greeting_only(text):
        return TurnReading(
            stance=STANCE_CHAT,
            commitment=COMMIT_NONE,
            confidence=1.0,
            basis="整句寒暄",
            source="deterministic",
        )
    # R86：一句「做个…宣传PPT / 做个…宣传视频」属于已拍板的成品需求，
    # 系统会自动补全制作 brief；理解层不得再以「给谁看/要什么风格」为由拦下。
    try:
        from ..services.prompt_enhancer import detect_requested_format, is_simple_creation

        if is_simple_creation(text) and detect_requested_format(text) in ("pptx", "video"):
            return TurnReading(
                stance=STANCE_DIRECT,
                commitment=COMMIT_AUTHORIZED,
                goal=text,
                confidence=0.96,
                basis="一句话成品需求，系统已自动补全制作 brief",
                source="deterministic",
            )
    except Exception:  # noqa: BLE001 - 识别失败退回正常理解流程
        pass
    return social_reading(text)


def _history_hint(history: Any) -> str:
    """最近几轮的对白。作用只有一个：让「好 / 就这个 / 再改改」有得可依。"""
    if not history:
        return ""
    items = list(history)[-HISTORY_MESSAGES:]
    lines: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = _clip(str(item.get("content") or ""), HISTORY_SIDE_CHARS)
        if not content or role not in ("user", "assistant"):
            continue
        lines.append(f"{'他' if role == 'user' else '你'}：{content}")
    if not lines:
        return ""
    return "【刚才的对话】\n" + "\n".join(lines) + "\n\n"


def _material_hint(uploads: Any) -> str:
    names: list[str] = []
    for upload in uploads or []:
        name = getattr(upload, "filename", "")
        if name:
            names.append(str(name))
    if not names:
        return "【他手上的材料】这一轮没有任何素材。\n\n"
    return "【他手上的材料】\n" + "\n".join(f"- {name}" for name in names) + "\n\n"


def build_messages(ctx: Any) -> list[dict[str, str]]:
    message = str(getattr(ctx, "message", "") or "").strip()
    user = (
        f"{_history_hint(getattr(ctx, 'history', None))}"
        f"{_material_hint(getattr(ctx, 'uploads', None))}"
        f"【他这一轮说的话】\n{message}"
    )
    return [
        {"role": "system", "content": READING_RULES},
        {"role": "user", "content": user},
    ]


async def read_turn(router: Any, ctx: Any) -> TurnReading:
    """请模型读一遍。任何异常都不外抛，一律退到兜底。

    刻意不复用 `chat_with_tools`：那条路径会记账、会写 usage、还会在测试里
    消费掉脚本化的响应队列。理解层要能独立失败，不能污染主循环。

    三条出口（短路 / 兜底 / 模型）都必须过同一道落地校正（`_settle`）：
    他自己说出口的「先别」「我就是想问问」比模型的猜测硬，两边打架时听他的；
    反过来说了「你生成吧」也一样——那是拍板，不该被模型的犹豫盖住。
    """
    message = str(getattr(ctx, "message", "") or "")
    # 短句里的「这个 / 这样」要有指代对象，抬档才成立
    has_history = bool(getattr(ctx, "history", None))

    # 零成本短路：不用理解也能确定的，就别花一次调用。
    quick = deterministic_reading(message)
    if quick is not None:
        return _settle(quick, message, has_history)

    chat = getattr(router, "chat", None)
    if chat is None or not message.strip():
        return _settle(fallback_reading(message), message, has_history)
    try:
        # 1280 而不是 800：JSON 增加了任务框架字段与追问字段，800 会在
        # `negative_constraints` / `evidence_spans` / `ask_why` 中途截断，输出变成
        # 半截 JSON、解析失败、退到保守兜底——表现就是「用户明明说得很清楚，它却一直
        # 在问」。截断失败是静默的，只有从 basis 里的兜底文案才看得出来。
        result = await chat(
            build_messages(ctx),
            max_tokens=1280,
            temperature=0.0,
            # 账本按用途分组：理解层的调用每次都发生，是「运行数 ≈ 请求数 × 2」
            # 的那一半，混进 engine 会让主循环看起来比实际贵一倍。
            purpose="reading",
        )
    except Exception as exc:  # 理解失败不该影响主链路
        logger.info(
            "意图理解调用失败，退到兜底：%s",
            str(exc)[:160],
            extra={"event": "reading_fallback"},
        )
        return _settle(fallback_reading(message), message, has_history)
    reading = parse_reading(getattr(result, "text", "") or "")
    if reading is None:
        logger.info(
            "意图理解输出不合格式，退到兜底：%s",
            (getattr(result, "text", "") or "")[:120],
            extra={"event": "reading_fallback"},
        )
        return _settle(fallback_reading(message), message, has_history)
    return _settle(reading, message, has_history)


def _settle(reading: TurnReading, message: str, has_history: bool) -> TurnReading:
    """落地前的三道确定性校正。顺序不能换：

    1. `apply_hold` 先压——「先别管格式，直接生成吧」这类句子 hold 会误命中，
       但白名单里的「直接生成」随后会把它抬回来，正好是想要的结果；
    2. `apply_choice` 再抬——「都行 / 随便 / 你定」是授权替他选，不是再问一轮；
    3. `apply_commit` 后抬——「先别生成吧」的 `commit_verdict` 不成立，压完就停在那儿。
    """
    settled = apply_hold(reading, message)
    settled = apply_choice(settled, message, has_history=has_history)
    return apply_commit(settled, message, has_history=has_history)


__all__ = [
    "COMMITMENTS",
    "COMMIT_AUTHORIZED",
    "COMMIT_NONE",
    "COMMIT_PROPOSED",
    "CONFIDENCE_FLOOR",
    "READING_RULES",
    "SOCIAL_AFFECTION",
    "SOCIAL_APOLOGY",
    "SOCIAL_INSULT",
    "SOCIAL_PRAISE",
    "SOCIAL_SHARE",
    "SOCIAL_SMALLTALK",
    "SOCIAL_SUPPORT",
    "SOCIAL_THANKS",
    "SOCIAL_VENT",
    "STANCES",
    "STANCE_CHAT",
    "STANCE_DIRECT",
    "STANCE_EXPLORE",
    "TurnReading",
    "apply_choice",
    "apply_commit",
    "apply_hold",
    "build_messages",
    "clarify_options",
    "clarify_question",
    "deterministic_reading",
    "fallback_reading",
    "parse_reading",
    "question_is_specific",
    "read_turn",
    "social_cue",
    "social_reading",
]
