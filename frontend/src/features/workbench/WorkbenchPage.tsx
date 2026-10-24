import { useEffect, useRef, useState } from 'react';
import { FEATURE_FLAGS } from '../../shared/config/feature-flags';
import { defaultFormatForUploads } from '../../shared/config/output-formats';
import { isMockMode } from '../../shared/config/runtime';
import { Badge } from '../../shared/ui/primitives';
import { AuditDrawer } from '../audit';
import { SessionList } from '../sessions';
import { ChatStream } from './components/ChatStream';
import { Composer } from './components/Composer';
import { EmptyState } from './components/EmptyState';
import { RightPanel } from './components/RightPanel';
import { RunSummaryCard } from './components/RunSummaryCard';
import { StatusBar } from './components/StatusBar';
import { useWorkbench } from './state/useWorkbench';
import type { WorkbenchStatus } from './state/workbench';
import type { OutputFormat } from '../../shared/config/output-formats';
import type { TaskTemplate } from '../../shared/config/templates';
import type { BadgeTone } from '../../shared/ui/primitives';
import type { ChangeEvent } from 'react';

const STATUS_META: Record<WorkbenchStatus, { label: string; tone: BadgeTone; pulse?: boolean }> = {
  idle: { label: '空闲', tone: 'neutral' },
  streaming: { label: '运行中', tone: 'brand', pulse: true },
  waiting_approval: { label: '等待审批', tone: 'warn', pulse: true },
  done: { label: '已完成', tone: 'ok' },
  error: { label: '出错', tone: 'danger' },
};

