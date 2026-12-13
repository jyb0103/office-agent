/**
 * 工具（插件）接口：只放启停。
 *
 * 工具清单本身由 `usePlugins` 从 `GET /tools` 读（带启用状态），
 * 这里只负责把「启用 / 停用」写回后端：停用后该工具不再出现在给模型的清单里。
 */
import { asRecord, encodeId, requestV1 } from '../../shared/lib/api';
import type { ApiResponse } from '../../shared/types/api';

export interface ToolToggleResult {
  name: string;
  enabled: boolean;
  /** 当前所有被停用的工具名（后端整体返回，前端不用自己攒） */
  disabled: string[];
}

export const toolsApi = {
  async setEnabled(name: string, enabled: boolean): Promise<ApiResponse<ToolToggleResult>> {
    const response = await requestV1<unknown>(`/tools/${encodeId(name)}`, 'PATCH', {
      body: JSON.stringify({ enabled }),
    });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        name: typeof record.name === 'string' ? record.name : name,
        enabled: record.enabled !== false,
        disabled: Array.isArray(record.disabled)
          ? record.disabled.filter((item): item is string => typeof item === 'string')
          : [],
      },
      traceId: response.traceId,
    };
  },
};
