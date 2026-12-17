/**
 * 轻量中英切换（运行时 DOM 翻译）。
 *
 * 做法：界面源码继续写中文原文，英文通过字典在渲染后替换文本节点与少量属性
 * （aria-label / title / placeholder / alt），并用 MutationObserver 跟进
 * React 后续渲染出来的新节点；切回中文时用缓存的原文恢复。
 *
 * 这样做的原因：整个工作台有上千条文案，逐组件改成 t('key') 改动面极大、
 * 还容易漏；运行时翻译只维护一份字典，静态展示页（public/welcome-i18n.js）
 * 也用同一套思路和同一个 localStorage 键 `oa-lang`，三个入口共享语言偏好。
 */
import { useSyncExternalStore } from 'react';

export type Lang = 'zh' | 'en';

const STORAGE_KEY = 'oa-lang';
const CJK = /[\u3400-\u9fff]/;

/** 整句/短语精确映射（中文 → English）。动态拼接的句子在 RULES 里处理。 */
const EN: Record<string, string> = {
  // ---------- 展示页共用（登录页/导航） ----------
  返回展示页: 'Back to overview',
  登录: 'Sign in',
  登录并开始: 'Sign in & start',
  下载桌面版: 'Download desktop app',
  下载: 'Download',
  刷新: 'Refresh',
  关闭: 'Close',
  取消: 'Cancel',
  确认: 'Confirm',
  确定: 'OK',
  保存: 'Save',
  删除: 'Delete',
  重命名: 'Rename',
  复制: 'Copy',
  预览: 'Preview',
  重试: 'Retry',
  移除: 'Remove',
  更多: 'More',
  '加载中…': 'Loading…',
  '保存中…': 'Saving…',

  // ---------- 登录页 ----------
  'Office Agent · 本机工作台': 'Office Agent · Local Workspace',
  工作台: 'Workspace',
  创建: 'Create',
  管理员账号: 'Admin account',
  重置: 'Reset',
  账号与密码: 'Account & password',
  登录工作台: 'Sign in to workspace',
  创建并登录: 'Create & sign in',
  重置并重新登录: 'Reset & sign in',
  '欢迎回来，登录后继续你的工作台。': 'Welcome back. Sign in to continue to your workspace.',
  '第一次使用，先创建一个只属于这台电脑的管理员账号。':
    'First time here? Create an admin account for this computer.',
  '忘记密码时直接在这台电脑上重置，原有会话会全部失效。':
    'Reset your password right on this computer. All existing sessions will be signed out.',
  账号: 'Username',
  新账号: 'New username',
  密码: 'Password',
  新密码: 'New password',
  显示名称: 'Display name',
  可选: 'Optional',
  显示: 'Show',
  隐藏: 'Hide',
  显示密码: 'Show password',
  隐藏密码: 'Hide password',
  大写锁定已开启: 'Caps Lock is on',
  '请稍候…': 'Please wait…',
  '账号与密码已重置，请用新账号密码登录；原有会话已全部失效。':
    'Account and password reset. Sign in with your new credentials; all previous sessions have been signed out.',
  '账号已存在，请直接登录；忘记密码可点「忘记密码？」直接重置。':
    'This account already exists — please sign in. Forgot your password? Use “Forgot password?” to reset it.',
  '账号需要 3–64 位': 'Username must be 3–64 characters',
  '账号只能包含小写字母、数字、点、下划线和短横线':
    'Username can only contain lowercase letters, digits, dots, underscores and hyphens',
  '密码需要 12–128 位': 'Password must be 12–128 characters',
  '密码至少包含两类字符（大小写字母/数字/符号）':
    'Password must contain at least two character types (letters, digits, symbols)',
  '3–64 位字母、数字或点': '3–64 letters, digits or dots',
  '至少 12 位，至少两类字符': 'At least 12 characters, two character types',
  '至少 12 位，建议混合字母、数字与符号': 'At least 12 characters; mix letters, digits and symbols',
  留空则使用账号名: 'Leave blank to use your username',
  '忘记密码？直接重置账号': 'Forgot password? Reset account',
  返回登录: 'Back to sign in',
  '首次使用？创建管理员账号': 'First time? Create admin account',
  '只在这台电脑上运行 · 账号与文件不会离开本机':
    'Runs only on this computer · Account and files never leave your device',
  '© 2026 Office Agent · 本机工作台': '© 2026 Office Agent · Local Workspace',
  'Office Agent 展示页': 'Office Agent overview',
  登录面板: 'Sign-in panel',
  偏弱: 'Weak',
  尚可: 'Fair',
  较强: 'Good',
  很强: 'Strong',
  '长度或字符种类还不够': 'Length or character variety is not enough yet',
  '再加长一些会更稳妥': 'A bit longer would be safer',
  '已满足常见复杂度习惯': 'Meets common complexity habits',
  '长度与字符种类都充足': 'Great length and character variety',

  // ---------- 工作台外壳 / 左栏 ----------
  新建会话: 'New chat',
  产物与回收: 'Artifacts',
  审计用量: 'Usage & audit',
  设置: 'Settings',
  插件与技能: 'Plugins & skills',
  知识库: 'Knowledge',
  项目: 'Projects',
  添加文档文件夹: 'Add document folder',
  会话: 'Chats',
  未命名会话: 'Untitled chat',
  搜索会话: 'Search chats',
  清空搜索: 'Clear search',
  功能导航: 'Navigation',
  展开侧边栏: 'Expand sidebar',
  收起侧边栏: 'Collapse sidebar',
  添加项目: 'Add project',
  展开项目: 'Expand projects',
  批量清理会话: 'Clean up chats',
  刷新会话列表: 'Refresh chat list',
  导出会话: 'Export chats',
  更多操作: 'More actions',
  会话操作: 'Chat actions',
  置顶: 'Pin',
  取消置顶: 'Unpin',
  复制标题: 'Copy title',
  已复制会话标题: 'Chat title copied',
  '复制失败：浏览器拒绝了剪贴板权限': 'Copy failed: clipboard permission denied',
  保存标题: 'Save title',
  取消重命名: 'Cancel rename',
  确认删除会话: 'Delete chat',
  取消删除: 'Cancel delete',
  退出批量清理: 'Exit selection',
  全选: 'Select all',
  取消全选: 'Clear selection',
  'Esc 退出': 'Esc to exit',
  即将上线: 'Coming soon',
  本地: 'Local',
  已登录: 'Signed in',
  未登录: 'Signed out',
  本地工作区: 'Local workspace',
  本地体验版: 'Local edition',
  用量与额度: 'Usage & quota',
  外观: 'Appearance',
  深色: 'Dark',
  浅色: 'Light',
  意见反馈: 'Feedback',
  检查更新: 'Check for updates',
  退出登录: 'Sign out',
  个人信息与设置: 'Profile & settings',
  用户名称: 'User name',
  修改用户名称: 'Edit user name',
  点一下改名字: 'Click to rename',
  名称已更新: 'Name updated',
  '改名失败，请稍后再试': 'Rename failed, please try again later',
  已退出: 'Signed out',
  '退出失败：本机服务没有响应': 'Sign-out failed: local service not responding',
  '会话列表还没有同步好，点一下刷新即可继续':
    "Chats haven't synced yet. Refresh to continue.",
  '还没有会话，发送第一条任务即可创建': 'No chats yet. Send your first task to start one.',
  没有匹配的会话: 'No matching chats',
  '当前是开发态构建，没有可比对的 dist 版本':
    'Running a dev build — no dist version to compare',
  已是最新构建: 'You are on the latest build',

  // ---------- 顶栏状态 ----------
  连接中: 'Connecting',
  事件流已连接: 'Event stream connected',
  断线重连中: 'Reconnecting',
  连接已关闭: 'Connection closed',
  切换到浅色主题: 'Switch to light theme',
  切换到深色主题: 'Switch to dark theme',
  收起右栏: 'Collapse right panel',
  展开右栏: 'Expand right panel',
  本地mock事件流: 'Local mock stream',
  '本地 mock 事件流': 'Local mock stream',
  'mock 连接器': 'Mock connector',
  'real 模型': 'Real model',
  模式未知: 'Unknown mode',
  继续: 'Continue',
  关闭提示: 'Dismiss',
  '已保留当前内容，可以继续操作': 'Current content kept — you can continue.',
  '已保留现有内容，': 'Existing content kept — ',
  '点「继续」会自动补齐结果': 'click Continue to fill in the missing results.',
  可以继续使用其他功能: 'you can keep using other features.',
  '正在连接本地服务，稍候就能继续；也可以先用演示模式看看效果。':
    'Connecting to the local service and will continue shortly. You can also try demo mode first.',
  重新连接: 'Reconnect',
  '当前为本地 mock 事件流（fixture）：事件格式与后端契约一致，不会产生真实外部副作用。':
    'Local mock event stream (fixture): same event contract as the backend, with no real side effects.',
  切换到真实后端: 'Switch to real backend',
  本轮使用本地稳妥模式生成: 'Generated with local safe mode this run',
  '：内容由本地整理，不会产生任何费用。': ': content is assembled locally at no cost.',
  '—— 去「设置 → 模型」完成连接测试后即可切回真实模型。':
    '— Run a connection test in Settings → Models to switch back to a real model.',

  // ---------- 空状态 / 开头引导 ----------
  '把一份材料，变成可交付的文档': 'Turn any material into a deliverable document',
  '把素材放进来，说一句想要的结果。计划、工具调用和确认，都留在同一段对话里。':
    'Drop in your files and describe the outcome you want. Plans, tool calls and approvals all stay in one conversation.',
  '拖入文件，或': 'Drag files here, or',
  点击选择: 'browse',
  'Word · PDF · Excel · PPT · 图片 · 录音 | 文档 20 MB，图片与音视频 200 MB':
    'Word · PDF · Excel · PPT · Images · Audio | Docs 20 MB, media 200 MB',
  整理成周报: 'Turn into a weekly report',
  '进展、风险、下周计划': 'Progress, risks, next week',
  会议纪要转待办: 'Meeting notes to action items',
  '决议、待办、负责人': 'Decisions, to-dos, owners',
  合同要点与风险: 'Contract highlights & risks',
  '付款、违约、期限与风险': 'Payment, breach, deadlines, risks',
  编辑这张提示词卡: 'Edit this prompt card',

  // ---------- 输入区 ----------
  '今天帮你做些什么？例如：把这份材料整理成 600 字周报':
    'What can I do for you today? e.g. Turn this into a 600-word weekly report',
  '已添加素材，说说想让我做什么？例如：按周报格式整理成 600 字':
    'Files added. What should I do with them? e.g. A 600-word weekly report',
  '先确认上一步操作，我再接着做…': 'Confirm the previous step and I will continue…',
  有一步要你确认: 'One step needs your confirmation',
  点了才接着做: 'Review it to continue',
  去确认: 'Review',
  任务输入框: 'Task input',
  发送: 'Send',
  排队: 'Queue',
  停止: 'Stop',
  停止当前任务: 'Stop current task',
  上传中: 'Uploading',
  失败: 'Failed',
  待发送: 'Pending',
  '识别中…': 'Reading…',
  识别失败: 'Recognition failed',
  读不出文字: 'No text found',
  字: 'chars',
  添加文件: 'Add files',
  产物格式: 'Output format',
  技能: 'Skills',
  文档格式: 'Document style',
  增强提示词: 'Enhance prompt',
  '正在增强…': 'Enhancing…',
  信任档位: 'Trust level',
  标准: 'Standard',
  更多输入选项: 'More input options',
  'Word 文档': 'Word document',
  'Word 文档（docx）': 'Word document (docx)',
  'PDF 文档（pdf）': 'PDF document (pdf)',
  'Excel 表格（xlsx）': 'Excel spreadsheet (xlsx)',
  'PPT 演示文稿（pptx）': 'PowerPoint (pptx)',
  '纯文本（txt）': 'Plain text (txt)',
  '启用 · 提示词': 'Enabled · prompt',
  管理: 'Manage',
  导入技能: 'Import skills',
  '启用后写进系统提示词，下一轮生效': 'Saved to the system prompt; takes effect next turn.',
  跟随文档: 'Match document',
  '不选 = 按文档类型定': 'None = decided by document type',
  恢复默认: 'Reset to default',
  默认: 'Default',
  字体: 'Font',
  宋体: 'SimSun',
  仿宋: 'FangSong',
  黑体: 'SimHei',
  楷体: 'KaiTi',
  微软雅黑: 'Microsoft YaHei',
  字号: 'Size',
  二号: 'X-Large (22pt)',
  三号: 'Large (16pt)',
  四号: 'Medium (14pt)',
  小四: 'Small (12pt)',
  五号: 'Caption (10.5pt)',
  小五: 'Fine (9pt)',
  字形: 'Style',
  行距: 'Line spacing',
  单倍: 'Single',
  '1.15 倍': '1.15×',
  '1.5 倍': '1.5×',
  '2 倍': '2×',
  '固定 28 磅': 'Fixed 28 pt',
  首行缩进: 'First-line indent',
  不缩进: 'None',
  '1 字符': '1 char',
  '2 字符': '2 chars',
  对齐: 'Alignment',
  两端对齐: 'Justify',
  左对齐: 'Left',
  居中: 'Center',
  右对齐: 'Right',
  加粗: 'Bold',
  斜体: 'Italic',
  下划线: 'Underline',
  '默认 宋体 · 小四 · 1.5 倍 · 2 字符 · 两端对齐':
    'Default · SimSun · 12pt · 1.5× · 2 chars · Justify',
  模型与用量: 'Model & usage',
  模型: 'Model',
  推理强度: 'Reasoning effort',
  '本地 mock': 'Local mock',
  选择模型: 'Choose model',
  未配置模型: 'No model configured',
  模型切换作用于下一次运行: 'Model changes apply to your next run',
  推理强度说明: 'Preference saved locally; not wired to model calls yet',
  前往设置管理: 'Manage in Settings',
  '切换中…': 'Switching…',
  当前: 'Current',
  可用: 'Available',
  未配置: 'Not configured',
  '读取中…': 'Loading…',
  '加载模型列表…': 'Loading models…',
  '模型列表读取失败，可到设置页查看': "Couldn't load models. Check Settings.",
  后端未返回模型: 'No models returned by the backend',
  '还没有配好的模型：到设置页给任意一家添加 Key 后即可选择并发送':
    'No models configured yet. Add a provider key in Settings to select and send.',
  默认低: 'Default low',
  低: 'Low',
  中: 'Medium',
  高: 'High',
  极高: 'Max',
  更稳: 'Steadier',
  更细: 'Finer',
  最细: 'Most detailed',
  '请先输入需求，再点发送': 'Type a request before sending',
  '松开即可添加': 'Release to add',
  '文档 · 图片 · 会议记录 · 录音 · 视频 · 整个文件夹':
    'Documents · Images · Meeting notes · Audio · Video · Folders',
  不带项目: 'No project',
  产物仓库: 'Artifact library',
  本次会话: 'This chat',
  '这个会话还没有文件。跑完一轮，产出的文档、表格和图片会按类型收在这里。':
    'No files in this chat yet. After a run, generated documents, spreadsheets and images are collected here by type.',
  安装桌面端: 'Install desktop app',
  '装到本机，从开始菜单直接打开': 'Install locally and open from the Start menu',
  打开审计用量: 'Open usage & audit',
  上传素材: 'Upload files',
  桌面端: 'Desktop app',
  展开设置: 'Expand settings',

  // ---------- 审批 / 后台 / 运行 ----------
  低风险: 'Low risk',
  中风险: 'Medium risk',
  高风险: 'High risk',
  收件人: 'Recipient',
  主题: 'Subject',
  正文预览: 'Body preview',
  影响范围: 'Scope',
  需要你确认: 'Needs your confirmation',
  允许: 'Allow',
  拒绝: 'Decline',
  '拒绝后这一步会跳过，整件事接着往下做': 'If declined, this step is skipped and the task continues.',
  已允许: 'Allowed',
  已拒绝: 'Declined',
  等你审批: 'Waiting for approval',
  正在执行: 'Running',
  回到会话: 'Back to chat',
  '切走会话也不会中断': 'Keeps running when you switch chats',
  后台任务: 'Background tasks',
  后台任务运行中: 'background tasks running',
  运行完成: 'Run complete',
  产物数量: 'files',
  累计消耗: 'Total cost',
  本次消耗: 'Run cost',
  余额: 'Balance',
  约: 'approx.',
  轮: 'runs',
  正在思考: 'Thinking',
  思考中: 'Thinking',
  已深度思考: 'Thought deeply',
  深度思考: 'Deep thinking',
  深度思考中: 'Deep thinking',
  正在分析: 'Analyzing',
  正在规划: 'Planning',
  已完成: 'Done',
  已取消: 'Cancelled',
  进行中: 'In progress',
  等待中: 'Waiting',
  步骤: 'Steps',
  工具调用: 'Tool calls',
  准备中: 'Preparing',
  等待模型响应: 'Waiting for model',
  生成回答中: 'Writing response',
  处理中: 'Working',
  请稍候: 'Please wait',
  收起: 'Collapse',
  展开: 'Expand',
  查看详情: 'View details',
  查看全部: 'View all',
  复制内容: 'Copy',
  已复制: 'Copied',
  正在加载: 'Loading',
  暂无内容: 'No content yet',
  '本轮执行失败，可以重试': 'This run failed. You can retry.',
  保留当前内容: 'Content kept',

  // ---------- 产物预览 ----------
  本机预览: 'Local preview',
  用系统程序打开: 'Open with system app',
  全窗口查看: 'Fullscreen',
  还原半窗口: 'Restore',
  '正在渲染预览…': 'Rendering preview…',
  '文档只在本机解析，不会上传': 'Documents are parsed locally and never uploaded',
  预览没能打开: 'Preview failed to open',
  这个类型还不能内嵌预览: "This file type can't be previewed inline",
  '可以用系统程序打开，或者下载到本机查看。':
    'Open it with a system app, or download it to view locally.',
  添加到对话框: 'Add to chat',
  产物: 'files',
  生成于: 'Created',
  创建于: 'Created',
  大小: 'Size',
  类型: 'Type',
  文件名: 'File name',

  // ---------- 设置页 ----------
  保存设置: 'Save settings',
  '模型与外观；保存后立即生效。': 'Model & appearance; changes apply immediately after saving.',
  '模型与外观，保存后立即生效。': 'Model & appearance — changes apply immediately after saving.',
  功能: 'Features',
  模型与运行: 'Model & runtime',
  审批与授权: 'Approvals & permissions',
  '3 分钟': '3 min',
  偏好: 'Preferences',
  数据与路径: 'Data & paths',
  '122 包': '122 packs',
  关于: 'About',
  '决定下一次运行用哪个引擎与模型。': 'Choose which engine and model the next run uses.',
  执行引擎: 'Execution engine',
  '「真实」用你配置的模型；「演示」不联网，用预置数据跑一遍流程':
    '“Real” uses your configured model; “Demo” runs offline with preset data',
  '当前实际生效：真实模型': 'Currently active: real model',
  模型供应商: 'Model providers',
  '列出自带与已登记的供应商，未配置 Key 的会标出来':
    'Lists built-in and registered providers; those without a key are flagged',
  模型名: 'Model name',
  '供应商侧的模型标识，例如 deepseek-chat': 'Provider-side model ID, e.g. deepseek-chat',
  模型超时: 'Model timeout',
  '单次模型请求的等待上限（秒）': 'Max wait per model request (seconds)',
  秒: 'sec',
  上传上限: 'Upload limit',
  单个素材文件的大小上限: 'Max size per material file',
  模型降级链: 'Model fallback chain',
  '按优先级排列，用逗号分隔；前一个不可用时顺延':
    'Priority order, comma-separated; falls through when one is unavailable',
  演示模式: 'Demo mode',
  '不调用真实模型，全程本地演示，不会产生任何费用':
    'No real model calls — fully local demo with no cost',
  '可用模型与 Key 状态': 'Available models & key status',
  个供应商: 'providers',
  已配置: 'Configured',
  当前使用: 'In use',
  '· Key 来源：': '· Key source: ',
  改: 'Edit',
  测试连接: 'Test connection',
  断开: 'Disconnect',
  '× 还差': '× missing',
  '（环境变量中未找到，仅返回引用）': '(Not found in environment; reference only)',
  '添加 Key': 'Add key',
  安全提示: 'Security notes',
  'Key 只写进本机 .env 与服务端内存，界面只显示掩码，不会回传明文。':
    'Keys are written only to the local .env and server memory; the UI shows a mask only and never returns plaintext.',
  '换主模型：在左边「模型供应商」里选，保存后生效（这一栏只管 Key 与接口）。':
    'Switch main model: pick a provider in “Model providers” on the left, then save (this field only handles keys and endpoints).',
  '把项目分享或部署给别人前，点「断开」把 Key 从本机彻底清掉（含 .env），别人就 用不了你的 Key；重新粘贴一把新 Key 即可再接上。':
    'Before sharing or deploying this project, click Disconnect to wipe the key from this computer (including .env) so others can’t use it; paste a new key to reconnect.',
  '· 页面不会显示完整的 API Key，只告诉你「已配置 / 未配置」。':
    '· Full API keys are never shown — only “Configured / Not configured”.',
  '· Key 只保存在这台电脑的服务配置里；测试连通性时不经过浏览器，页面也读不到密钥。':
    '· Keys are stored only in this computer’s service config; connectivity tests bypass the browser and keys cannot be read from the page.',
  '· 保存后立即作用于下一次运行。': '· Changes take effect on the next run.',
  页面导航: 'Page navigation',
  返回首页: 'Back to home',
  设置分区: 'Settings sections',
  数据与安全: 'Data & security',
  知识库来源: 'Knowledge sources',
  真实模型: 'Real model',
  通义千问: 'Tongyi Qianwen',
  '智谱 GLM': 'Zhipu GLM',
  切换到浅色: 'Switch to light theme',
  切换到深色: 'Switch to dark theme',
  '设置 ': 'Settings ',
};

