# 视频渲染运行时（Remotion）

后端 `media.render_video` 工具的底座。这里跑 Node，不是 Python。

## 它是什么

用 [Remotion](https://www.remotion.dev/)（React 写视频）把一段 TSX 代码渲染成 mp4。
项目本身负责调用：Python 写临时项目 → 调 `render.mjs` → 拿回产物 → 登记成产物。

## 第一次装

```bash
make media-setup
# 等价于：
cd backend/media_runtime && npm install --no-audit --no-fund
cd backend/media_runtime && node scripts/ensure-browser.mjs
```

两件事：

1. `npm install` —— 装 242 个包（约 4 分钟，799MB，其中大头是渲染浏览器）
2. `ensure-browser.mjs` —— 预装 headless Chromium（131MB，24 秒）。
   不预装也能跑，首次渲染时会自动下载——但那时用户正等着出片，
   下载失败的报错又很难懂，所以单独提供这一步。

装完 `node_modules/` 不入库（已在 `.gitignore` 里）。换机器要重跑一次 `make media-setup`。

## 目录

```
backend/media_runtime/
├── package.json      依赖与版本（版本号写死，避免渲染行为随时间漂移）
├── render.mjs        渲染入口：stdin 收 JSON，stdout 回 JSON
├── template/         项目模板（index.ts / tsconfig.json）
├── scripts/
│   └── ensure-browser.mjs
└── tmp/              每次渲染的临时项目（渲完即删，已 gitignore）
```

## render.mjs 的协议

请求（stdin，一行 JSON）：

```json
{
  "project_dir": "…/tmp/ab12",
  "composition_id": "Promo",
  "output": "…/out.mp4",
  "codec": "h264",
  "props": {},
  "still": false,
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "timeout_sec": 300,
  "probe_only": false
}
```

响应（stdout，一行 JSON）：

```json
{"ok": true, "output": "…", "composition_id": "Promo", "width": 1920,
 "height": 1080, "fps": 30, "duration_in_frames": 150, "elapsed_ms": 51468,
 "available": ["Promo"]}
```

失败时 `{"ok": false, "error": "人话原因"}`。

**stdout 只走协议**。Remotion 的库日志一律进 stderr —— 混进 stdout 后端就解析不了。

## 项目布局约定

渲染时项目根目录（不是 `src/`）直接放：

- `index.ts` —— **由运行时自动提供**，它会 `registerRoot`。agent 自己写会被覆盖。
- `Root.tsx` —— agent 写的，里面用 `<Composition>` 注册合成
- 其他组件文件 —— 按 import 关系一并给

```tsx
// Root.tsx
import { Composition } from 'remotion';
import { Promo } from './Promo';

export const RemotionRoot: React.FC = () => (
  <Composition id="Promo" component={Promo}
    durationInFrames={150} fps={30} width={1920} height={1080} />
);
```

## 实测性能（本机）

| 环节 | 耗时 |
| --- | --- |
| `npm install`（首次） | 4 分钟 |
| 预装 headless Chromium | 24 秒 / 131MB |
| bundle 打包（webpack + TSX） | 7 秒 |
| 渲染 150 帧 1080p | 约 45 秒 |

首次 bundle 会更慢（webpack 冷缓存），之后快一些。

## 常见问题

**渲染报「浏览器不可用」** → 跑 `node scripts/ensure-browser.mjs` 补装。

**渲染报「项目里没有可渲染的合成」** → `Root.tsx` 里没注册 `<Composition>`，
或者忘了 `registerRoot`（`index.ts` 由运行时提供，别自己写）。

**渲染报「项目里没有 id 为 X 的合成」** → 先调 `media.list_compositions` 看有哪些 id。

**中文变方块** → 合成里指定的字体在本机没有。换字体，或把字体文件放进 `public/` 用 `@remotion/fonts` 加载。

**npm install 很慢或失败** → 换 npm 镜像源；Remotion 的包在 npmjs 上，不需要额外配置。
