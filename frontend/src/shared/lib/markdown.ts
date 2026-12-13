/** 轻量 Markdown 块解析（不引入第三方依赖；够 Demo 用：标题/列表/代码/引用/段落）。 */

export type MarkdownBlock =
  | { type: 'paragraph'; text: string }
  | { type: 'heading'; level: number; text: string }
  | { type: 'code'; lang: string; code: string }
  | { type: 'list'; ordered: boolean; items: string[] }
  | { type: 'quote'; text: string }
  | { type: 'divider' };

const FENCE = /^```(\S*)\s*$/;

export function parseMarkdown(source: string): MarkdownBlock[] {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i] ?? '';

    if (line.trim() === '') {
      i += 1;
      continue;
    }

    // 代码块
    const fence = FENCE.exec(line.trim());
    if (fence) {
      const lang = fence[1] ?? '';
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !(lines[i] ?? '').trim().startsWith('```')) {
        codeLines.push(lines[i] ?? '');
        i += 1;
      }
      i += 1; // 跳过结束围栏
      blocks.push({ type: 'code', lang, code: codeLines.join('\n') });
      continue;
    }

    // 分隔线
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(line.trim())) {
      blocks.push({ type: 'divider' });
      i += 1;
      continue;
    }

    // 标题
    const heading = /^(#{1,6})\s+(.*)$/.exec(line.trim());
    if (heading) {
      blocks.push({ type: 'heading', level: (heading[1] ?? '#').length, text: heading[2] ?? '' });
      i += 1;
      continue;
    }

    // 引用
    if (line.trimStart().startsWith('> ')) {
      const quoteLines: string[] = [];
      while (i < lines.length && (lines[i] ?? '').trimStart().startsWith('> ')) {
        quoteLines.push((lines[i] ?? '').trimStart().slice(2));
        i += 1;
      }
      blocks.push({ type: 'quote', text: quoteLines.join(' ') });
      continue;
    }

    // 列表（同类型的连续条目合成一块）
    const listItem = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(line);
    if (listItem) {
      const ordered = /\d/.test(listItem[2] ?? '');
      const items: string[] = [];
      while (i < lines.length) {
        const match = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(lines[i] ?? '');
        if (!match) break;
        if (/\d/.test(match[2] ?? '') !== ordered) break;
        items.push(match[3] ?? '');
        i += 1;
      }
      blocks.push({ type: 'list', ordered, items });
      continue;
    }

    // 段落：连续非空、非其它块的行
    const paragraphLines: string[] = [];
    while (i < lines.length) {
      const current = lines[i] ?? '';
      if (current.trim() === '') break;
      if (FENCE.test(current.trim())) break;
      if (/^#{1,6}\s+/.test(current.trim())) break;
      if (/^(\s*)([-*+]|\d+[.)])\s+/.test(current)) break;
      if (current.trimStart().startsWith('> ')) break;
      paragraphLines.push(current);
      i += 1;
    }
    blocks.push({ type: 'paragraph', text: paragraphLines.join(' ').trim() });
  }

  // Markdown 的「松散列表」在条目之间有空行，解析时会断成多个 list 块。
  // 若直接逐块渲染，每个 <ol> 都从 1 开始，正文就会变成 1./1./1.。
  // 相邻且同类型的列表合并回一块，编号才连续。
  //
  // 模型还常把来源写成「1. 标题 + 空行 + 裸 URL + 空行 + 1. 下一条」：
  // URL 单独成段会把列表切断，编号又从头开始。这里把夹在两个同类列表之间的
  // 纯 URL 段落收回上一条，既保持编号连续，也不丢链接。
  const standaloneUrl = /^(?:https?:\/\/|www\.)\S+$/i;
  const merged: MarkdownBlock[] = [];
  for (let index = 0; index < blocks.length; index += 1) {
    const block = blocks[index];
    if (!block) continue;
    const last = merged[merged.length - 1];
    const next = blocks[index + 1];
    if (
      block.type === 'paragraph' &&
      standaloneUrl.test(block.text) &&
      last?.type === 'list' &&
      next?.type === 'list' &&
      last.ordered === next.ordered
    ) {
      last.items[last.items.length - 1] = `${last.items[last.items.length - 1] ?? ''}\n${block.text}`;
      continue;
    }
    if (last?.type === 'list' && block.type === 'list' && last.ordered === block.ordered) {
      last.items.push(...block.items);
      continue;
    }
    merged.push(block);
  }

  return merged;
}

/** 行内解析：[text](url)、`code`、**bold**。 */
export type InlineToken =
  | { type: 'text'; text: string }
  | { type: 'code'; text: string }
  | { type: 'strong'; text: string }
  | { type: 'link'; text: string; href: string };

const INLINE_PATTERN =
  /(`([^`]+)`)|(\*\*([^*]+)\*\*)|(\[([^\]]+)\]\(([^)\s]+)\))|((?<!\]\()(?:https?:\/\/|www\.)[^\s<>()]+|(?<![\w@.])(?:[a-z0-9-]+\.)+(?:com|cn|edu|org|net|gov|io|ai|co|top|info|me|xyz)(?:\/[^\s<>()]*)?)/gi;

/**
 * 流式输出时，链接可能正好断在 `[标题](https://…` 中间。
 * 这时先把未闭合的 Markdown 语法收成纯标题，等下一帧拼完整再变蓝可点；
 * 否则用户会在正文里看到一长串原始括号和 URL。
 */
function hideIncompleteLink(text: string): string {
  return text
    .replace(/\[([^\]]+)\](?:\([^)]*)?$/, '$1')
    .replace(/\[([^\]]*)$/, '$1');
}

export function parseInline(text: string, streaming = false): InlineToken[] {
  const source = streaming ? hideIncompleteLink(text) : text;
  const tokens: InlineToken[] = [];
  let lastIndex = 0;
  INLINE_PATTERN.lastIndex = 0;

  let match: RegExpExecArray | null = INLINE_PATTERN.exec(source);
  while (match) {
    if (match.index > lastIndex) {
      tokens.push({ type: 'text', text: source.slice(lastIndex, match.index) });
    }
    if (match[2] != null) {
      tokens.push({ type: 'code', text: match[2] });
    } else if (match[4] != null) {
      tokens.push({ type: 'strong', text: match[4] });
    } else if (match[6] != null && match[7] != null) {
      tokens.push({ type: 'link', text: match[6], href: match[7] });
    } else if (match[8] != null) {
      // 正文里裸写的网址也要能点：模型常把来源写成「www.xxx.edu.cn」，
      // 只染蓝不挂链接，用户点不动就会以为来源是假的。
      const raw = match[8];
      const visible = raw.replace(/[.,;:!?，。；：！？)】]+$/g, '');
      if (visible) {
        tokens.push({
          type: 'link',
          text: visible,
          href: /^https?:\/\//i.test(visible) ? visible : `https://${visible}`,
        });
        const suffix = raw.slice(visible.length);
        if (suffix) tokens.push({ type: 'text', text: suffix });
      }
    }
    lastIndex = INLINE_PATTERN.lastIndex;
    match = INLINE_PATTERN.exec(source);
  }

  if (lastIndex < source.length) {
    tokens.push({ type: 'text', text: source.slice(lastIndex) });
  }
  return tokens;
}
