/**
 * 产物格式（output format）：前端「产物格式」选择器的唯一事实来源。
 *
 * 规则（与后端 backend/app/tools/builtin/doc.py 的 OUTPUT_FORMATS 保持一致）：
 * - 列表第一项默认与首个上传素材同格式（defaultFormatForUploads）；
 * - 其余项为「除素材格式以外」的其他可选格式（orderedFormats）；
 * - 无上传素材时默认 docx。
 */

export const OUTPUT_FORMATS = ['docx', 'pdf', 'xlsx', 'txt'] as const;

export type OutputFormat = (typeof OUTPUT_FORMATS)[number];

export const DEFAULT_OUTPUT_FORMAT: OutputFormat = 'docx';

export const OUTPUT_FORMAT_LABELS: Record<OutputFormat, string> = {
  docx: 'Word 文档（docx）',
  pdf: 'PDF 文档（pdf）',
  xlsx: 'Excel 表格（xlsx）',
  txt: '纯文本（txt）',
};

/** 简短标签（下拉按钮 / 徽标用）。 */
export const OUTPUT_FORMAT_SHORT: Record<OutputFormat, string> = {
  docx: 'docx',
  pdf: 'pdf',
  xlsx: 'xlsx',
  txt: 'txt',
};

/**
 * 中等长度标签：去掉后缀括号，只留看得懂的名字。
 * 给「产物格式」这种折叠行的右侧当前值用——那一行宽度有限，
 * 完整标签（Word 文档（docx））会把左侧的分组名挤成省略号。
 */
export const OUTPUT_FORMAT_COMPACT: Record<OutputFormat, string> = {
  docx: 'Word 文档',
  pdf: 'PDF 文档',
  xlsx: 'Excel 表格',
  txt: '纯文本',
};

export function isOutputFormat(value: string): value is OutputFormat {
  return (OUTPUT_FORMATS as readonly string[]).includes(value);
}

/** 取文件名后缀（不含点，小写）；无后缀返回空串。 */
export function extOfFilename(filename: string): string {
  const match = /\.([a-z0-9]+)$/i.exec(filename.trim());
  return match?.[1] ? match[1].toLowerCase() : '';
}

/**
 * 默认产物格式：与首个上传素材同格式；素材格式不在可选范围时回退 docx。
 */
export function defaultFormatForUploads(uploads: readonly { filename: string }[]): OutputFormat {
  for (const upload of uploads) {
    const ext = extOfFilename(upload.filename);
    if (isOutputFormat(ext)) return ext;
  }
  return DEFAULT_OUTPUT_FORMAT;
}

/**
 * 下拉列表顺序：base 排第一位（通常=素材格式），其余为「除 base 以外」的格式。
 */
export function orderedFormats(base: OutputFormat): OutputFormat[] {
  const rest = OUTPUT_FORMATS.filter((format) => format !== base);
  return [base, ...rest];
}
