---
name: remotion-audio
title: Remotion 音画
description: 成片绝不能无声：优先人声讲解（media.synthesize_voice + media.dub_video）或配乐，TSX 没音轨时系统会按风格自动合成原创配乐兜底。GIF 与 Lottie 都不可用，这里给能跑的替代写法。
triggers: [音频, 配乐, 背景音乐, 人声, 旁白, 讲解, 配音, 动图, gif, lottie, 音量]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 先看清本机的边界

| 想做的事 | 本机能做吗 | 怎么做 |
| --- | --- | --- |
| **人声讲解 / 旁白** | ✅ **能，不花钱** | 先调 `media.synthesize_voice` 拿 file，再走「合成 → 渲染 → `media.dub_video`」 |
| 背景音乐（垫音） | ✅ 默认自动合成，也可指定情绪 | `media.dub_video(..., music="极简 舒缓 科技")`；纯旁白传 `music="none"` |
| 外部 mp3 | 只有公网 URL 能行 | `files` 只传文本，本地 mp3 传不进去 |
| `@remotion/gif` 播 GIF | ❌ | 这个包没装，也不能装 |
| `@remotion/lottie` 播 Lottie | ❌ | 同上 |
| 用 CSS 做动效 | ✅ | 这是本机推荐做法 |

## 默认必须有声（R92 新规）

**成片绝不能静音。** 无声视频在预览器里观感很差，用户已明确否决。按题材二选一或叠加：

- 知识讲解 / 原理说明 / 宣传片 / 故事片 → **优先人声讲解**：先 `media.synthesize_voice` 合成旁白，再走下面「合成 → 渲染 → `media.dub_video`」三步；配乐垫底。
- 像素 / 动态图形 / 氛围片 / 短动画 → 至少要有配乐或节奏音效；可显式把配乐交给 `media.dub_video`。
- 忘了给音轨时的兜底：`media.render_video` / `media.create_video` 渲染完会探测音轨，没有就按风格词、题材文本与视觉特征即时合成原创配乐（连续参数生成，不套固定曲种表），并在返回 `audio` 字段说明。这是保险，不是偷懒理由。
- 只写了「配个乐」→ 配乐 + 字幕，不加人声。

## 声音参数由你定，不要拿去问用户

音量、淡出时长、垫音叠不叠、语速停顿——这些**不是你该向用户索取的输入**。

用户说的是「做个介绍光伏的片子，要讲解」，不是「给我一份混音参数表」。
让他去填「音量 0.3、最后 1.5 秒线性淡出」是把你的活推给他，他也不知道 0.3 算大还是算小。

按下面的默认值自己定，成片不对再调：

| 参数 | 默认 | 什么时候改 |
|---|---|---|
| 人声音色 | `female`（晓晓，偏暖自然）；男声用 `male`（云希） | 用户点名要男声/少女音；`male2` 云扬是新闻播报腔，只在正式播报时用 |
| 人声语速 | `rate=-1` 或 `0`（-2～0 最稳） | 用户明确要更快/更慢；不要用 +6 以上赶时长 |
| 人声微调 | `pitch=0` | 只有确实偏尖/偏沉时才 ±2 内微调 |
| 人声音量 | `dub_video` 的默认（人声自动压过垫音） | 用户说「人声太小/太吵」 |
| 垫音 | 有人声时 `dub_video` 按情绪即时合成极轻原创氛围（比人声低约 14 LU）；要纯人声传 `music="none"` | 用户明确要/不要背景音乐 |
| 淡出 | 跟着片子结尾收，不留硬切 | 用户提到「结尾太突然」 |

**「柔顺平滑」是默认目标，不是可选风格**：

- 按场景把文案拆成 5～9 句口语短句，句子之间留 0.3～0.5 秒气口，不要一句紧贴一句
- 文案里不写破折号、书名号、括号注释和生僻英文缩写——旧版本会被逐字念；现在会自动把常见符号转成停顿，但仍建议直接写口语
- 默认 `female` 晓晓或 `male` 云希，语速 -2～0；听感别扭就换音色或改文案，**不要回头让用户调参数**

## 用户要「有讲解」时：合成 → 渲染 → 混音，三步走

