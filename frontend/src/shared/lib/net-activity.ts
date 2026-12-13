/**
 * 全局网络活动计数：给顶部那条细光带（RouteProgress）用。
 *
 * 为什么放在 HTTP 内核里而不是各页面：页面自己报「我在加载」永远会漏
 * （漏一个就是转圈不止或光带不动），而所有请求本来就只有 `requestWithBase`
 * 一个出口，在这里加一减一，覆盖最全、也不用到每个 feature 里改代码。
 *
 * 只数「会结束的普通请求」：SSE 长连接走 `sse.ts` 自己的 fetch，不经过这里，
 * 否则一次对话跑十分钟，光带就一直亮着，反而变成噪音。
 */

type Listener = (inflight: number) => void;

let inflight = 0;
const listeners = new Set<Listener>();

function emit(): void {
  for (const listener of listeners) listener(inflight);
}

export function beginRequest(): void {
  inflight += 1;
  emit();
}

export function endRequest(): void {
  inflight = Math.max(0, inflight - 1);
  emit();
}

/** 订阅当前在途请求数：回调会立刻收到一次当前值，调用方不用自己补首帧。 */
export function subscribeNetActivity(listener: Listener): () => void {
  listeners.add(listener);
  listener(inflight);
  return () => {
    listeners.delete(listener);
  };
}

export function currentInflight(): number {
  return inflight;
}
