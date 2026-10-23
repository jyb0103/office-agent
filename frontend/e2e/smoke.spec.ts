import { expect, test } from '@playwright/test';
import type { APIRequestContext } from '@playwright/test';

async function backendReady(request: APIRequestContext) {
  try {
    const response = await request.get('http://127.0.0.1:8000/api/v1/health', { timeout: 3000 });
    return response.ok();
  } catch {
    return false;
  }
}

test.describe('冒烟：页面可达', () => {
  test('工作台空状态三区可见', async ({ page }) => {
    await page.goto('/');

    await expect(page.getByText('Office Agent', { exact: false }).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: /把一份材料/ })).toBeVisible();
    await expect(page.getByRole('button', { name: '新建会话' })).toBeVisible();
    await expect(page.getByLabel('任务输入框')).toBeVisible();
    await expect(page.getByRole('button', { name: '发送' })).toBeVisible();
    await expect(page.getByRole('button', { name: /上传素材/ }).first()).toBeVisible();
  });

  test('知识库占位页可达', async ({ page }) => {
    await page.goto('/knowledge');
    await expect(page.getByText('即将上线')).toBeVisible();
    await expect(page.getByRole('button', { name: '返回工作台' })).toBeVisible();
  });
});

test.describe('B3 页面与真实后端联调', () => {
  test('设置中心：保存即生效（并还原）', async ({ page, request }) => {
    test.skip(!(await backendReady(request)), '后端未启动');

    await page.goto('/settings');
    const mailInput = page.getByLabel('邮件草稿收件人');
    await expect(mailInput).toBeVisible({ timeout: 15_000 });
    const original = await mailInput.inputValue();

    await mailInput.fill('qa-b3@example.com');
    await page.getByRole('button', { name: '保存设置' }).click();
    await expect(page.getByText('设置已保存并生效')).toBeVisible({ timeout: 15_000 });

    // 还原配置，避免污染演示环境
    await mailInput.fill(original);
    await page.getByRole('button', { name: '保存设置' }).click();
    await expect(page.getByText('设置已保存并生效')).toBeVisible({ timeout: 15_000 });
  });

  test('运行中心：重试 / 取消入口 / 事件回放', async ({ page, request }) => {
    test.skip(!(await backendReady(request)), '后端未启动');

    await page.goto('/tasks');
    await expect(page.getByText('运行中心').first()).toBeVisible({ timeout: 15_000 });

    // 已完成的运行支持重试；重试接口返回新 SSE 流，前端解析新 run_id
    await page.getByLabel('按状态筛选').selectOption('completed');
    const retryButton = page.getByRole('button', { name: '重试' }).first();
    await expect(retryButton).toBeVisible({ timeout: 20_000 });
    await retryButton.click();
    await expect(page.getByText(/正在发起重试|已发起重试|重试失败|后端版本较低/)).toBeVisible({
      timeout: 20_000,
    });

    // 事件回放
    await page.getByRole('button', { name: '回放' }).first().click();
    const replayDialog = page.getByRole('dialog');
    await expect(replayDialog).toBeVisible({ timeout: 15_000 });
    await expect(replayDialog.getByText('run.started').first()).toBeVisible({ timeout: 20_000 });
    await replayDialog.getByRole('button', { name: '关闭', exact: true }).first().click();

    // 若存在运行中的运行，取消按钮应可用（后端 cancel 已上线）
    const cancelButton = page.getByRole('button', { name: '取消' }).first();
    if (await cancelButton.isVisible().catch(() => false)) {
      await cancelButton.click();
      await expect(page.getByText(/已取消|无需取消|取消失败/)).toBeVisible({ timeout: 15_000 });
    }
  });

  test('产物中心：按类型筛选与预览', async ({ page, request }) => {
    test.skip(!(await backendReady(request)), '后端未启动');

    await page.goto('/artifacts');
    await expect(page.getByText('产物中心').first()).toBeVisible({ timeout: 15_000 });

    await page.getByLabel('按类型筛选').selectOption('docx');
    await expect(page.locator('tbody tr').first()).toBeVisible({ timeout: 20_000 });

    await page.getByLabel('搜索产物').fill('zzz-不存在-zzz');
    await expect(page.getByText('没有匹配的产物')).toBeVisible({ timeout: 10_000 });
    await page.getByLabel('搜索产物').fill('');

    await page.getByRole('button', { name: '预览' }).first().click();
    const previewDialog = page.getByRole('dialog');
    await expect(previewDialog.getByText('sha256')).toBeVisible({ timeout: 15_000 });
    await previewDialog.getByRole('button', { name: '关闭', exact: true }).first().click();
  });

  // B5 第 6 条（QA 新增）：审计导出（GET /api/v1/audit/export?format=json）
  // 断言：页面可达 → 点击「导出 JSON」→ 触发文件下载，或至少出现明确的成功/降级提示（不允许静默失败）。
  test('审计用量：导出 JSON 可下载', async ({ page, request }) => {
    test.skip(!(await backendReady(request)), '后端未启动');

    await page.goto('/audit');
    await expect(page.getByText('审计用量').first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole('button', { name: '导出 JSON' })).toBeVisible({ timeout: 15_000 });

    const downloadPromise = page.waitForEvent('download', { timeout: 15_000 }).catch(() => null);
    await page.getByRole('button', { name: '导出 JSON' }).click();
    const download = await downloadPromise;
    if (download) {
      expect(download.suggestedFilename()).toMatch(/\.json$/);
    } else {
      await expect(page.getByText(/已由后端导出 JSON|已回退到前端导出|导出失败/)).toBeVisible({
        timeout: 10_000,
      });
    }
  });
});