**先说一条踩过的坑**：`<Audio>` 在真实的多场景合成里**渲染成功、时长正常、画面正常，但 `ffprobe` 里一条 audio stream 都没有**。三种写法都试过——根级 `<Audio src="http://...">`、`<Sequence>` 包 `<Audio>`、`staticFile()` + `crossOrigin`——统一静默丢音轨，mp4 字节数三次一模一样。最小复现（纯色底 + 一条 Audio）却能出 aac，说明引擎没坏，是这条路在复杂工程里靠不住。**所以别把旁白交给 `<Audio>`**，按下面三步做。

### 第一步：合成旁白

按分镜拆成 3～5 句，每句 15～30 字（一句话读 3～5 秒，15 秒片刚好三四句）。

```
media.synthesize_voice(text="光伏板把阳光变成电，靠的是半导体里的电子被光撞出来。", voice="female")
→ { "ok": true, "file": "voice_xxx.wav", "seconds": 4.3, "voice": "zh-CN-XiaoxiaoNeural", "engine": "edge-tts" }
```

记下每条返回的 `file` 和 `seconds`，后面混音要用文件名。`voice` 可选 `female`（晓晓，默认，最自然）/ `male`（云希，男）/ `female2`（晓伊，少女）/ `male2`（云扬，播音）。文案里**不要写 Markdown、括号注释、emoji**，会被一个字一个字念出来。

引擎是 `edge-tts` 神经音色，比本机 SAPI 自然得多；在线失败时后端会连试 4 次，仍失败才退回 SAPI（返回 `engine: "sapi"`、`retryable: true`、`warning` 和带 ⚠ 的 `_summary`，音质明显更机械）——**遇到这种情况不要直接混音交付**：用完全相同的文案、voice、rate 立刻重试 `media.synthesize_voice`（通常重试一次就恢复神经音色，缓存不会保留 SAPI 结果）；连续重试仍失败才可在交付时说明。合成失败（`ok: false`）就告诉用户没有可用语音，不要假装加了人声。

### 第二步：渲染画面（字幕要卡死在两句之间）

字幕**放根级、按帧判断**，**不要塞进 `<Sequence>`** ——实测 Sequence 那层里 `absolute` + `bottom` 定位的字幕根本不显示，底下全空。

**每句字幕的结束时间必须等于下一句的开始时间**，不能多给余量：上一版写成 `start + seconds*30 + 24`，几句话的尾巴叠在一起，用户看到的是三四行字糊成一块。

```tsx
// file: Narrated.tsx
import React from 'react';
import { AbsoluteFill, useCurrentFrame } from 'remotion';

const FPS = 30;
const LINES = [
  { file: 'voice_a.wav', text: '光伏板把阳光变成电，靠的是半导体里的电子被光撞出来。', at: 0.6, seconds: 4.3 },
  { file: 'voice_b.wav', text: '电子被推着走，就有了电流。', at: 7.7, seconds: 2.4 },
];

export const Narrated: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill>
      {/* 画面：每个分镜的元素要和这一句说的是同一件事，见下文 */}
      {LINES.map((line, index) => {
        const start = Math.round(line.at * FPS);
        const next = LINES[index + 1];
        // 有下一句就交给下一句（不留余量），最后一句播完 12 帧收掉
        const end = next ? Math.round(next.at * FPS) : start + Math.round(line.seconds * FPS) + 12;
        if (frame < start || frame >= end) return null;
        return <Caption key={line.file} text={line.text} />;
      })}
    </AbsoluteFill>
  );
};
```

**字幕和旁白共用同一份 `LINES`**（同一句文案、同一个 `at`、同一个 `seconds`）——字幕和人声天然同步，也不会出现「有字幕没声音」。

### 画面必须跟这句话对得上

这是「效果不好」最常见的原因：字幕写着「光照进来」，画面只有一个空圆圈；旁白说「电子被推着走」，画面上什么都没动。观众会把画面和声音当成两条互不相干的线索。

每写一句旁白，先问自己「这句话里**能看见的那个东西**是什么」，再让那一帧出现它：

| 旁白说 | 画面得有 |
| --- | --- |
| 阳光照进来 | 光斑/光线从一侧打进来，亮度随句子爬升 |
| 电子被光撞出来 | 小圆点从板面弹出、向右飞 |
| 电子被推着走，有了电流 | 一条线上有一串点在流动，方向明确 |
| 这些电点亮了一座城 | 楼体逐格亮灯，光晕扩散 |

做法不用复杂：同一条 `LINES` 里给每句挂一个 `scene` 字段（`sun` / `spark` / `flow` / `city`），渲染时按当前帧属于哪一句来切场景。**别整片只放一个光晕圆圈**——那是占位图，不是画面。

