/**
 * 模板入口（计划书 6.1：周报 / 纪要 / 文件摘要）。
 * id 放宽为 string：内置模板用语义 id，用户自定义模板用 utpl_ 前缀 id。
 */
export interface TaskTemplate {
  id: string;
  label: string;
  hint: string;
  icon: 'doc' | 'meeting' | 'summary' | 'user';
  prompt: string;
}

export const TASK_TEMPLATES: TaskTemplate[] = [
  {
    id: 'weekly',
    label: '周报',
    hint: '600 字周报草稿',
    icon: 'doc',
    prompt: '把这份材料整理成 600 字周报，输出成 Word 文档',
  },
  {
    id: 'minutes',
    label: '会议纪要',
    hint: '决议与待办',
    icon: 'meeting',
    prompt: '把这份会议记录整理成会议纪要，列出决议和待办事项',
  },
  {
    id: 'summary',
    label: '文件摘要',
    hint: '300 字以内要点',
    icon: 'summary',
    prompt: '总结这份材料的关键要点，控制在 300 字以内',
  },
];
