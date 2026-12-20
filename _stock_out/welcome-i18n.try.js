/* 展示页中英切换（原生脚本，不依赖构建）。
 * 与 React 工作台共用 localStorage 的 `oa-lang` 键：在任一页面切换，另外的页面刷新后保持一致；
 * 同一浏览器里同时开着两个页面时也会通过 storage 事件即时同步。
 *
 * 做法同 shared/i18n/runtime.ts：保留中文原文，英文通过字典替换文本节点与可读属性，
 * MutationObserver 跟进页面脚本动态生成的节点（地图面板、任务卡弹窗、打字机等），
 * 切回中文时用缓存的中文原文恢复。
 */
(function () {
  'use strict';
  var STORAGE_KEY = 'oa-lang';
  var CJK = /[\u3400-\u9fff]/;

  var W = {
    // 导航
    '能做什么': 'What it does',
    '六步旅程': 'Six-step journey',
    '任务卡': 'Task cards',
    '设计取舍': 'Design choices',
    '运行实录': 'Live recording',
    '下载桌面版': 'Download desktop',
    '登录': 'Sign in',

    // 预加载器
    '秋季项目周报': 'Autumn project weekly',
    '预算分解表': 'Budget breakdown',
    '周会汇报': 'Weekly review deck',
    '周报定稿': 'Weekly report (final)',
    '已开启系统「减少动态效果」，进场动画已跳过': 'Reduced motion is on — intro animation skipped',

    // Hero
    'Office Agent · 住进你电脑里的办公小助手': 'Office Agent · The office assistant that lives on your computer',
    '说一句话，': 'Just say it,',
    '拿走': 'get',
    '一份成品文件': 'a finished file',
    '。': '.',
    '说一句话，拿走一份成品文件。': 'Say it once, take away a finished file.',
    '文档、表格、PPT、PDF、图片、视频、配音，都': 'Documents, spreadsheets, PPT, PDF, images, video and voiceovers — all ',
    '能生成': 'can be generated',
    '。它就在你自己的电脑上干活：翻文件、查资料、写内容、记下每一步，最后把能直接打开的真文件交到你手上。':
      '. It works right on your own computer: reads files, looks things up, writes content, logs every step, and hands you real files you can open right away.',
    '试一试这样说': 'Try asking',
    '试试这样说：把这份会议纪要整理成周报，附预算表和 PPT。':
      'Try asking: turn these meeting notes into a weekly report, with a budget sheet and slides.',
    '把这份会议纪要整理成周报，附预算表和 PPT': 'Turn these meeting notes into a weekly report with a budget sheet and slides',
    '这张会场照片里写了什么？主色是什么？': "What's written in this venue photo? What's its main color?",
    '把这段评审会录音转成文字，标出说话人': 'Transcribe this review meeting recording and label the speakers',
    '做一条 45 秒的科普短片：太阳为什么东升西落': 'Make a 45-second explainer video: why does the sun rise in the east and set in the west?',
    '登录并开始': 'Sign in & start',
    '下载 Windows 版': 'Download for Windows',
    '季度市场复盘.docx': 'Q3 Market Review.docx',
    '46 KB · 示例文档': '46 KB · Sample doc',
    '门店销售明细.xlsx': 'Store Sales Detail.xlsx',
    '132 KB · 示例表格': '132 KB · Sample sheet',
    '新品发布会提案.pptx': 'Product Launch Proposal.pptx',
    '3.4 MB · 18 页': '3.4 MB · 18 slides',
    '房屋租赁合同.pdf': 'Lease Agreement.pdf',
    '8 页 · 示例文档': '8 pages · Sample doc',
    '夏日海边旅拍.mp4': 'Summer Beach Clip.mp4',
    '新品海报主视觉.png': 'Launch Key Visual.png',
    '2400×3200 · 示例图片': '2400×3200 · Sample image',
    '产品介绍配音.mp3': 'Product Intro Voiceover.mp3',
    '1 分 12 秒 · 示例配音': '1:12 · Sample voiceover',
    '门店客流统计.csv': 'Store Foot Traffic.csv',
    '9,600 行 · 示例数据': '9,600 rows · Sample data',
    '在自己电脑上运行': 'Runs on your computer',
    '43 样本领': '43 skills',
    '3 个分工小助手': '3 specialist assistants',
    '能生成 Word · Excel · PPT · PDF · 图片 · 视频 · 配音':
      'Makes Word · Excel · PPT · PDF · images · video · voiceover',
    '不联网也能干活': 'Works offline too',

    // 01 能力版图
    '01 / 它能帮你做什么': '01 / What it can do',
    '五种本领，': 'Five capabilities,',
    '长在': 'built into',
    '同一张工作台': 'one shared workspace',
    '上': '',
    '它不只是一个会聊天的窗口。做文件、看素材、出视频、查资料、记花销，五件事都在同一个工作台里连成一条线——点一下任意一项，看看它能帮你做出什么。':
      'More than a chat window. Files, materials, video, research and costs all connect in one workspace — click any capability to see what it can make for you.',
    '只在这台电脑上运行': 'Runs only on this computer',
    'Office Agent 能力版图': 'Office Agent capability map',
    '交付文件': 'Deliver files',
    '7 种成品': '7 output types',
    '读懂素材': 'Understand materials',
    '图 · 文 · 录音 · 视频': 'Images · text · audio · video',
    '生成视频': 'Generate video',
    '45 秒成片': '45s video',
    '查资料': 'Research',
    '122 个专题': '122 topics',
    '花销账本': 'Cost ledger',
    '每笔都记下': 'Every run logged',
    '01 / 05 · 交付成品': '01 / 05 · Deliverables',
    '文档、表格、幻灯片、PDF、配图——交到你手上的，是能直接双击打开的真文件，不是一段要你复制粘贴的文字。成品按类型和对话分门别类放好，能看、能下载、能再改一版。':
      'Documents, spreadsheets, slides, PDFs, visuals — you get real files you can double-click open, not text to copy and paste. Outputs are filed by type and conversation, ready to view, download or revise.',
    '7 种': '7 types',
    '成品都能生成': 'Every output type',
    '4 种': '4 common',
    '常用办公文件一起交': 'Core office files together',
    '1 个': '1 place',
    '成品收纳柜': 'Organized cabinet',
    '收好的周报：秋季项目周报.docx · 38 KB': 'Weekly report: Autumn Project Weekly.docx · 38 KB',
    '算好的预算：预算分解表.xlsx · 21 KB': 'Budget sheet: Budget Breakdown.xlsx · 21 KB',
    '做好的汇报：周会汇报.pptx · 1.2 MB': 'Presentation: Weekly Review.pptx · 1.2 MB',
    '去工作台试试': 'Try the workspace',
    '* 页面里的数字与条目来自项目演示记录，仅作展示。':
      '* Numbers and items on this page come from demo records and are for illustration only.',
    '02 / 05 · 看懂素材': '02 / 05 · Understand materials',
    '把一段录音、一张图、一份长文档直接交给它：看图能说出尺寸和主色、认出画面里的字；听录音能转成文字；读文档能挑出关键段落。图片、文字、录音、视频，直接丢给它就行。':
      'Hand it an audio clip, an image or a long document: it tells image size and dominant color, reads text in the picture, transcribes audio and pulls key passages from documents. Images, text, audio, video — just drop them in.',
    '单份文档最大': 'Max per document',
    '单个音视频最大': 'Max per media file',
    '看一张图：1920×1080 · 主色深夜蓝 · 认出 14 处文字': 'Image: 1920×1080 · midnight blue · 14 text regions found',
    '听一段录音：3 分 41 秒 → 转出 1,240 字 · 分出 2 位说话人':
      'Audio: 3:41 → 1,240 characters · 2 speakers identified',
    '读一份文档：挑出 6 个重点章节 · 共 12,800 字': 'Document: 6 key chapters · 12,800 characters',
    '03 / 05 · 生成视频': '03 / 05 · Generate video',
    '从一句选题开始：写脚本、分好镜头、合成画面、加上字幕和配音，头尾多余的静音自动剪掉，最后在本机做成成片。一条 45 秒的科普短片，从想法直接变成文件。':
      'Start from a single idea: script, shots, visuals, subtitles and voiceover — trim excess silence and render on your computer. A 45-second explainer goes from idea to real file.',
    '45 秒': '45 s',
    '示例成片时长': 'Sample length',
    '高清画质': 'HD quality',
    '6 步': '6 steps',
    '从脚本到成片': 'Script to final cut',
    '示例成片《太阳为什么东升西落》· 45 秒 · 1080p': 'Sample video “Why Does the Sun Rise in the East?” · 45s · 1080p',
    '先写脚本，再拆成 12 个镜头，逐帧合成画面': 'Script first, split into 12 shots, rendered frame by frame',
    '配上 14 条字幕和旁白，在电脑上做成成片': '14 subtitles and narration, rendered on your computer',
    '04 / 05 · 查资料': '04 / 05 · Research',
    '122 个专题、370 个章节、125 份资料，分成 10 个大类放好。搜一个词，直接给你原文里的那一段，不是一堆看不过来的链接；出处和能下载的资料清单，一并附上。':
      '122 topics, 370 chapters and 125 resources in 10 categories. Search a term and get the exact passage from the source, not a pile of links — with citations and a downloadable resource list.',
    '122 个': '122',
    '知识专题': 'knowledge topics',
    '370 个': '370',
    '章节': 'chapters',
    '125 份': '125',
    '可下载资料': 'downloadable files',
    '搜一搜：公文格式': 'Search: official document format',
    '找到：第 4 个专题 · 第 2 章「版式与字体」': 'Found: topic 4 · chapter 2 “Layout & Fonts”',
    '附上 3 条出处 · 可下载的资料清单也一起给出': '3 citations · downloadable resource list included',
    '05 / 05 · 查花销': '05 / 05 · Cost ledger',
    '每干一件事都留一张小票：用了多久、重复的内容省下多少、花了多少钱。近 30 天的账目摊开给你看，快了多少、钱花在哪，一眼就明白。':
      'Every task leaves a receipt: how long it took, how much deduplication saved and what it cost. See the last 30 days at a glance — where time and money went.',
    '703 次': '703 runs',
    '近 30 天做的事': 'Runs in last 30 days',
    '重复内容省下的比例': 'Saved by deduplication',
    '近 30 天一共花的': 'Spent in last 30 days',
    '近 30 天一共做了 703 次 · 平均每次 21.4 秒': '703 runs in the last 30 days · 21.4 s average',
    '重复的内容省下 92.3% · 不用重复算': '92.3% saved by deduplication · no recomputation',
    '30 天合计只花 ¥5.99 · 每一笔都查得到': 'Only ¥5.99 in 30 days · every entry traceable',
    '个': '',
    '类': '',

    // 统计条
    '43 样本领，样样能干': '43 skills, all ready to work',
    '写文档 · 做表格 · 查资料 · 剪音视频': 'Write docs · Build sheets · Research · Edit media',
    '每做一步都留下记录': 'Every step is logged',
    '文档 · 表格 · 幻灯片 · PDF': 'Docs · Sheets · Slides · PDF',
    '图片 · 视频 · 配音': 'Images · Video · Voiceover',
    '122 个知识专题，随时能查': '122 knowledge topics, ready to search',
    '370 个章节 · 125 份资料': '370 chapters · 125 resources',
    '分成 10 个大类放好': 'Organized into 10 categories',
    '重复的话，不用重复算': 'Repeated asks are never recomputed',
    '近 30 天做了 703 次 · 平均 21.4 秒一次': '703 runs in 30 days · 21.4 s average',
    '一共只花了 ¥5.99': 'Only ¥5.99 total',

    // 02 六步旅程
    '02 / 跟着走一遍': '02 / Walk through',
    '一句话下去，': 'One sentence in,',
    '六步': 'six steps',
    '走完': 'to done',
    '从听懂到交付，每一步都摊开给你看。下面以同一句话为例——「把这份会议纪要整理成周报，附预算表和汇报 PPT」——跟着小路慢慢走，看它怎么把事办完。':
      'From understanding to delivery, every step is laid out for you. Using the same sentence — “turn these meeting notes into a weekly report, with a budget sheet and slides” — follow the trail and see how it finishes the job.',
    '起点': 'Start',
    '听明白': 'Understand',
    '把一句话拆成四件东西': 'One sentence becomes four files',
    '一句话变成四样东西': 'One sentence becomes four files',
    '一句模糊的话，被它拆成周报、预算表、汇报 PPT 和定稿 PDF 四样成品。':
      'A vague sentence becomes four deliverables: a weekly report, a budget sheet, a slide deck and a final PDF.',
    '它记下的目标': 'Goal captured',
    '周报＋预算表＋汇报＋定稿': 'Report + budget + slides + final PDF',
    '排好计划': 'Plan',
    '先做什么、后做什么': 'What comes first, what comes next',
    '大任务拆成 6 件能打勾的小事，每件都写清“做成什么样才算完”。':
      'The big task is split into 6 checkable steps, each with a clear definition of done.',
    '它排好的计划': 'Plan prepared',
    '6 小步 · 预计 21 秒做完': '6 steps · about 21 s',
    '找材料': 'Gather',
    '读你给的文件，也查资料库': 'Reads your files and the knowledge base',
    '读会议纪要，挑出 4 条决议、9 个关键数字；拿不准的去资料库查，并标出处。':
      'Reads the notes and pulls 4 decisions and 9 key numbers; anything uncertain is checked against the library with sources.',
    '它找到的材料': 'Sources gathered',
    '4 条决议 · 9 个数字 · 2 处依据': '4 decisions · 9 figures · 2 sources',
    '动手做': 'Build',
    '该用哪样本领就派哪样': 'Picks the right skill for each job',
    '写文档、算表格、做幻灯片、导出 PDF；忙不过来就叫上 3 个分工小助手。':
      'Writes docs, calculates sheets, builds slides, exports PDFs — and calls in 3 specialist assistants when needed.',
    '它用到的本领': 'Skills used',
    '自己先检查': 'Self-check',
    '交给你之前先过一遍': 'Reviews before handing it over',
    '数字算错、表格对不平、页数不对，就退回去改，改好了再交。':
      'Wrong numbers, unbalanced sheets or wrong page counts are sent back to fix before delivery.',
    '它检查的结果': 'Check results',
    '预算对得上 · 页数 10/10': 'Budget balanced · 10/10 pages',
    '交到你手上': 'Deliver',
    '真文件放好，随时能拿': 'Real files filed and ready',
    '四份成品按类放好，能看、能下载、能再改；花了多少也记在账本里。':
      'All four files are filed by type — view, download or revise; the cost is logged too.',
    '它交出的成品': 'Delivered files',
    '周报 · 预算表 · 汇报 · 定稿 PDF': 'Report · budget · slides · final PDF',
    '开始走一遍': 'Start walkthrough',
    '点一下按钮，跟着小助手从起点走到终点；走完它会自己回到起点。':
      'Click the button and follow the assistant from start to finish — it walks back on its own.',
    '已开启系统「减少动态效果」，六个步骤直接全部展开给你看。':
      'Reduced motion is on — all six steps are shown expanded.',
    '再看一遍': 'Watch again',
    '正在走…': 'Walking…',
    '正在返回…': 'Returning…',
    '再走一遍': 'Walk again',
    '往右走 →': ' go right →',
    '往下走 ↓': ' go down ↓',
    '小助手从起点出发了，跟着它': 'The assistant set off from the start — follow it',
    '六步走完啦，小助手正在自己走回起点…': 'All six steps done — the assistant is walking back to the start…',
    '小助手已经走完六步，自己回到了起点。想再看一遍，点「再走一遍」；也可以自己点任意一步查看内容。':
      'All six steps are done and the assistant is back at the start. Click “Walk again” to replay, or click any step to inspect it.',
    '窗口变了大小，小路重新铺好了。点「开始走一遍」再走一次。':
      'The window resized and the trail was rebuilt. Click “Start walkthrough” to go again.',
    '已归位': 'Snapped back',
    '移动端为横向滑动浏览，左右滑一滑': 'On mobile, swipe horizontally to browse',
    '已重新洗牌': 'Shuffled',
    '已恢复初始排布': 'Original layout restored',

    // 03 任务卡
    '03 / 点开看效果': '03 / Click to preview',
    '八张任务卡，': 'Eight task cards,',
    '把效果': 'see the results',
    '拿在手里': 'in your hands',
    '看': 'for real',
    '不讲功能清单，只放八句你真会说的话。点一下任意一张卡，直接看它做出来的东西；也可以按住拖动、甩开、放下，或者点「洗牌」重新排布。':
      'No feature list — just eight things you would actually say. Click any card to see the result, drag and toss cards around, or hit Shuffle to rearrange.',
    '八张任务卡：点一下看效果，可按住拖动，或使用下方按钮洗牌与复位':
      'Eight task cards: click to preview, drag to move, or use the buttons below to shuffle and reset',
    '任务卡 01，交付四件套：一句“把这份会议纪要整理成周报，附预算表和汇报 PPT”，同一次交出四份文件。点开看真实录屏':
      'Task card 01, four-file bundle: “turn these meeting notes into a weekly report, with a budget sheet and slides” delivers four files at once. Click to watch the real run.',
    '任务卡 02，读懂图片：一句“这张会场照片里写了什么？主色是什么？”，读出画面文字、尺寸与主色。点开看效果':
      'Task card 02, read an image: “what’s written in this venue photo? What’s its main color?” reads text, size and dominant color. Click to preview.',
    '任务卡 03，录音转文字：点开直接试用，录一段话或选一个音频文件，本机转成文字。':
      'Task card 03, audio to text: open to try it right away — record a sentence or pick an audio file, and it transcribes on this computer.',
    '任务卡 04，生成视频：一句“做一条 45 秒的科普短片，太阳为什么东升西落”，从脚本到成片。点开直接播放成片':
      'Task card 04, generate video: “make a 45-second explainer on why the sun rises in the east” goes from script to final cut. Click to play.',
    '任务卡 05，查资料：一句“公文格式里，正文一般用什么字体？”，回答带原文出处和来源。点开看真实录屏':
      'Task card 05, research: “which font is typically used for body text in official documents?” answers with citations. Click to watch the real run.',
    '任务卡 06，找资料：一句“搜公文格式，把能下载的资料列个清单”，125 份资料可下载。点开看效果':
      'Task card 06, find resources: “search official document format and list downloadable files” finds 125 files. Click to preview.',
    '任务卡 07，查花销：一句“这 30 天花了多少？重复的内容省了多少？”，账本给出 703 次任务与省下的 92.3%。点开看真实录屏':
      'Task card 07, cost ledger: “how much was spent in 30 days and how much did deduplication save?” shows 703 runs and 92.3% saved. Click to watch the real run.',
    '任务卡 08，装到桌面：一句“把 Office Agent 装到我自己的 Windows 上”，v0.3.0 安装包 178 MB。点开看安装效果':
      'Task card 08, install desktop: “install Office Agent on my Windows PC” — v0.3.0 installer, 178 MB. Click to preview.',
    '交付四件套': 'Four-file bundle',
    '“把这份会议纪要整理成周报，附预算表和汇报 PPT。”':
      '“Turn these meeting notes into a weekly report, with a budget sheet and slides.”',
    '4 份': '4 files',
    '文件 · 同一句话': 'files · one sentence',
    '一次交齐': 'All at once',
    '看懂图片': 'Read an image',
    '“这张会场照片里写了什么？主色是什么？”':
      '“What’s written in this venue photo? What’s its main color?”',
    '14 处': '14 spots',
    '画面文字 · 主色 + 尺寸': 'Text · dominant color + size',
    '看图': 'Look',
    '录音转文字': 'Transcribe audio',
    '“把这段录音转成文字。”': '“Turn this recording into text.”',
    '点开就试': 'Try it live',
    '录一段或选音频文件': 'Record or pick an audio file',
    '在线试用': 'Live try-out',
    '听写': 'Dictate',
    '“做一条 45 秒的科普短片：太阳为什么东升西落。”':
      '“Make a 45-second explainer: why does the sun rise in the east and set in the west?”',
    '1080p 高清 · 带字幕 · 有配音': '1080p HD · Subtitled · Voiceover',
    '视频': 'Video',
    '“公文格式里，正文一般用什么字体？”':
      '“Which font is typically used for body text in official documents?”',
    '有出处': 'Cited',
    '答案从原文里找，附上来源': 'Answers from the source, with citations',
    '找现成资料': 'Find resources',
    '找资料': 'Find resources',
    '“搜「公文格式」，把能下载的资料列个清单。”':
      '“Search ‘official document format’ and list the downloadable files.”',
    '125 份': '125 files',
    '资料 · 分成 10 个大类': 'files · 10 categories',
    '查花销账本': 'Check cost ledger',
    '“这 30 天花了多少？重复的内容省了多少？”':
      '“How much was spent in 30 days? How much did deduplication save?”',
    '30 天 · 省下 92.3%': '30 days · 92.3% saved',
    '账本': 'Ledger',
    '装到桌面': 'Install desktop',
    '“把 Office Agent 装到我自己的 Windows 上。”':
      '“Install Office Agent on my own Windows PC.”',
    '一键安装 · v0.3.0': 'One-click install · v0.3.0',
    '桌面版': 'Desktop',
    '洗牌重排': 'Shuffle',
    '复位': 'Reset',
    '点一下卡片看效果 · 按住拖动 · 松手回正 · 双击归位':
      'Click to preview · drag to move · release to snap · double-click to reset',
    '说一句': 'Say it',
    '就交付': 'Delivered',
    '在自己电脑上跑': 'Runs on your PC',
    '交真文件': 'Real files',
    '每步有记录': 'Every step logged',
    '把重复交给它': 'Leave repetitive work to it',
    '把创造留给你': 'Keep the creative for you',
    '只在自己电脑里运行': 'Runs only on your computer',
    '每步都有记录': 'Every step logged',

    // 04 设计取舍
    '04 / 它为什么这样设计': '04 / Why it’s designed this way',
    '三件小事，': 'Three small things',
    '说清它的': 'that explain its',
    '取舍': 'trade-offs',
    '一个装在你自己电脑上的办公助手，最该看重什么？下面是 Office Agent 的三个回答。':
      'What matters most in an office assistant that lives on your computer? Here are Office Agent’s three answers.',
    '先照顾你的电脑': 'Your computer comes first',
    '它住的地方，就是你自己的电脑：你的文件、做出来的成品、每一次的花费记录，都只存在这台电脑的硬盘上。把要用的模型填好之后，断了网也能照常干活。':
      'It lives right on your computer: your files, outputs and cost records stay on this computer’s drive. Once a model is configured, it keeps working offline too.',
    '直接交成品文件': 'Real files, delivered',
    '不是让你从聊天框里复制粘贴，而是把做好的文件直接交给你：Word、Excel、PPT、PDF、视频都有，按类型和对话分门别类放好，点开就能用、能改、能转发。':
      'No copy-pasting from a chat box — you get finished files: Word, Excel, PPT, PDF and video, filed by type and conversation, ready to open, edit or share.',
    '每件事都有记录': 'Every action is logged',
    '每做一步都留下记录，花了多少钱也记在账本上：近 30 天做了 703 次，重复的内容省下了 92.3% 的计算。快了多少、钱花在哪，一眼就能看明白。':
      'Every step is logged and every cost recorded: 703 runs in 30 days, with 92.3% saved by deduplication. See how fast it is and where the money goes at a glance.',
    '只装在自己电脑上': 'Installed only on your computer',
    '文件和成品只留在本机硬盘': 'Files and outputs stay on your local drive',
    '登录后才开工': 'Sign in to start',
    '先登录再使用，每个人的对话互不打扰': 'Sign in first — everyone’s chats stay separate',
    '每一步都记下来': 'Every step is recorded',
    '每次动手干活都留一条记录': 'Every task leaves an audit trail',
    '一键装到桌面': 'One-click desktop install',
    'Windows 版 · v0.3.0 · 178 MB': 'Windows · v0.3.0 · 178 MB',

    // 05 真实运行实录
    '05 / 真实运行实录': '05 / Real run recording',
    '不只听它说，': 'Don’t just hear it —',
    '看它': 'watch it',
    '真正跑起来': 'actually run',
    '这不是特效动画，而是 Office Agent 在电脑上真实运行时的录屏：从输入一句自己的想法，到它理解、分步执行、生成成品 Word 文档，全程实录、没有剪辑。':
      'Not a motion graphic — real screen recording of Office Agent running on a computer: from typing an idea, through understanding and step-by-step execution, to a finished Word document, uncut.',
    'Office Agent v0.3.0 · 从输入到成品 · 真实运行录屏':
      'Office Agent v0.3.0 · From prompt to file · Real run recording',
    '真实录屏 · 不是动画演示': 'Real recording · Not an animation',
    '从一句想法，到成品交到手里': 'From an idea to a finished file in hand',
    '00:24 实录 · 输入到生成全程 · 本地运行 · 静音循环播放':
      '00:24 recording · Prompt to output · Runs locally · Muted loop',
    '输入自己的想法': 'Type your idea',
    '实时看到每一步': 'Watch every step live',
    '自动生成 Word 成品': 'Generates a Word file automatically',
    '文件自动收好': 'Files filed automatically',
    'Office Agent 从输入想法到成品交付的真实运行录屏':
      'Real screen recording of Office Agent going from prompt to delivered file',
    '播放运行录屏': 'Play run recording',

    // CTA / 页脚
    '登录后在浏览器里直接用，或者把桌面版装到自己的 Windows 电脑上——你的数据和成品，都留在你的电脑里。还没有账号的，可以在登录页直接注册。':
      'Use it right in the browser after signing in, or install the desktop app on your Windows PC — your data and files stay on your computer. New here? Create an account on the sign-in page.',
    'Office Agent v0.3.0 · Windows 版 · 178 MB 安装包 · 下载断了还能接着下':
      'Office Agent v0.3.0 · Windows · 178 MB installer · Resumes interrupted downloads',
    '© 2026 Office Agent · 产品展示页 · 页面里的数字来自演示记录，仅作展示':
      '© 2026 Office Agent · Product overview · Numbers come from demo records and are for illustration only',
    '重播进场': 'Replay intro',
    '任务卡 · 示例效果': 'Task card · Sample result',
    '看效果': 'Preview',
    '关闭演示': 'Close demo',
    '主导航': 'Main navigation',
    'Office Agent 首页': 'Office Agent home',

    // 弹窗动态内容
    '视频资源尚未嵌入': 'Video not embedded yet',
    '01 / 真实录屏 · 同一句话交四样': '01 / Real recording · One sentence, four files',
    '真实录屏：同一句话做出来的文件，都会收在「产物与回收」文件柜里，能打开看、能下载、能再改一版。':
      'Real recording: files made from one sentence are collected in Artifacts — view, download or revise them.',
    '02 / 示例演示 · 看懂一张海报': '02 / Sample demo · Read a poster',
    '示例演示：画面里的框选位置是示意。真实使用时会把原图上的字逐个框出来，并告诉你画面尺寸和主色。':
      'Sample demo: boxes are illustrative. In real use it outlines each text block and reports image size and dominant color.',
    '秋季新品发布会': 'Autumn Product Launch',
    '10 月 18 日 14:00': 'Oct 18, 14:00',
    '国际会议中心 · 3 号厅': 'International Convention Center · Hall 3',
    '主办：市场部': 'Host: Marketing',
    '它读出来的内容': 'What it read',
    '标题': 'Title',
    '时间': 'Time',
    '地点': 'Venue',
    '主办': 'Host',
    '画面尺寸 1080 × 1350': 'Image size 1080 × 1350',
    '共认出 14 处文字': '14 text regions found',
    '深夜蓝 · 主色': 'Midnight blue · Dominant',
    '暖金': 'Warm gold',
    '米白': 'Off-white',
    '03 / 示例演示 · 录音转文字': '03 / Sample demo · Audio to text',
    '03 / 在线试用 · 录音转文字': '03 / Live try-out · Audio to text',
    '在线试用：直接调用本机的语音转写接口（faster-whisper）。录音只在本机内存里过一遍，不落盘、不上云；关掉弹窗录音就停。':
      'Live try-out: calls this computer’s local speech-to-text endpoint (faster-whisper). Audio passes through memory only — never saved to disk or uploaded; closing the dialog stops recording.',
    '点一下麦克风，说句话试试': 'Tap the mic and say a sentence',
    '录完自动转成文字 · 最长 60 秒 · 音频只在本机内存里转写，不落盘、不上云':
      'Transcribes automatically when you stop · up to 60 s · audio stays in local memory, never saved or uploaded',
    '正在打开麦克风…': 'Opening the microphone…',
    '浏览器会问你要不要允许使用麦克风': 'Your browser will ask for microphone permission',
    '正在听… 说完点一下停止': 'Listening… tap again to stop',
    '音频只在本机处理 · 关掉弹窗或满 60 秒会自动停止': 'Processed on this computer only · stops when you close the dialog or at 60 s',
    '正在本机转写，稍等几秒…': 'Transcribing on this computer — a few seconds…',
    'faster-whisper · 音频不落盘、不上云': 'faster-whisper · audio never saved or uploaded',
    '转写完成，换一段再试试': 'Done — record another one to try again',
    '结果来自本机 faster-whisper 真实转写 · 音频不落盘、不上云': 'Real transcription from local faster-whisper · audio never saved or uploaded',
    '开始录音': 'Start recording',
    '停止并转写': 'Stop & transcribe',
    '正在转写': 'Transcribing',
    '没有麦克风，或手边有音频文件？': 'No mic, or have an audio file handy?',
    '选一个音频文件转写': 'Pick an audio file to transcribe',
    '转写结果': 'Transcript',
    '复制': 'Copy',
    '已复制': 'Copied',
    '这是独立预览文件': 'This is a standalone preview file',
    '录音和转写要调用本机服务。点下面的按钮，在服务页面里打开这个预览（同一份文件、同一份代码，无需改动任何源码）就能直接试用。':
      'Recording and transcription call the local service. Open this preview from the service page below — same file, same code, no source changes — and try it right away.',
    '打开可试用版预览 →': 'Open the try-out preview →',
    '示例演示：文字和说话人是示例内容。真实使用时会把整段录音逐字写出来，并标清每句话是谁说的、从第几秒开始。':
      'Sample demo: text and speakers are illustrative. In real use it transcribes the full audio word by word with speaker and start time.',
    '主持人': 'Host',
    '设计组': 'Design',
    '采购组': 'Procurement',
    '大家好，我们开始今天的评审会。先请设计组说一下方案进展。':
      'Hello everyone, let’s start today’s review. Design team, please share your progress first.',
    '主视觉已经定稿，海报和展板下周一可以交付。':
      'The key visual is final. Posters and boards can be delivered next Monday.',
    '预算这边呢？物料费用有没有超？': 'What about the budget? Are material costs over?',
    '目前比原计划省了 12%，明细我整理成表格发群里。':
      'We are 12% under the original plan — I’ll send the details as a spreadsheet.',
    '已转出 1,240 字': '1,240 characters transcribed',
    '认出 3 位说话人': '3 speakers identified',
    '自动加了标点': 'Punctuation added automatically',
    '04 / 真实成片 · 可以直接播放': '04 / Real video · Ready to play',
    '这是真实做出来的成片：《太阳为什么东升西落》· 45 秒 · 1080p 高清 · 自带字幕和配音，可以完整播放看完。':
      'A real rendered video: “Why Does the Sun Rise in the East?” · 45 s · 1080p HD · subtitles and voiceover included.',
    '05 / 真实录屏 · 查资料': '05 / Real recording · Research',
    '“公文格式里，正文一般用什么字体？”':
      '“Which font is typically used for body text in official documents?”',
    '真实录屏：搜一个词，直接定位到原文里的那一段，出处和能下载的资料清单一并给出，不用在链接堆里翻。':
      'Real recording: search a term and jump straight to the source passage, with citations and a downloadable list — no digging through links.',
    '06 / 示例演示 · 找资料': '06 / Sample demo · Find resources',
    '“搜「公文格式」，把能下载的资料列个清单。”':
      '“Search ‘official document format’ and list the downloadable files.”',
    '党政机关公文格式国家标准.pdf': 'National Standard for Official Documents.pdf',
    '2.4 MB · 规范原文': '2.4 MB · Official standard',
    '公文写作常用词汇手册.docx': 'Official Writing Vocabulary Handbook.docx',
    '860 KB · 写作参考': '860 KB · Writing reference',
    '通知通报模板合集.docx': 'Notice & Bulletin Templates.docx',
    '1.1 MB · 10 套模板': '1.1 MB · 10 templates',
    '年度总结汇报模板.pptx': 'Annual Review Deck Template.pptx',
    '3.8 MB · 24 页': '3.8 MB · 24 slides',
    '会议纪要登记表.xlsx': 'Meeting Notes Register.xlsx',
    '96 KB · 可直接填写': '96 KB · Ready to fill',
    '档案归档规范汇编.pdf': 'Archiving Standards Collection.pdf',
    '1.6 MB · 含目录': '1.6 MB · With TOC',
    '搜「公文格式」· 找到 125 份能下载的资料': 'Search “official document format” · 125 downloadable files found',
    '先给你看前 6 份（示例）': 'Showing the first 6 (sample)',
    '全部 125': 'All 125',
    '文档 42': 'Docs 42',
    '表格 18': 'Sheets 18',
    '演示 26': 'Slides 26',
    'PDF 39': 'PDF 39',
    '示例演示：资料名称与大小为示例内容。真实使用时，列表里的每一份都能直接点开或下载。':
      'Sample demo: names and sizes are illustrative. In real use every item can be opened or downloaded directly.',
    '07 / 真实录屏 · 查花销账本': '07 / Real recording · Cost ledger',
    '“这 30 天花了多少？重复的内容省了多少？”':
      '“How much was spent in 30 days? How much did deduplication save?”',
    '真实录屏：账本把做了多少次、每次多久、一共花了多少钱都摆在明面上——近 30 天 703 次、合计 ¥5.99。':
      'Real recording: the ledger shows runs, time and cost openly — 703 runs in 30 days, ¥5.99 total.',
    '08 / 示例演示 · 装到桌面': '08 / Sample demo · Install desktop',
    '正在下载安装包…': 'Downloading installer…',
    '正在检查文件…': 'Verifying files…',
    '正在解压并安装…': 'Extracting & installing…',
    '正在创建桌面图标…': 'Creating desktop shortcut…',
    '下载安装包': 'Download installer',
    '检查文件完整性': 'Verify file integrity',
    '装到本机电脑': 'Install on this computer',
    '桌面出现 Office Agent 图标': 'Office Agent icon appears on desktop',
    '安装完成，打开就能在你自己的电脑上开工。': 'Installation complete — open it and start working on your own computer.',
    '去下载 Windows 版': 'Download for Windows',
    '示例演示：正式页面点「下载」会直接开始下载 Office Agent.exe（Windows 版 · 178 MB · v0.3.0）。':
      'Sample demo: on the real page, Download saves Office Agent.exe directly (Windows · 178 MB · v0.3.0).',
    '安装包未发布': 'Installer not released',
    '正在确认…': 'Checking…',
    'Windows 版': 'Windows',
    '安装包 · 下载断了还能接着下': 'installer · resumes interrupted downloads',
    '当前浏览器不支持在线确认安装包': 'This browser cannot check the installer online',
    '暂时读不到安装包信息，稍后刷新再试': 'Couldn’t read installer info — refresh and try again later',
    '正在保存到下载文件夹…': 'Saving to Downloads…',
    '下载文件夹里已有': 'Already in Downloads: ',
    '已保存到下载文件夹：': 'Saved to Downloads: ',
    '自动保存没成功，改用浏览器下载': 'Auto-save failed — using browser download instead',
    '正在确认安装包，稍等一下再点': 'Checking the installer — please wait a moment',
    '暂时下载不了：': 'Unavailable right now: ',
    '点击看效果 →': 'Click to preview →'
  };

  var RULES = [
    [/^第 (\d+) 步$/, 'Step $1'],
    [/^第 (\d+) 步 ·?$/, 'Step $1 · '],
    [/^第 (\d+) 步 · (.+)$/, 'Step $1 · $2'],
    [/^Office Agent (v[\d.]+) · (.+) 版 · (.+) 安装包 · 下载断了还能接着下$/,
      'Office Agent $1 · $2 · $3 installer · resumes interrupted downloads'],
    [/^Office Agent (v[\d.]+) · (.+) · (.+) 安装包$/,
      'Office Agent $1 · $2 · $3 installer']
  ];

  function translateCore(text) {
    var trimmed = text.trim();
    if (!trimmed) return text;
    var out;
    if (Object.prototype.hasOwnProperty.call(W, trimmed)) out = W[trimmed];
    if (out === undefined) {
      if (!CJK.test(trimmed)) return text;
      for (var i = 0; i < RULES.length; i++) {
        if (RULES[i][0].test(trimmed)) { out = trimmed.replace(RULES[i][0], RULES[i][1]); break; }
      }
    }
    if (out === undefined) return text;
    var lead = (text.match(/^\s*/) || [''])[0];
    var trail = (text.match(/\s*$/) || [''])[0];
    return lead + out + trail;
  }

  var current = 'zh';
  try { current = localStorage.getItem(STORAGE_KEY) === 'en' ? 'en' : 'zh'; } catch (e) { /* ignore */ }

  var textMemo = new WeakMap();
  var attrMemo = new WeakMap();
  var ATTRS = ['aria-label', 'title', 'placeholder', 'alt'];
  var SKIP = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, CODE: 1, PRE: 1, TEXTAREA: 1 };

  // 打字机文本：按中文前缀比例切成对应长度的英文前缀，保留逐字打出/删除的节奏
  var TYPING = [
    ['把这份会议纪要整理成周报，附预算表和 PPT', 'Turn these meeting notes into a weekly report with a budget sheet and slides'],
    ['这张会场照片里写了什么？主色是什么？', 'What’s written in this venue photo? What is its main color?'],
    ['把这段评审会录音转成文字，标出说话人', 'Transcribe this review meeting recording and label the speakers'],
    ['做一条 45 秒的科普短片：太阳为什么东升西落', 'Make a 45-second explainer: why does the sun rise in the east and set in the west?']
  ];

  function typingOut(zh) {
    for (var i = 0; i < TYPING.length; i++) {
      var full = TYPING[i][0], en = TYPING[i][1];
      if (!zh) return '';
      if (full.indexOf(zh) === 0) {
        var n = Math.round(en.length * (zh.length / full.length));
        return en.slice(0, Math.max(0, Math.min(en.length, n)));
      }
    }
    return null;
  }

  function isTypingNode(node) {
    var el = node.parentElement;
    return !!(el && el.closest && el.closest('#hcText, #preText, .pp-text'));
  }

  function shouldSkip(el) {
    if (!el || !el.closest) return false;
    if (el.closest('[data-no-i18n],[translate="no"]')) return true;
    if (el.getAttribute && SKIP[el.tagName]) return true;
    if (el.closest('[contenteditable="true"]')) return true;
    return false;
  }

  function processText(node) {
    var parent = node.parentElement;
    if (shouldSkip(parent)) return;
    var cur = node.data;
    var memo = textMemo.get(node);
    var typing = isTypingNode(node);

    if (current === 'zh') {
      if (typing) return; // 打字机由页面脚本自己继续写中文
      if (memo && cur === memo.out && memo.src !== memo.out) node.data = memo.src;
      return;
    }
    if (memo && cur === memo.out) return;
    if (!CJK.test(cur) && !Object.prototype.hasOwnProperty.call(W, cur.trim())) {
      if (memo) textMemo.delete(node);
      return;
    }
    var out = typing ? (typingOut(cur) || translateCore(cur)) : translateCore(cur);
    if (out !== cur) {
      textMemo.set(node, { src: cur, out: out });
      node.data = out;
    } else {
      textMemo.set(node, { src: cur, out: cur });
    }
  }

  function processAttr(el, name) {
    if (shouldSkip(el)) return;
    var cur = el.getAttribute(name);
    if (cur === null) return;
    var store = attrMemo.get(el);
    var memo = store && store[name];
    if (current === 'zh') {
      if (memo && cur === memo.out && memo.src !== memo.out) el.setAttribute(name, memo.src);
      return;
    }
    if (memo && cur === memo.out) return;
    if (!CJK.test(cur)) return;
    var out = translateCore(cur);
    if (!store) { store = {}; attrMemo.set(el, store); }
    if (out !== cur) {
      store[name] = { src: cur, out: out };
      el.setAttribute(name, out);
    } else {
      store[name] = { src: cur, out: cur };
    }
  }

  function processAttrs(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      if (el.hasAttribute && el.hasAttribute(ATTRS[i])) processAttr(el, ATTRS[i]);
    }
  }

  function walk(root) {
    if (root.nodeType === 3) { processText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (shouldSkip(root)) return;
      processAttrs(root);
    }
    var children = root.childNodes;
    for (var i = 0; i < children.length; i++) walk(children[i]);
  }

  // CTA 标题是逐字 span 动画：英文按单词重建 span，保留 --k 逐字入场延迟
  var ctaTitle = document.querySelector('.cta h2');
  var ctaZhHtml = ctaTitle ? ctaTitle.innerHTML : '';
  var ctaEnHtml =
    '<span class="ch" style="--k:0">Leave</span> <span class="ch" style="--k:1">the</span> ' +
    '<span class="ch" style="--k:2">repetitive</span> <span class="ch" style="--k:3">to</span> ' +
    '<span class="ch" style="--k:4">it.</span><br><em>' +
    '<span class="ch" style="--k:5">Keep</span> <span class="ch" style="--k:6">the</span> ' +
    '<span class="ch" style="--k:7">creative</span> <span class="ch" style="--k:8">for</span> ' +
    '<span class="ch" style="--k:9">you.</span></em>';

  function applyCtaTitle() {
    if (!ctaTitle) return;
    if (current === 'en') {
      if (ctaTitle.getAttribute('data-lang') !== 'en') {
        ctaTitle.innerHTML = ctaEnHtml;
        ctaTitle.setAttribute('data-lang', 'en');
        ctaTitle.setAttribute('data-no-i18n', '');
      }
    } else if (ctaTitle.getAttribute('data-lang') === 'en') {
      ctaTitle.innerHTML = ctaZhHtml;
      ctaTitle.removeAttribute('data-lang');
      ctaTitle.removeAttribute('data-no-i18n');
    }
  }

  var TITLE_ZH = 'Office Agent · 说一句话，拿走一份成品文件';
  var TITLE_EN = 'Office Agent · Say it once, take away a finished file';

  function updateMetaAndTitle() {
    document.title = current === 'en' ? TITLE_EN : TITLE_ZH;
    var desc = document.querySelector('meta[name="description"]');
    if (desc) {
      var zhDesc = desc.getAttribute('data-zh');
      if (!zhDesc) { zhDesc = desc.getAttribute('content') || ''; desc.setAttribute('data-zh', zhDesc); }
      desc.setAttribute('content', current === 'en'
        ? 'Office Agent is an office assistant that lives on your own computer: say it once and it researches, writes files, logs every step, and hands you documents, spreadsheets, PPT, PDF, images, video and voiceovers.'
        : zhDesc);
    }
  }

  function refreshAll() {
    applyCtaTitle();
    walk(document.body);
    updateMetaAndTitle();
  }

  function setButtons() {
    var buttons = document.querySelectorAll('#langSwitch [data-lang]');
    for (var i = 0; i < buttons.length; i++) {
      var active = buttons[i].getAttribute('data-lang') === current;
      buttons[i].classList.toggle('is-active', active);
      buttons[i].setAttribute('aria-pressed', active ? 'true' : 'false');
    }
    document.documentElement.lang = current === 'en' ? 'en' : 'zh-CN';
    document.documentElement.classList.toggle('lang-en', current === 'en');
  }

  function setLang(next) {
    if (next !== 'zh' && next !== 'en') return;
    if (next === current) return;
    current = next;
    try { localStorage.setItem(STORAGE_KEY, current); } catch (e) { /* ignore */ }
    setButtons();
    refreshAll();
  }

  // 初始化
  setButtons();
  if (current === 'en') refreshAll();

  var switchEl = document.getElementById('langSwitch');
  if (switchEl) {
    switchEl.addEventListener('click', function (event) {
      var btn = event.target && event.target.closest ? event.target.closest('[data-lang]') : null;
      if (btn) setLang(btn.getAttribute('data-lang'));
    });
  }

  window.addEventListener('storage', function (event) {
    if (event.key !== STORAGE_KEY) return;
    var next = event.newValue === 'en' ? 'en' : 'zh';
    if (next !== current) {
      current = next;
      setButtons();
      refreshAll();
    }
  });

  if (typeof MutationObserver !== 'undefined') {
    var observer = new MutationObserver(function (records) {
      if (current !== 'en') return;
      for (var i = 0; i < records.length; i++) {
        var r = records[i];
        if (r.type === 'characterData') {
          var target = r.target;
          if (target.parentElement && target.parentElement.closest && target.parentElement.closest('.cta h2')) continue;
          if (target.nodeType === 3) processText(target);
        } else if (r.type === 'attributes') {
          if (r.attributeName && ATTRS.indexOf(r.attributeName) >= 0) processAttr(r.target, r.attributeName);
        } else if (r.type === 'childList') {
          for (var j = 0; j < r.addedNodes.length; j++) {
            var node = r.addedNodes[j];
            if (node.nodeType === 3) {
              if (node.parentElement && node.parentElement.closest && node.parentElement.closest('.cta h2')) continue;
              processText(node);
            } else if (node.nodeType === 1) {
              if (node.closest && node.closest('.cta h2')) continue;
              walk(node);
            }
          }
        }
      }
    });
    observer.observe(document.body, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: ATTRS
    });
  }
})();