### 第三步：混音，把旁白灌进成片

```
media.dub_video(
  clips=[{"file": "voice_a.wav", "at": 0.6}, {"file": "voice_b.wav", "at": 7.7}],
  video="E:/.../xxx.mp4",
  output_name="xxx_voiced.mp4",
)
→ { "ok": true, "path": "E:/.../xxx_voiced.mp4", "seconds": 18.4 }
```

要点：
- `at` 是这句人声的起点（秒），照分镜排；两句之间留 0.5 秒以上气口，别咬着说。
- 原片长不变（不带 `-shortest`），旁白比画面短也不会把片子截断。
- 混完**一定用 ffprobe 核一遍**有没有 `Audio: aac 48000 Hz`——这是唯一能证明「真有人声」的证据，别只看文件变大了就交付。
- 想加垫音就把 `bgm.wav` 也作为一条 clip 传进去（`at: 0`），人声那几条的音量工具会自动压。

## 多镜头切换：要「动感」就切镜头，别在一个画面里堆动画

一支片子只有一幕、元素在原地呼吸，看三秒就腻。真正让人觉得「高级」的是**镜头在换**——远景、特写、内部视角、结果镜头，四刀切完，信息密度立刻不一样。

### 时间轴：数组定切点，硬切

```tsx
const SHOTS = [0, 84, 168, 252];        // 四镜，各 2.8 秒（30fps）
const index = frame >= SHOTS[3] ? 3 : frame >= SHOTS[2] ? 2 : frame >= SHOTS[1] ? 1 : 0;
const local = frame - SHOTS[index];
```

**不要给镜头之间加淡入淡出**。硬切才像剪辑，交叉溶解像 PPT。切点只给 2～3 帧白闪（模拟曝光跳变）：

```tsx
const cutFlash = [82, 166, 250].reduce((acc, f) => {
  const d = Math.abs(frame - f);
  return Math.max(acc, d < 3 ? 0.7 * (1 - d / 3) : 0);
}, 0);
```

### 每个镜头内部要动，但不是元素乱动

两件事就够，参数照抄：

```tsx
// 1. 推镜：整镜从 1.0 推到 1.09，观众感觉摄影机在靠近
const push = interpolate(local, [0, 84], [1.0, 1.09]);

// 2. 手持抖动：两个不同频率的正弦，幅度 1～2px
const shake = (f: number) => ({
  transform: `translate(${Math.sin(f * 0.71) * 1.6}px, ${Math.cos(f * 0.93) * 1.2}px)`,
});
```

推镜套在镜头内容上，抖动套在整个舞台外层（`<AbsoluteFill style={shake(frame)}>`），两层分开，不要合并成一个 transform。

### 四镜的类型搭配（赛车片验证过）

| 镜 | 类型 | 画面该有什么 |
| --- | --- | --- |
| 01 | 远景 | 环境铺开：透视网格地面、起跑灯、主体剪影 |
| 02 | 大特写 | 一个细节占满画面：轮毂辐条旋转、火星飞溅 |
| 03 | 主观视角 | 第一人称看到的东西：挡风玻璃、速度线、仪表数字 |
| 04 | 结果 | 标志性画面：格旗地面、终点线、主体穿过、白闪收尾 |

这个「远→特→内→果」的顺序换题材也能用：新闻片换成「现场→人物→数据→反响」，产品片换成「场景→细节→使用→结果」。

### 角标和双语字幕

左上角常驻 `CUT 01 起跑` 这种镜头编号，观众知道自己在第几段。字幕中文 46px 粗体 + 英文 21px 灰色带字距（`letterSpacing: 4`），英文全大写更像片头字幕。

**注意字幕和图形别打架**：车身、仪表、转速条这些主视觉要留在字幕区（底部约 200px）之外，撞上了就把主视觉上移，别指望字幕自带阴影能压住。

### 声音：引擎声、环境声可以现合成

没有素材时用 `aevalsrc` 现算，比找素材快：

```
aevalsrc='0.30*sin(2*PI*(70+26*sin(2*PI*2.2*t))*t)+0.10*sin(2*PI*(140+52*sin(2*PI*2.2*t))*t)':d=12.4:s=48000
```

两条不同基频的正弦，频率带缓慢调制就是引擎声；再叠一层 `anoisesrc=color=pink` 低通 420Hz 当胎噪。最后 `afade=t=out` 收尾。