/** 带变量的动态句式（顺序敏感：具体规则放前面）。 */
const RULES: Array<[RegExp, string]> = [
  [/^V([\d.]+) · 本地$/, 'V$1 · Local'],
  [/^第 (\d+) 步$/, 'Step $1'],
  [/^(\d+) 个后台任务运行中$/, '$1 background task(s) running'],
  [/^(\d+) 个会话$/, '$1 chats'],
  [/^(\d+) 个已配置$/, '$1 configured'],
  [/^(\d+) 个文档$/, '$1 documents'],
  [/^(\d+) 产物$/, '$1 file(s)'],
  [/^(\d+) 字$/, '$1 chars'],
  [/^上传中 (\d+)%$/, 'Uploading $1%'],
  [/^已选 (\d+) 个$/, '$1 selected'],
  [/^会话列表：共 (\d+) 个$/, 'Chat list: $1 total'],
  [/^会话 (\d+)$/, 'Chats $1'],
  [/^确认删除 (\d+) 个$/, 'Delete $1'],
  [/^删除选中（(\d+)）$/, 'Delete selected ($1)'],
  [/^编辑“(.+)”$/, 'Edit "$1"'],
  [/^更多输入选项（产物 (.+)）$/, 'More input options (output: $1)'],
  [/^启用技能 (.+)$/, 'Enable skill $1'],
  [/^删除技能 (.+)$/, 'Remove skill $1'],
  [/^名称最多 (\d+) 个字$/, 'Name can be at most $1 characters'],
  [/^已是最新构建 (.+)$/, 'You are on the latest build $1'],
  [/^已切换到 (.+)，下一次运行生效$/, 'Switched to $1. Applies to your next run.'],
  [/^(.+) 还没配置 Key：到设置页粘贴后即可切换$/,
    '$1 has no API key yet. Paste one in Settings to switch.'],
  [/^当前 (.+)$/, 'Current: $1'],
  [/^当前听写模式?[:：]?(.+)$/, 'Current mode: $1'],
  [/^已添加 (\d+) 个素材，请再写一句需求，例如「把这份材料整理成 600 字周报」$/,
    'Added $1 file(s). Now describe what you want, e.g. “Turn this into a 600-word weekly report”'],
  [/^项目「(.+)」已就位，说说要做什么？例如：把最近修改的合同汇总成台账$/,
    'Project “$1” is ready. What would you like to do? e.g. Summarize recent contracts into a ledger'],
  [/^正在听 (\d+:\d+)，点一下结束$/, 'Listening $1 — click to finish'],
  [/^(.+) 等 (\d+) 个字还在识别文字，识别完就能发（不用重传）$/,
    '$1 (+$2 more) still being read — ready to send once done'],
  [/^已补：(.+)$/, 'Added: $1'],
  [/^一次最多收 (\d+) 个文件，这次先放入前 (\d+) 个$/,
    'Up to $1 files at a time — added the first $2'],
  [/^约 (\d+) 轮$/, 'approx. $1 runs'],
  [/^(\d+) 分钟前$/, '$1 min ago'],
  [/^(\d+) 小时前$/, '$1 hr ago'],
  [/^(\d+) 天前$/, '$1 d ago'],
  [/^刚刚$/, 'Just now'],
  [/^昨天$/, 'Yesterday'],
  [/^共 (\d+) 个$/, '$1 total'],
  [/^全部 (\d+)$/, 'All $1'],
  [/^(\d+) 份$/, '$1 files'],
  [/^(\d+) 种$/, '$1 kinds'],
  [/^(\d+) 条$/, '$1 items'],
  [/^(\d+) 次$/, '$1 times'],
  [/^设置 (.+) 的接口地址$/, 'Set endpoint for $1'],
];

