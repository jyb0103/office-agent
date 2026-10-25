/** 技能状态：列表 + 启停 + 删除 + 导入（输入框的技能弹层与技能页共用同一套动作）。 */
import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { skillsApi } from './api';
import type { SkillItem } from './api';

export interface SkillsState {
  items: SkillItem[];
  promptChars: number;
  status: 'loading' | 'ready' | 'error';
  error: string | null;
  /** 正在启停/删除的那一个（按钮转圈用） */
  busyName: string | null;
  notice: string | null;
  reload: () => void;
  toggle: (name: string, enabled: boolean) => Promise<void>;
  remove: (name: string) => Promise<void>;
  importFile: (file: File) => Promise<void>;
  dismissNotice: () => void;
}

export function useSkills(): SkillsState {
  const [items, setItems] = useState<SkillItem[]>([]);
  const [promptChars, setPromptChars] = useState(0);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [error, setError] = useState<string | null>(null);
  const [busyName, setBusyName] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setStatus((current) => (current === 'ready' ? current : 'loading'));
    try {
      const response = await skillsApi.list(signal);
      setItems(response.data.skills);
      setPromptChars(response.data.prompt_chars);
      setError(null);
      setStatus('ready');
    } catch (cause) {
      if (signal?.aborted) return;
      setError(errorMessage(cause));
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 3500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const toggle = useCallback(async (name: string, enabled: boolean) => {
    setBusyName(name);
    try {
      const response = await skillsApi.setEnabled(name, enabled);
      setItems((current) =>
        current.map((item) => (item.name === name ? { ...item, enabled } : item)),
      );
      setPromptChars(response.data.prompt_chars);
    } catch (cause) {
      setNotice(`操作失败：${errorMessage(cause)}`);
    } finally {
      setBusyName(null);
    }
  }, []);

  const remove = useCallback(
    async (name: string) => {
      setBusyName(name);
      try {
        await skillsApi.deleteSkill(name);
        setItems((current) => current.filter((item) => item.name !== name));
        setNotice(`已删除「${name}」`);
        // 删掉的技能不再进提示词，字数得重新读一次
        await load();
      } catch (cause) {
        setNotice(`删除失败：${errorMessage(cause)}`);
      } finally {
        setBusyName(null);
      }
    },
    [load],
  );

  const importFile = useCallback(
    async (file: File) => {
      setBusyName('__import__');
      try {
        const response = await skillsApi.importSkill(file);
        setNotice(`已导入「${response.data.name}」`);
        await load();
      } catch (cause) {
        setNotice(`导入失败：${errorMessage(cause)}`);
      } finally {
        setBusyName(null);
      }
    },
    [load],
  );

  return {
    items,
    promptChars,
    status,
    error,
    busyName,
    notice,
    reload: () => void load(),
    toggle,
    remove,
    importFile,
    dismissNotice: () => setNotice(null),
  };
}