## 声音怎么选：先判断，再定参数（别套模板）

一个「低频 pad + 低通」套到所有片子上，得到的就是一片嗡嗡声。判断标准只有一条：

- **200Hz 以下持续不断的低频 = 闷**，观众说不出哪儿不对，只觉得廉价、压抑
- **高频空气 + 长留白 = 干净**，安静本身就是质感

### 判断顺序（每次照这个走，不要查表）

1. **画面自己能不能说清楚？** 能 → 也要有极轻配乐或环境声兜底，**不允许完全静音**
2. **有没有人声？** 有 → 人声是主体，垫底只负责填缝，不能抢字
3. **需不需要节奏？** 需要 → 环境声或鼓点，但必须有起伏、有收尾，不能通篇一个音
4. **观众在什么设备上看？** 手机外放 → 高频要够、低频要收；耳机 → 可以放空间感

### 起点值（不是定数，按片子调）

| 场景 | 总响度起点 | 频段倾向 |
| --- | --- | --- |
| 人声讲解 | -15 LUFS | 人声 200Hz~4kHz 为主，垫底压到比人声低 15dB 以上 |
| 纪实 / 新闻 | -28 ~ -32 LUFS | 400Hz 以下尽量切掉，只留空气层 |
| 动作 / 赛车 | -18 ~ -22 LUFS | 80~200Hz 给力量，2~6kHz 给锐度 |
| 科普 / 动画 | -20 ~ -24 LUFS | 中频干净 + 轻节奏 |

**这些数字是为了有个起点，不是规矩。** 片子短、画面密、平台响度卷，都往上抬；片子长、信息重、想压气场，就往下压。

### 新闻片的一次实测（可复用，但别当唯一解）

13.6 秒一支，落到 -30 LUFS：

```
anoisesrc=color=pink:duration=13.6:sample_rate=48000,
highpass=f=1500,lowpass=f=6500,volume=0.012,
afade=t=in:st=0:d=1.2,afade=t=out:st=11.9:d=1.7
```

切镜点落一声 1568Hz 正弦、0.8 秒衰减、音量 0.045——像翻页，不像背景音乐。

**成片必须可听见**：画面清楚的片子可以压低配乐，但不能一条音轨都没有；宁可轻，不可静音。

## 新闻纪实片：事实锁死，素材用真的

### 每一句字幕都得有出处，模型不许自己编

实测过一次：只给了版式和三个动作，它自己补了一句字幕「天亮之前，一万人走上街头」。那次游行是白天从布鲁克林大桥走到市政厅的，「天亮之前」纯属编造——但读起来完全像真的，交给不懂案情的人就会被信。

所以新闻类、事件类、数据类的片子：

- 字幕、数字、日期、时间、地名，全部来自调用方给的原文，或你能说清出处的公开报道
- 缺一句就空着，或者问；**不许用一句通顺的话把它填上**
- 不确定的数字宁可写「逾万」，也不写「10,000」

模型擅长的是版式和节奏，不是事实。这条不能越界。

### 真照片是效果提升最大的一步

同一套版式，纯 CSS 图形 和 照片打底，观感差一个量级。图形版像 PPT，照片版才像片子。

图片放进渲染器的 `public/`，JS 里直接 `staticFile('xxx.jpg')`。实测这条路是通的：不用转 base64，不用起本地服务，也不用把图内联进代码。

```tsx
import { Img, staticFile } from 'remotion';

<Img src={staticFile('r98c_platform_big.jpg')}
     style={{ position: 'absolute', left: 0, top: '50%', width: '100%',
              transform: `translateY(-50%) scale(${push})`,
              filter: 'saturate(0.62) brightness(0.56) contrast(1.12)' }} />
<AbsoluteFill style={{ background: 'linear-gradient(90deg, rgba(4,8,15,.95) 0%, rgba(4,8,15,.66) 34%, rgba(4,8,15,.34) 62%, rgba(4,8,15,.86) 100%)' }} />
<AbsoluteFill style={{ background: 'linear-gradient(180deg, rgba(4,8,15,.78) 0%, transparent 32%, transparent 56%, rgba(4,8,15,.94) 100%)' }} />
```

三个参数是好用的起点：`saturate(0.6)` 压掉彩色杂讯、`brightness(0.55~0.65)` 压到白字能读、双层渐变（左右一层 + 上下一条）让任何构图上的字幕都不糊。

推镜 `1.02 → 1.10`。照片完全静止会像幻灯片，光靠文字动不够。