function readStored(): Lang {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === 'en' ? 'en' : 'zh';
  } catch {
    return 'zh';
  }
}

let current: Lang = typeof window === 'undefined' ? 'zh' : readStored();
const listeners = new Set<() => void>();

/** 文本节点缓存：src = 中文原文，out = 当前英文渲染结果。 */
interface Memo {
  src: string;
  out: string;
}
const textMemo = new WeakMap<Text, Memo>();
const attrMemo = new WeakMap<Element, Record<string, Memo>>();
const ATTRS = ['aria-label', 'title', 'placeholder', 'alt'] as const;
const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'CODE', 'PRE', 'TEXTAREA']);
let observer: MutationObserver | null = null;
let started = false;

function translateCore(text: string): string {
  const trimmed = text.trim();
  if (!trimmed) return text;
  let out: string | undefined = EN[trimmed];
  if (out === undefined) {
    if (!CJK.test(trimmed)) return text;
    for (const [pattern, replacement] of RULES) {
      if (pattern.test(trimmed)) {
        out = trimmed.replace(pattern, replacement);
        break;
      }
    }
  }
  if (out === undefined) return text;
  const lead = text.match(/^\s*/)?.[0] ?? '';
  const trail = text.match(/\s*$/)?.[0] ?? '';
  return `${lead}${out}${trail}`;
}

