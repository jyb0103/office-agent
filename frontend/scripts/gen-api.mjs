/**
 * 从后端 OpenAPI 生成前端类型（禁止手改 generated 目录）。
 *
 * 优先级：
 *   1. OPENAPI_URL 环境变量；
 *   2. /api/v1/openapi.json（B1 之后的新契约）；
 *   3. /openapi.json（兼容旧契约）。
 *
 * 后端未就绪时给出明确提示并以非 0 退出，不产生半成品文件。
 */
import { writeFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';
import openapiTS, { astToString } from 'openapi-typescript';

const OUT_DIR = path.resolve('src/shared/api/generated');
const OUT_FILE = path.join(OUT_DIR, 'schema.d.ts');

const candidates = [
  process.env.OPENAPI_URL,
  'http://127.0.0.1:8000/api/v1/openapi.json',
  'http://127.0.0.1:8000/openapi.json',
].filter(Boolean);

async function findSpec() {
  for (const url of candidates) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(4000) });
      if (!response.ok) continue;
      const payload = await response.json();
      if (payload && typeof payload === 'object' && 'openapi' in payload) {
        return { url, spec: payload };
      }
    } catch {
      // 试下一个候选
    }
  }
  return null;
}

const found = await findSpec();
if (!found) {
  console.error(
    [
      '',
      '✗ 未找到可用的 OpenAPI 文档。',
      '  请先启动后端（默认 http://127.0.0.1:8000），或指定：',
      '    OPENAPI_URL=http://127.0.0.1:8000/openapi.json npm run gen:api',
      '',
    ].join('\n'),
  );
  process.exit(1);
}

console.log(`→ 生成类型 ← ${found.url}（OpenAPI ${found.spec.openapi}）`);

const ast = await openapiTS(found.spec);
const output = astToString(ast);

if (!output.trim()) {
  console.error('✗ 生成结果为空，未写入文件');
  process.exit(1);
}

mkdirSync(OUT_DIR, { recursive: true });
writeFileSync(OUT_FILE, output, 'utf8');
console.log(`✓ 已生成 ${path.relative(process.cwd(), OUT_FILE)}（请勿手改）`);