### 图不够大，先在外面放大再锐化

667×500 的图直接铺 1920，会被浏览器放大成糊的。先用 ffmpeg 拉一遍再交给 CSS：

```
ffmpeg -i in.jpg -vf "scale=1920:-1:flags=lanczos,unsharp=5:5:0.9" -q:v 3 out.jpg
```

lanczos 比默认双线性锐得多，unsharp 补回放大丢的边。实测这一步之后，暗部的颗粒反而更像胶片。

### 别处的照片要挡住能认出来的东西

用了不是案发地的照片（地铁站、街景、大桥），画面里凡是能读出具体站名、店招的位置，加 `blur(1.5~2px)` 糊掉，或者在角上加「资料画面」。

踩过：Fulton Street 站的站牌在画面里清清楚楚，可那是 A/C 线，不是案发的 D 线——观众一查就是错信息。

### 不要碰的素材

- 受害者本人和家属的照片
- 未成年嫌疑人的任何影像
- 暴力过程、血迹、遗体
- 带通讯社水印的图（alamy / dreamstime / 视觉中国 这类）

用场景（站台、街道、桥、烛光）代替人。既安全，也比人脸更有余味。

### 照片和图形要配比，别一头沉

全照片是幻灯片，全图形是 PPT。实测有效的配比：

- 开场 1 镜用照片落地（时间、地点）
- 中间全用信息图形（大字、时间轴、数据、图标）
- 收尾 1 镜用照片托情绪

中间那几镜如果没有合适的真实照片，宁可做信息图形，**不要找一张不相关的图硬凑**。

### 声音轻，但不能没有

信息由字幕承载的新闻片也要有低存在感的声音层：切镜点落点音 + 极轻空气层或自动配乐兜底，不能整片静音。

**绝对不要铺满频段的底噪。** 220–2400Hz 的粉噪正好落在人耳最敏感的语音段，铺满整条片就是耳边一直「嘶」——实测被打回，原话是「太嘈杂了」。

## 音效处理已经内置，不用自己再调

`media.dub_video` 混完会自动做这些事，**不要再自己拼 ffmpeg 滤镜**：

- 人声轻润色：75Hz 以下切掉、240Hz 挖 1.5dB 去浑浊、2.4k/3.2k 轻提清晰度、6.5kHz 收 1.2dB 齿音，再做轻压缩
- 响度归一到 **-16 LUFS**（手机外放/短视频平台舒适区），转立体声并加限幅防爆音
- 默认按 `music` 情绪提示即时合成原创氛围铺底：调式、速度、和弦由 `video_audio.resolve_music_genes` 现场推导，不再写死 A 小调；R119 起 `dub_video` 自动走 `bed=True` 旁白铺底（无鼓点、调内协和 Pad + 稀疏柔和拨弦、协和混响，BGM 归一到 -30 LUFS，加淡入淡出后与人声混合），不会抢字也不会出现旧版随机变化音和生硬锯齿/方波；纯配乐兜底不用 `bed=True`，仍按题材特征生成完整编配
- 传 `music="none"` 就输出纯旁白不垫配乐——用户说「不要配乐 / 只要人声」时直接用，不用改代码。不要把 `bgm.wav` 再作为 clip 叠加，避免双层配乐发乱

默认 -16 LUFS 已经够用；想更响可以以后再抬到 -14 LUFS。不要再在回复里说「关不掉垫音」。

## 垫音：优先用 `dub_video` 的内置动态氛围

```
media.dub_video(
  clips=[{"file": "voice_a.wav", "at": 0.6}, ...],
  video="...",
  output_name="..._voiced.mp4",
  music="极简 舒缓 科技",   # 可留空；要纯旁白写 "none"
)
```

保持清透、留白、不抢人声。**注意**：如果额外把 `bgm.wav` 当 clip 传进去，就会和内联床叠成两层——多数情况下一层就够，先只用默认配乐，觉得太空再考虑手动加素材。

## 按内容配 BGM：用 media.add_bgm（可选加配 / 默认环节）

成片渲染完（以及需要时混完旁白）后，如果用户想要更完整的配乐，调 `media.add_bgm` 给视频铺一条合适的背景音乐。内置 6 条无版权曲库，按视频内容气质自动挑：

