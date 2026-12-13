/** 对话里代码块的「运行」：调后端 POST /code/run。
 *
 *  放在 shared 是因为 Markdown 渲染器本身在 shared/ui，不能反向依赖某个 feature；
 *  真正决定「要不要显示运行按钮」的是调用方（对话正文才显示，工具卡里不显示）。
 */
import { asRecord, requestV1 } from './api';
import type { ApiResponse } from '../types/api';

export interface CodeRunResult {
  ok: boolean;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  durationMs: number;
  timedOut: boolean;
  truncated: boolean;
  interpreter: string;
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

export async function runPythonCode(
  code: string,
  signal?: AbortSignal,
): Promise<ApiResponse<CodeRunResult>> {
  const response = await requestV1<unknown>('/code/run', 'POST', {
    body: JSON.stringify({ code, language: 'python' }),
    signal,
    // 后端硬超时 10s + kill；前端留足余量，免得看到「请求超时」而不是真实结果
    timeoutMs: 30_000,
  });
  const record = asRecord(response.data) ?? {};
  const exit = record.exit_code;
  return {
    data: {
      ok: record.ok === true,
      stdout: text(record.stdout),
      stderr: text(record.stderr),
      exitCode: typeof exit === 'number' ? exit : null,
      durationMs: typeof record.duration_ms === 'number' ? record.duration_ms : 0,
      timedOut: record.timed_out === true,
      truncated: record.truncated === true,
      interpreter: text(record.interpreter),
    },
    traceId: response.traceId,
  };
}

/** 只有这几种语言标签才给运行按钮；其他语言点了也跑不了，不如不显示。 */
export function isRunnableLang(lang: string): boolean {
  return /^(python|py|python3)$/i.test((lang || '').trim());
}