/** 供 React 侧少量需要知道当前语言的文案使用（如按钮的 aria-label）。 */
export function t(zh: string): string {
  return current === 'en' ? translateCore(zh) : zh;
}

function shouldSkip(element: Element | null): boolean {
  if (!element) return false;
  if (SKIP_TAGS.has(element.tagName)) return true;
  if (element.closest('[data-no-i18n],[translate="no"]')) return true;
  if (element.closest('[contenteditable="true"]')) return true;
  return false;
}

function processText(node: Text): void {
  const parent = node.parentElement;
  if (shouldSkip(parent)) return;
  const cur = node.data;
  const memo = textMemo.get(node);

  if (current === 'zh') {
    if (memo && cur === memo.out && memo.src !== memo.out) {
      node.data = memo.src;
    }
    return;
  }

  // current === 'en'
  if (memo && cur === memo.out) return; // 就是我们写进去的英文
  if (!CJK.test(cur) && !(cur.trim() in EN)) {
    if (memo) textMemo.delete(node);
    return;
  }
  let out = translateCore(cur);
  if (parent?.closest('.oa-login-title-grad') && cur.trim() === '工作台') {
    out = `${cur.match(/^\s*/)?.[0] ?? ''} Workspace${cur.match(/\s*$/)?.[0] ?? ''}`;
  }
  if (out !== cur) {
    textMemo.set(node, { src: cur, out });
    node.data = out;
  } else {
    textMemo.set(node, { src: cur, out: cur });
  }
}

