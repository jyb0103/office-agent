/** 听写接口：浏览器实时听写不可用时，录完整段交给后端 faster-whisper 兜底。 */
import { asRecord, requestV1 } from '../../../shared/lib/api';
import type { ApiResponse } from '../../../shared/types/api';

export interface DictationMeta {
  /** faster-whisper 实际用的模型名与设备，只在提示里用，不暴露给正文 */
  model?: string;
  device?: string;
  compute_type?: string;
  /** 后端转写耗时（毫秒），用来给「怎么等了这么久」一个解释 */
  elapsed_ms?: number;
  /** 音频时长（秒） */
  duration?: number;
}

export interface DictationResult {
  text: string;
  meta: DictationMeta;
}

export const dictationApi = {
  async transcribe(blob: Blob, signal?: AbortSignal): Promise<ApiResponse<DictationResult>> {
    const form = new FormData();
    // 文件名只用于后端日志与错误提示，不影响解码（ffmpeg 看的是内容）
    const ext = blob.type.includes('ogg') ? 'ogg' : blob.type.includes('mp4') ? 'm4a' : 'webm';
    form.append('file', blob, `dictation.${ext}`);
    const response = await requestV1<unknown>('/dictation', 'POST', {
      body: form,
      signal,
      // CPU 档转 5 分钟录音约两分半，默认 15s 会被误判成超时；5 分钟是前端硬上限
      timeoutMs: 300_000,
    });
    const record = asRecord(response.data) ?? {};
    const meta = asRecord(record.meta) ?? {};
    return {
      data: {
        text: typeof record.text === 'string' ? record.text : '',
        meta: {
          model: typeof meta.model === 'string' ? meta.model : undefined,
          device: typeof meta.device === 'string' ? meta.device : undefined,
          compute_type: typeof meta.compute_type === 'string' ? meta.compute_type : undefined,
          elapsed_ms: typeof meta.elapsed_ms === 'number' ? meta.elapsed_ms : undefined,
          duration: typeof meta.duration === 'number' ? meta.duration : undefined,
        },
      },
      traceId: response.traceId,
    };
  },
};
