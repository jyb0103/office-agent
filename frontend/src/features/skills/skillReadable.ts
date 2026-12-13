/**
 * 技能正文的「可读化」（职责）：把写给模型的 SKILL.md 转成用户能读的正文。
 *
 * SKILL.md 是执行说明——里面有代码块、函数名、字段名、工具标识符，还常带
 * 「线上事故」「库怎么调」这类实现细节。原样铺进详情弹窗，等于把内部实现摊给用户看：
 * 满屏英文标识符、代码块占掉半屏、正文一堵墙。这里做三件事：
 *
 * 1. 丢掉代码块与表格（表格里几乎都是函数签名，我们的轻量 Markdown 也排不了表格）；
 * 2. 行内代码只保留中文；整段几乎全是标识符的段落直接不要；
 * 3. 清掉删词后留下的空括号、孤立符号与多余空行。
 *
 * 只改「怎么展示」，不动原文与技能本身；取不到的段落宁可不显示，也不猜。
 */

export interface SkillSection {
  id: string;
  title: string;
  level: number;
  body: string;
}

const CJK = /[\u4e00-\u9fa5]/;

/**
 * 按句处理：只要一句里提到代码/标识符，整句不进界面。
 *
 * 不采用「把代码挖掉、留下半句」的做法——删掉 `write_grid` 之后，
 * 「收的是一个二维矩阵……」就没了主语，读者反而更糊涂。宁可少一句，不留病句。
 */
function readableSentence(text: string): string {
  const kept = text
    .split(/(?<=[。！？；])/)
    .map((piece) => piece.trim())
    .filter((piece) => {
      if (!piece) return false;
      if (/`[^`\n]*`/.test(piece)) return false;
      return (piece.match(/[\u4e00-\u9fa5]/g) ?? []).length >= 2;
    })
    .join('')
    .trim();
  // 粗体标记被句号切开时会落单：成对的留给 Markdown，落单的直接删
  const boldMarks = (kept.match(/\*\*/g) ?? []).length;
  return boldMarks % 2 === 0 ? kept : kept.replace(/\*\*/g, '');
}

/** 删词之后的收尾：空括号、并列的分隔符、行尾多余空格。 */
function tidy(text: string): string {
  return text
    .replace(/[（(][\s/、+＋|\-]*[)）]/g, '')
    .replace(/[+＋]\s*([，。；、])/g, '$1')
    .replace(/([，、；])\s*([，、；])/g, '$2')
    // 中文行之间残留的空格（Markdown 软换行会带一个空格进来）：中文与中文之间不该有空格。
    // 只收行内空格，不能把换行也吃掉——否则标题会和下一段粘成一行。
    .replace(/(?<=[\u4e00-\u9fa5，。；：、！？）」』）])[ \t]+(?=[\u4e00-\u9fa5（「『])/g, '')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/[ \t]+([，。；：、！？])/g, '$1')
    .replace(/([，。；：、])\1+/g, '$1')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/**
 * 正文可读化：代码块 / 表格整块丢掉，代码密集的句子整句丢掉，其余做行内清理。
 */
export function readableSkillBody(markdown: string): string {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const out: string[] = [];
  let paragraph: string[] = [];
  let inFence = false;

  const flushParagraph = () => {
    if (paragraph.length === 0) return;
    const cleaned = readableSentence(paragraph.join(''));
    if (cleaned) out.push(cleaned);
    paragraph = [];
  };

  /** 硬换行的两行接起来：两边都是中文就直接相连，否则补一个空格 */
  const joinSoftWrap = (current: string[], next: string) => {
    const tail = current[current.length - 1] ?? '';
    const lastChar = tail.slice(-1);
    const nextChar = next.slice(0, 1);
    if (CJK.test(lastChar) && (CJK.test(nextChar) || /[（「『]/.test(nextChar))) {
      current[current.length - 1] = tail + next;
      return;
    }
    current.push(next);
  };

  for (const line of lines) {
    const trimmed = line.trim();
    if (/^(```|~~~)/.test(trimmed)) {
      inFence = !inFence;
      flushParagraph();
      continue;
    }
    if (inFence) continue;
    // 表格整块跳过：技能里的表格几乎都是「字段 / 函数 / 预设名」的对照
    if (trimmed.startsWith('|')) {
      flushParagraph();
      continue;
    }
    if (trimmed.startsWith('<!--')) continue;
    if (trimmed === '') {
      flushParagraph();
      out.push('');
      continue;
    }
    // 标题与列表项各占一行，不和段落混在一起
    if (/^#{1,6}\s+/.test(trimmed)) {
      flushParagraph();
      out.push(line);
      continue;
    }
    const listItem = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(line);
    if (listItem) {
      flushParagraph();
      const body = readableSentence(listItem[3] ?? '');
      if (body) out.push(`${listItem[1] ?? ''}${listItem[2] ?? '-'} ${body}`);
      continue;
    }
    // 列表项的续行（比条目缩进更深的普通文字）并回上一条：
    // 否则会变成「一个圆点 + 一句没头没尾的段落」，看着像排版坏了
    if (/^\s{2,}\S/.test(line)) {
      const last = out[out.length - 1];
      if (last !== undefined && /^\s*([-*+]|\d+[.)])\s+/.test(last)) {
        const body = readableSentence(trimmed);
        if (body) out[out.length - 1] = `${last}${body}`;
        continue;
      }
    }
    // 普通段落：先攒着，遇到空行/标题/列表再合成一段
    if (paragraph.length === 0) paragraph.push(trimmed);
    else joinSoftWrap(paragraph, trimmed);
  }
  flushParagraph();

  return tidy(out.join('\n'));
}

/**
 * 按 Markdown 标题切段；正文开头那句「# 技能：XXX」与弹窗标题重复，丢掉。
 */
export function splitSkillSections(content: string, identity: string[]): SkillSection[] {
  const sections: SkillSection[] = [];
  let buffer: string[] = [];
  let current: SkillSection | null = null;

  const flush = () => {
    if (!current) return;
    sections.push({ ...current, body: buffer.join('\n').trim() });
    buffer = [];
  };

  for (const line of content.split('\n')) {
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (!heading) {
      buffer.push(line);
      continue;
    }
    const level = heading[1]?.length ?? 2;
    const title = (heading[2] ?? '').trim();
    const duplicated =
      level === 1 && sections.length === 0 && identity.some((word) => word && title.includes(word));
    if (duplicated) continue;
    flush();
    current = { id: `skill-sec-${sections.length}`, title, level, body: '' };
  }
  flush();

  if (sections.length === 0) {
    return [{ id: 'skill-sec-0', title: '正文', level: 2, body: content.trim() }];
  }
  return sections;
}