function processAttr(element: Element, name: string): void {
  if (shouldSkip(element)) return;
  const cur = element.getAttribute(name);
  if (cur === null) return;
  let store = attrMemo.get(element);
  const memo = store?.[name];

  if (current === 'zh') {
    if (memo && cur === memo.out && memo.src !== memo.out) {
      element.setAttribute(name, memo.src);
    }
    return;
  }
  if (memo && cur === memo.out) return;
  if (!CJK.test(cur)) return;
  const out = translateCore(cur);
  if (!store) {
    store = {};
    attrMemo.set(element, store);
  }
  if (out !== cur) {
    store[name] = { src: cur, out };
    element.setAttribute(name, out);
  } else {
    store[name] = { src: cur, out: cur };
  }
}

function processElementAttrs(element: Element): void {
  for (const name of ATTRS) {
    if (element.hasAttribute(name)) processAttr(element, name);
  }
}

function walk(root: Node): void {
  const visit = (node: Node): void => {
    if (node.nodeType === Node.ELEMENT_NODE) {
      const el = node as Element;
      if (shouldSkip(el)) return;
      processElementAttrs(el);
      for (const child of Array.from(node.childNodes)) visit(child);
      return;
    }
    if (node.nodeType === Node.TEXT_NODE) {
      processText(node as Text);
      return;
    }
    if (node.nodeType === Node.DOCUMENT_FRAGMENT_NODE) {
      for (const child of Array.from(node.childNodes)) visit(child);
    }
  };
  visit(root);
}