| mood | 气质 | 适合 |
| --- | --- | --- |
| `auto` | 按 context 自动挑 | **默认必须传 auto**；不确定时一律用它 |
| `warm` | 温暖治愈 | 情感故事、人物、生活、旅拍、毕业 |
| `tech` | 科技商务 | 产品、发布会、企业宣传、数据汇报 |
| `guofeng` | 国风雅韵 | 历史文化、古城、非遗、文旅 |
| `light` | 轻松明亮 | 美食、科普、教程、亲子、萌宠、vlog |
| `upbeat` | 活力动感 | 运动、赛事、招生、校园、快剪、活动预告 |
| `cinematic` | 纪录大片 | 纪录片、航拍、城市形象、宏大叙事、致敬回顾 |

```
media.add_bgm(video="成片.mp4", context="视频主题/内容气质/文案概要", mood="auto")
```

- **不要替用户猜 mood**：默认永远传 `mood="auto"`，只有用户原话明确说了配乐风格（如「配国风音乐」「轻快一点」「要动感」「治愈感」）时才传具体风格；不要因为片子是「宣传片 / 纪录片 / 科普片」就自行填 `cinematic`，否则所有视频会铺成同一条音乐。
- `context` 要写清具体主题和内容气质（如「老虎习性科普短片：轻松讲解动物知识」「洛阳历史文化与古城非遗文旅」），不要只写「宣传片」「视频」。
- 原片有人声时自动走侧链压缩（ducking），说话时压低、停顿时托起；原片无声时直接铺到合适响度。
- 视频流 `copy`，只重编音轨，产物是新 artifact，不改原片。
- 用户明确说「不要配乐 / 只要人声」时跳过；已由 `dub_video` 垫过氛围铺底又不想叠两层时，可先不调 `add_bgm`，或按用户口味替换。

## 有公网音频 URL 时

同样不要用 `<Audio>` 直接引——先把文件下到本地（或让用户给本地路径），再交给 `media.dub_video`。`<Audio>` 只在最小合成里偶尔成功，真实工程里不可信。

音量曲线这类细活现在归 `dub_video` 管，它内部用 `amix`（`normalize=0`）叠加，不会把每条输入按条数除一遍。

## 要「动图」效果就用 CSS

GIF 想要的那种「小元素循环摆动」，用 `Math.sin` 做周期运动，零依赖：

```tsx
// file: Float.tsx
import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';

export const Float: React.FC<{ children: React.ReactNode; amplitude?: number }> = ({
  children, amplitude = 8,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const offset = Math.sin((frame / fps) * Math.PI * 2) * amplitude;
  return <div style={{ transform: `translateY(${offset}px)` }}>{children}</div>;
};
```

要点：
- `Math.sin((frame / fps) * 2π)` 是「一秒一个周期」。想要 2 秒一个周期就乘 `π`。
- **不要用 CSS `@keyframes` 和 `animation`**：Remotion 逐帧截图，CSS 动画和截图时机不同步，出来的是随机帧。
- 旋转同理：`transform: rotate(${frame * 2}deg)`，一帧转 2 度，30fps 下 15 秒一圈。

## 没有素材时怎么让画面"有声音感"

配乐拿不到，就让画面本身有节奏：

- 每个节拍点让元素缩放一下：`scale = 1 + 0.04 * Math.exp(-((frame % 15) / 4))`
- 进度条随帧推进
- 切换场景时给一个 6 帧的亮度脉冲：`filter: brightness(1 + 0.3 * 衰减)`

比硬塞一个不存在的 mp3 靠谱。

## 明确不要做

- **依赖 `<Audio>` 凑音轨** —— 三种写法（根级、`Sequence` 包、`staticFile` + `crossOrigin`）在真实多场景合成里都静默丢音轨，渲染成功但 `ffprobe` 无 audio stream。旁白/垫音一律走「合成 → 渲染无声片 → `media.dub_video` 混音」；纯配乐的兜底交给系统渲染后的 `ensure_video_audio`，不要再写 `<Audio>`。
- **把字幕塞进 `<Sequence>`** —— 那层里 `absolute` 定位的字幕不显示，字幕要放根级按 `frame` 判断。
- `<Audio src="./xxx.mp3" />` —— 相对路径取不到东西，且 Audio 本身已弃用。
- `import { Gif } from '@remotion/gif'`、`import { Lottie } from '@remotion/lottie'` —— 包不存在，一定失败。
- `import { Video } from '@remotion/media'` 播本地视频 —— 同理，本地二进制传不进去；只有公网 URL 能用，且优先用 `remotion` 主包的 `OffthreadVideo`。
