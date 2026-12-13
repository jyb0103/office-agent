/**
 * 技能详情弹窗的数据：点「查看详细」才去后端要正文，关闭就丢掉。
 *
 * 已添加的技能读 `/skills/{name}/detail`，技能库里的读 `/skills/catalog/{slug}/detail`；
 * 两条路都带上卡片上已有的元信息当兜底——后端少返一个字段时弹窗不至于空着。
 */
import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { skillsApi } from './api';
import type { CatalogSkill, SkillDetail } from './api';

export interface SkillDetailState {
  detail: SkillDetail | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

export function useSkillDetail(target: CatalogSkill | null): SkillDetailState {
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const reload = useCallback(() => setNonce((value) => value + 1), []);

  const name = target?.name ?? '';
  const slug = target?.slug ?? '';
  const installed = target?.installed ?? false;

  useEffect(() => {
    if (!target) {
      setDetail(null);
      setError(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const response = installed
          ? await skillsApi.detail(name, target, controller.signal)
          : await skillsApi.catalogDetail(slug || name, target, controller.signal);
        if (controller.signal.aborted) return;
        setDetail(response.data);
      } catch (cause) {
        if (controller.signal.aborted) return;
        setError(errorMessage(cause));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    })();
    return () => controller.abort();
    // target 每次渲染是新对象，只认它的身份字段
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, slug, installed, nonce]);

  return { detail, loading, error, reload };
}