function handleMutations(records: MutationRecord[]): void {
  if (current !== 'en') {
    // 中文态只需要处理那些原本由我们改过、现在又被外部改写回英文的节点（极少数）
    return;
  }
  for (const record of records) {
    if (record.type === 'characterData') {
      if (record.target.nodeType === Node.TEXT_NODE) processText(record.target as Text);
    } else if (record.type === 'attributes') {
      if (record.attributeName && (ATTRS as readonly string[]).includes(record.attributeName)) {
        processAttr(record.target as Element, record.attributeName);
      }
    } else if (record.type === 'childList') {
      record.addedNodes.forEach((node) => {
        if (node.nodeType === Node.TEXT_NODE) processText(node as Text);
        else if (node.nodeType === Node.ELEMENT_NODE) walk(node);
      });
    }
  }
}

function refreshAll(): void {
  walk(document.documentElement);
}

export function getLang(): Lang {
  return current;
}

export function setLang(next: Lang): void {
  if (next !== 'zh' && next !== 'en') return;
  if (next === current) return;
  current = next;
  try {
    window.localStorage.setItem(STORAGE_KEY, next);
  } catch {
    /* 隐私模式：仅本次会话生效 */
  }
  document.documentElement.lang = next === 'en' ? 'en' : 'zh-CN';
  if (started) refreshAll();
  listeners.forEach((listener) => listener());
}

export function initI18n(): void {
  if (started || typeof document === 'undefined') return;
  started = true;
  document.documentElement.lang = current === 'en' ? 'en' : 'zh-CN';
  if (current === 'en') refreshAll();
  observer = new MutationObserver(handleMutations);
  observer.observe(document.documentElement, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: [...ATTRS],
  });
  // 展示页（原生 HTML）在另一个标签页改了语言：这里同步跟过去
  window.addEventListener('storage', (event) => {
    if (event.key === STORAGE_KEY) setLang(event.newValue === 'en' ? 'en' : 'zh');
  });
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, getLang, () => 'zh' as Lang);
}