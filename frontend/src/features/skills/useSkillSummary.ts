/** 左栏技能摘要：只关心「启用了几个 / 提示词多少字」，读失败就降级为未知。 */
import { useEffect, useState } from 'react';
import { skillsApi } from './api';

export interface SkillSummary {
  enabled: number;
  total: number;
  promptChars: number;
  status: 'loading' | 'ready' | 'error';
}

export function useSkillSummary(): SkillSummary {
  const [summary, setSummary] = useState<SkillSummary>({
    enabled: 0,
    total: 0,
    promptChars: 0,
    status: 'loading',
  });

  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    skillsApi
      .list(controller.signal)
      .then((response) => {
        if (!alive) return;
        setSummary({
          enabled: response.data.skills.filter((skill) => skill.enabled).length,
          total: response.data.skills.length,
          promptChars: response.data.prompt_chars,
          status: 'ready',
        });
      })
      .catch(() => {
        if (!alive) return;
        setSummary((current) => ({ ...current, status: 'error' }));
      });
    return () => {
      alive = false;
      controller.abort();
    };
  }, []);

  return summary;
}
