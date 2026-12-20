/**
 * 深度思考正文：把后端留下来的推理原文按自然段落铺开。
 *
 * 这里不再复用「思路」的圆点列表，也不给每段挂「推理原文 · N」的节点标签。
 * 展开后应该像主流推理模型的 thinking：一段接一段地分析、比较、提醒自己，
 * 读到的是判断过程，而不是把主对话里的进度句翻成英文再抄一遍。
 */
export interface DeepThoughtProps {
  /** 一段完整的推理原文；段与段之间保留空行。 */
  text: string;
  /** 这一轮还在跑：末尾留一个很轻的「正在继续」。 */
  active?: boolean;
}

export function DeepThought({ text, active = false }: DeepThoughtProps) {
  const paragraphs = text
    .replace(/\r\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .split(/\n{2,}/)
    .map((part) => part.trim())
    .filter(Boolean);

  if (paragraphs.length === 0) {
    return (
      <p className="text-caption leading-relaxed text-faint">
        这一轮没有留下可读的推理原文。
      </p>
    );
  }

  return (
    <div
      role="region"
      aria-label="深度思考原文"
      className="space-y-1.5 text-[calc(12.4px*var(--font-scale))] leading-[1.7] text-ink-soft"
    >
      {paragraphs.map((paragraph, index) => (
        <p
          key={`${index}-${paragraph.slice(0, 12)}`}
          className={active ? 'deep-thought-line break-words' : 'break-words'}
          // 段与段之间拉开一点：110ms 时几段几乎同时落地，看着还是「啪」的一下；
          // 180ms 才看得出是一段一段往下想的（2026-12-18 用户反馈）。
          style={active ? { animationDelay: `${Math.min(index, 11) * 180}ms` } : undefined}
        >
          {paragraph}
        </p>
      ))}
      {active ? (
        <span className="inline-flex items-center gap-1.5 text-caption text-faint" aria-hidden>
          <span className="h-1 w-1 animate-pulse rounded-full bg-brand" />
          还在往下想
        </span>
      ) : null}
    </div>
  );
}