export function WorkbenchPage() {
  const controller = useWorkbench();
  const { state } = controller;
  const [draft, setDraft] = useState('');
  // <1024px 默认收起右栏（转为抽屉），桌面默认展开
  const [rightOpen, setRightOpen] = useState(
    () => typeof window === 'undefined' || window.innerWidth >= 1024,
  );
  // 断位跟踪：桌面渲染常驻侧栏，移动端渲染抽屉；两者只挂载一份，避免重复控件
  const [isDesktop, setIsDesktop] = useState(
    () => typeof window === 'undefined' || window.matchMedia('(min-width: 1024px)').matches,
  );
  // 产物格式：未手动改选时始终跟随首个上传素材；用户改选后以用户为准
  const [outputFormat, setOutputFormat] = useState<OutputFormat>(() =>
    defaultFormatForUploads(state.uploads),
  );
  const [formatTouched, setFormatTouched] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (formatTouched) return;
    setOutputFormat(defaultFormatForUploads(state.uploads));
  }, [state.uploads, formatTouched]);

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const query = window.matchMedia('(min-width: 1024px)');
    const onChange = () => setIsDesktop(query.matches);
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  const statusMeta = STATUS_META[state.status];
  const isMock = isMockMode();

  const submit = () => {
    const text = draft;
    if (!text.trim() || controller.inputDisabled) return;
    setDraft('');
    void controller.sendMessage(text, outputFormat);
  };

  const applyTemplate = (template: TaskTemplate) => {
    setDraft(template.prompt);
    textareaRef.current?.focus();
  };

  const onUploadInput = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files;
    if (files && files.length > 0) {
      void controller.uploadFiles(Array.from(files));
    }
    event.target.value = '';
  };

  const canAudit = state.threadId !== null && (state.usage !== null || state.artifacts.length > 0);

  const rightPanel = (
    <RightPanel
      approvals={state.approvals}
      artifacts={state.artifacts}
      onDecision={(approvalId, decision) => void controller.submitApproval(approvalId, decision)}
      onLoadArtifactMeta={(artifactId) => void controller.loadArtifactMeta(artifactId)}
    />
  );

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-canvas text-ink">
      <StatusBar
        health={state.health}
        mode={state.mode}
        isMockMode={isMock}
        degraded={state.degraded}
        connection={state.connection}
        runError={state.runError}
        notice={state.notice}
        onRetryRun={() => controller.retryRun(outputFormat)}
        onRetryHealth={() => void controller.checkHealth()}
        onDismissNotice={controller.dismissNotice}
        rightOpen={rightOpen}
        onToggleRightPanel={() => setRightOpen((value) => !value)}
        auditEnabled={FEATURE_FLAGS.audit}
        canAudit={canAudit}
        onOpenAudit={() => void controller.openAudit()}
      />

      <div className="flex min-h-0 flex-1">
        <div className="hidden md:flex">
          <SessionList
            sessions={state.sessions}
            sessionsStatus={state.sessionsStatus}
            sessionsError={state.sessionsError}
            activeThreadId={state.threadId}
            total={state.sessionsMeta.total}
            page={state.sessionsMeta.page}
            pageSize={state.sessionsMeta.pageSize}
            onNew={controller.newThread}
            onSelect={(threadId) => void controller.selectThread(threadId)}
            onRetry={() => void controller.loadSessions()}
            onTemplate={applyTemplate}
            onRename={(threadId, title) => void controller.renameThread(threadId, title)}
            onTogglePin={(threadId, pinned) => void controller.toggleThreadPin(threadId, pinned)}
            onDelete={(threadId) => void controller.deleteThread(threadId)}
            onPage={(page) => controller.goToSessionsPage(page)}
          />
        </div>

        <main className="flex min-w-0 flex-1 flex-col bg-canvas">
          <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line bg-surface/70 px-5 backdrop-blur">
            <span className="truncate text-mini font-semibold text-ink">
              {state.threadTitle || '新的会话'}
            </span>
            <Badge tone={statusMeta.tone} dot={statusMeta.pulse}>
              {statusMeta.label}
            </Badge>
            <div className="ml-auto flex min-w-0 items-center gap-2 text-caption text-faint">
              {state.runId ? (
                <span className="hidden truncate font-mono lg:inline" title={state.runId}>
                  {state.runId}
                </span>
              ) : null}
              {state.model ? <span className="hidden xl:inline">model: {state.model}</span> : null}
              {state.uploads.length > 0 ? <span>{state.uploads.length} 个素材</span> : null}
              {state.artifacts.length > 0 ? <span>{state.artifacts.length} 个产物</span> : null}
            </div>
          </div>

          <ChatStream
            items={state.timeline}
            status={state.status}
            emptyState={
              <EmptyState
                onUploadRequest={() => uploadInputRef.current?.click()}
                onTemplate={applyTemplate}
              />
            }
          />

          {state.usage ? (
            <div className="mx-auto w-full max-w-[51.25rem] shrink-0 px-gutter pt-1">
              <RunSummaryCard
                usage={state.usage}
                artifactCount={state.artifacts.length}
                auditEnabled={FEATURE_FLAGS.audit}
                onOpenAudit={() => void controller.openAudit()}
              />
            </div>
          ) : null}

          <Composer
            value={draft}
            onChange={setDraft}
            onSubmit={submit}
            onStop={controller.stopRun}
            onUploadFiles={(files) => void controller.uploadFiles(files)}
            uploads={state.uploads}
            onRemoveUpload={controller.removeUpload}
            disabled={controller.inputDisabled}
            isStreaming={controller.isStreaming}
            waitingApproval={state.status === 'waiting_approval'}
            onOpenApproval={() => setRightOpen(true)}
            outputFormat={outputFormat}
            onOutputFormatChange={(format) => {
              setFormatTouched(true);
              setOutputFormat(format);
            }}
            model={state.model}
            isMock={isMock}
            textareaRef={textareaRef}
          />
        </main>

        {rightOpen && isDesktop ? (
          <aside className="hidden w-panel shrink-0 border-l border-line bg-surface lg:flex lg:flex-col">
            {rightPanel}
          </aside>
        ) : null}
      </div>

      {/* <1024px：右栏转抽屉（与桌面侧栏只挂载一份） */}
      {rightOpen && !isDesktop ? (
        <div className="fixed inset-0 z-40 flex justify-end lg:hidden">
          <button
            type="button"
            aria-label="关闭右栏"
            className="absolute inset-0 cursor-default bg-[#101828]/35 backdrop-blur-[1px]"
            onClick={() => setRightOpen(false)}
          />
          <div className="relative flex h-full w-panel max-w-[92vw] flex-col border-l border-line bg-surface shadow-pop">
            {rightPanel}
          </div>
        </div>
      ) : null}

      <AuditDrawer
        audit={state.audit}
        onClose={controller.closeAudit}
        onRetry={() => void controller.openAudit()}
      />

      {/* 空状态里的「上传素材」入口复用同一个上传方法 */}
      <input
        ref={uploadInputRef}
        type="file"
        accept=".docx,.txt,.md,.csv,.pdf,.xlsx"
        multiple
        className="hidden"
        onChange={onUploadInput}
      />
    </div>
  );
}
