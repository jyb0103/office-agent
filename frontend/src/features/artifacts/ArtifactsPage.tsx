import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { errorMessage } from '../../shared/lib/api';
import { saveRemoteFile } from '../../shared/lib/download';
import { formatBytes, formatDateTime } from '../../shared/lib/format';
import { Checkbox } from '../../shared/ui/Checkbox';
import {
  IconChevronDown,
  IconDownload,
  IconExternal,
  IconInbox,
  IconPlus,
  IconRefresh,
  IconRotate,
  IconTrash,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import { Button, Card, CardEmpty, CardError, CardLoading } from '../../shared/ui/primitives';
import { Select } from '../../shared/ui/Select';
import { useSlidingIndicator } from '../../shared/ui/useSlidingIndicator';
import { sessionsApi } from '../sessions';
import { skillsApi, usePlugins } from '../skills';
import { ARTIFACT_TYPES, ARTIFACT_TYPE_LABELS, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import { ExtensionTrash } from './components/ExtensionTrash';
import { RecycleEmpty } from './components/RecycleEmpty';
import { artifactTypeStyle } from './type-style';
import type { ArtifactListData, ArtifactListQuery, TrashItem } from './api';
import type { PreviewTarget } from './components/preview-parse';
import type { ArtifactOut, ThreadOut } from '../../shared/api/types';
import type { TrashSkill } from '../skills';
import type { ReactNode, Ref } from 'react';

type ViewKey = 'active' | 'trash';
/** 回收站里的两类对象：产物是文件，插件/技能是能力；分开回收，判断标准不同。 */
type RecycleMode = 'artifacts' | 'extensions';

/**
 * 类型筛选里有两类值不是「文件格式」，而是「产物从哪来」：
 * - recording：录音/音频素材（后端 type=upload，按扩展名再筛一次）；
 * - meeting：会议纪要类 Word（docx 里按 extra.template=meeting 或文件名再筛一次）。
 * 后端没有这两种聚合类型，所以请求仍走原参数，拉全量再在前端筛、在前端分页——
 * 只对这两类做，普通格式仍是后端分页，数据逻辑不变。
 */
const SPECIAL_FILTERS = {
  recording: { requestType: 'upload', includeUploads: true, label: '录音' },
  meeting: { requestType: 'docx', includeUploads: false, label: '会议摘要' },
} as const;
type SpecialFilter = keyof typeof SPECIAL_FILTERS;
const isSpecialFilter = (value: string): value is SpecialFilter =>
  value === 'recording' || value === 'meeting';
/** 特殊筛选每页向后端要满 100 条（后端 page_size 上限），再按 total 把剩余页拉完。 */
const SPECIAL_FILTER_PAGE_SIZE = 100;

/**
 * 录音 / 会议摘要没有后端聚合类型，只能先拿全量候选再在前端细分。
 * 上传素材已超过 100 条，只拉第一页会漏掉第 2 页以后的录音/纪要，所以按 total 翻完所有页。
 * 普通格式不走这里，仍按当前页向后端要。
 */
async function listAllArtifactsForSpecialFilter(
  query: ArtifactListQuery,
): Promise<ArtifactListData> {
  const first = await artifactsApi.listArtifacts(query);
  const pageSize = Math.max(1, first.data.page_size || SPECIAL_FILTER_PAGE_SIZE);
  const pageCount = Math.ceil(first.data.total / pageSize);
  if (pageCount <= 1) return first.data;
  const rest = await Promise.all(
    Array.from({ length: pageCount - 1 }, (_, index) =>
      artifactsApi.listArtifacts({ ...query, page: index + 2 }),
    ),
  );
  return {
    ...first.data,
    artifacts: [first.data.artifacts, ...rest.map((item) => item.data.artifacts)].flat(),
  };
}

const AUDIO_EXTENSIONS = new Set(['wav', 'mp3', 'm4a', 'aac', 'flac', 'ogg', 'amr', 'wma', 'opus']);

/** 录音筛选：优先看上传时记录的 ext，老数据回退到文件名后缀。 */
function isAudioArtifact(artifact: ArtifactOut): boolean {
  const extra = artifact.extra as { ext?: unknown } | undefined;
  const recorded = typeof extra?.ext === 'string' ? extra.ext.toLowerCase() : '';
  if (AUDIO_EXTENSIONS.has(recorded)) return true;
  const suffix = artifact.filename.split('.').pop()?.toLowerCase() ?? '';
  return AUDIO_EXTENSIONS.has(suffix);
}

/** 会议摘要筛选：模板标记最可靠，早期产物没有模板字段时按文件名认。 */
function isMeetingArtifact(artifact: ArtifactOut): boolean {
  const extra = artifact.extra as { template?: unknown } | undefined;
  if (extra?.template === 'meeting') return true;
  return /会议|纪要|minutes|meeting/i.test(artifact.filename);
}

/**
 * 产物中心：两个分类维度（文档类型 / 会话）+ 分页 + 预览 + 下载 + 回收站。
 *
 * 两个维度能叠加：选「W46 周报」+「PDF」= 那个会话产出的 PDF。
 * - **类型**回答「我要找什么格式的文件」；
 * - **会话**回答「这是哪次对话产出的」——产物本来就按会话归档（后端
 *   `artifacts.thread_id`），跨会话全铺在一屏里时，用户看到的是十几份同名的
 *   《周报.docx》，分不清哪份是哪次改的。
 *
 * 两个维度都做成**收起式的胶囊**（带小箭头，点开才浮出选项面板）：类型十来项、
 * 会话几十条，平铺成两整行会把筛选区顶成半屏，页面看着又乱又挤。收起后一行只占
 * 左侧一小块，当前选中的值写在胶囊上（「类型 PDF」），不展开也知道筛了什么。
 * 顶部「全部产物 / 回收站」这种主视图切换仍独占一整行，排在两个维度下面。
 *
 * 从工作台右栏「查看本会话全部产物」进来时，地址栏带 `?thread=<id>`：会话维度直接
 * 落在那个会话上，列表也只列它的产物。从左侧「产物中心」进来没有参数，就是全部会话。
 */
export function ArtifactsPage() {
  /**
   * 会话维度的事实来源放在地址栏：右栏入口要能深链定位、刷新不丢、也能把链接发给别人。
   * 类型维度留在组件内——它是「这一会儿想看什么格式」，换页/刷新重新选不算问题。
   */
  const [params, setParams] = useSearchParams();
  const threadId = params.get('thread') ?? '';
  const [sessions, setSessions] = useState<ThreadOut[]>([]);
  const [view, setView] = useState<ViewKey>('active');
  const [recycleMode, setRecycleMode] = useState<RecycleMode>('artifacts');
  // 两处分段控件各要一块滑块：主视图（全部产物 / 回收站）与回收站二级（产物 / 插件与技能）
  const { setContainer: setViewSlide, box: viewSlideBox } =
    useSlidingIndicator<HTMLDivElement>(view);
  const { setContainer: setTrashSlide, box: trashSlideBox } =
    useSlidingIndicator<HTMLDivElement>(recycleMode);
  const [type, setType] = useState('');
  /** 哪个维度的选项面板正展开（同一时刻只开一个，两个面板叠在一起会互相挡） */
  const [menu, setMenu] = useState<'type' | 'session' | null>(null);
  const [page, setPage] = useState(1);
  // 每页限量：页面不无限拉长，超出部分经下拉选页浏览
  const pageSize = 12;

  const [artifacts, setArtifacts] = useState<ArtifactOut[]>([]);
  const [total, setTotal] = useState(0);
  const [trash, setTrash] = useState<TrashItem[]>([]);
  const [trashTotal, setTrashTotal] = useState(0);
  const [skillTrash, setSkillTrash] = useState<TrashSkill[]>([]);
  const [skillTrashLoading, setSkillTrashLoading] = useState(false);
  const [skillBusyId, setSkillBusyId] = useState<string | null>(null);
  const pluginsState = usePlugins();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  /** 同一张卡上「恢复」和「彻底删除」各自转自己的圈，不要两个按钮一起转。 */
  const [busyKind, setBusyKind] = useState<'restore' | 'purge' | null>(null);
  // 选择集只覆盖「当前页」：翻页/换筛选自动清空，避免删掉看不见的项
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const [batchBusy, setBatchBusy] = useState(false);
  const [preview, setPreview] = useState<PreviewTarget | null>(null);

  const clearSelection = useCallback(() => setSelected(new Set()), []);

  const toggleOne = useCallback((artifactId: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(artifactId)) next.delete(artifactId);
      else next.add(artifactId);
      return next;
    });
  }, []);

  /**
   * 会话维度要的是「标题 + 该会话有几个产物」，正好是会话列表本来就带的字段
   * （`ThreadOut.artifact_count`），不用为这个维度再加接口。
   * 读失败只是少了一行分类，不该让整页报错——所以吞掉异常。
   */
  const refreshSessions = useCallback(async () => {
    try {
      const response = await sessionsApi.listThreads({ pageSize: 100 });
      setSessions(response.data.threads ?? []);
    } catch {
      // 保持上一次的列表：一次抖动就把整行分类清空，比显示旧数字更让人困惑
    }
  }, []);

  useEffect(() => {
    void refreshSessions();
  }, [refreshSessions]);

  /** 会话 chip：只留有产物的会话（空会话点进去是一片空白，纯噪音）。 */
  const sessionChips = useMemo(() => {
    const withArtifacts = sessions.filter(
      (thread) => thread.artifact_count > 0 || thread.thread_id === threadId,
    );
    return withArtifacts;
  }, [sessions, threadId]);

  /** 深链进来的会话即便不在前 100 条里，也要让用户看到自己「在哪」。 */
  const activeSession = sessionChips.find((thread) => thread.thread_id === threadId) ?? null;

  const switchType = (next: string) => {
    setType(next);
    setPage(1);
    clearSelection();
    // 选完就收：面板浮在列表上，开着会挡住刚筛出来的结果
    setMenu(null);
  };

  /**
   * 切会话：写回地址栏而不是只改 state。
   * 深链要能刷新复现、能发给别人；清成「全部对话」时把参数删掉，回到干净的 /artifacts。
   */
  const switchThread = (next: string) => {
    const search = new URLSearchParams(params);
    if (next) search.set('thread', next);
    else search.delete('thread');
    setParams(search, { replace: true });
    setPage(1);
    clearSelection();
    setMenu(null);
  };

  /**
   * 选中的会话 chip 进了视野才知道「定位成功了」：会话多的时候它可能排在横向滚动条
   * 外面，用户会以为筛选没生效。`block:'nearest'` 保证不会把页面纵向拽动。
   */
  const activeChipRef = useCallback((node: HTMLButtonElement | null) => {
    // jsdom 里没有这个方法（单测环境），别为了一个纯视觉动作把整页炸掉
    if (node && typeof node.scrollIntoView === 'function') {
      node.scrollIntoView({ block: 'nearest', inline: 'center' });
    }
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 2000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  /** 下载：同一份文件点几次都要能落盘，所以每次都重新取 blob 再存（见 shared/lib/download）。 */
  const downloadArtifact = useCallback(async (artifactId: string, filename: string) => {
    try {
      await saveRemoteFile(artifactsApi.artifactDownloadUrl(artifactId), filename);
      setNotice(`已开始下载《${filename}》`);
    } catch (error) {
      setNotice(`下载失败：${errorMessage(error)}`);
    }
  }, []);

  const special = isSpecialFilter(type) ? SPECIAL_FILTERS[type] : null;
  const query = useMemo<ArtifactListQuery>(
    () => ({
      threadId: threadId || undefined,
      type: special ? special.requestType : type || undefined,
      includeUploads: special?.includeUploads || undefined,
      // 特殊类型要拿到全量再在前端筛（按 total 翻完所有页）；普通格式仍按当前页向后端要
      page: special ? 1 : page,
      pageSize: special ? SPECIAL_FILTER_PAGE_SIZE : pageSize,
    }),
    [page, pageSize, special, threadId, type],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      // 回收站数量只是辅助信息：它读失败也不该让整个列表报错
      const [responseData, trashResult] = await Promise.all([
        special
          ? listAllArtifactsForSpecialFilter(query)
          : artifactsApi.listArtifacts(query).then((item) => item.data),
        Promise.resolve()
          .then(() => artifactsApi.listTrash(1, 100))
          .catch(() => null),
      ]);
      // 录音 / 会议摘要：后端只有 upload、docx 两个粗类型，拿到全量后按元数据细分再在前端切页。
      let rows = responseData.artifacts;
      let totalCount = responseData.total;
      if (type === 'recording') {
        rows = rows.filter(isAudioArtifact);
        totalCount = rows.length;
      } else if (type === 'meeting') {
        rows = rows.filter(isMeetingArtifact);
        totalCount = rows.length;
      }
      const visible = special ? rows.slice((page - 1) * pageSize, page * pageSize) : rows;
      setArtifacts(visible);
      setTotal(totalCount);
      setTrash(trashResult?.data.artifacts ?? []);
      setTrashTotal(trashResult?.data.total ?? 0);
      // 列表变化后剔除已不存在的选中项，避免计数虚高
      const live = new Set(visible.map((item) => item.artifact_id));
      setSelected((prev) => {
        if (prev.size === 0) return prev;
        const next = new Set([...prev].filter((id) => live.has(id)));
        return next.size === prev.size ? prev : next;
      });
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, query, special, type]);

  useEffect(() => {
    void load();
  }, [load]);

  /** 技能回收站独立于产物接口；只在页面挂载与操作后刷新，不跟产物分页联动。 */
  const loadSkillTrash = useCallback(async () => {
    setSkillTrashLoading(true);
    try {
      const response = await skillsApi.trash();
      setSkillTrash(response.data);
    } catch (error) {
      setNotice(`技能回收站读取失败：${errorMessage(error)}`);
    } finally {
      setSkillTrashLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSkillTrash();
  }, [loadSkillTrash]);

  /** 刷新按钮：产物、会话 chip、插件目录、技能回收站一起拉，不用用户分别点。 */
  const refreshAll = useCallback(async () => {
    await load();
    void refreshSessions();
    pluginsState.reload();
    await loadSkillTrash();
  }, [load, loadSkillTrash, pluginsState, refreshSessions]);

  const restoreSkill = async (skill: TrashSkill) => {
    setSkillBusyId(skill.id);
    try {
      await skillsApi.restoreTrash(skill.id);
      await loadSkillTrash();
    } catch (error) {
      setNotice(`恢复技能失败：${errorMessage(error)}`);
    } finally {
      setSkillBusyId(null);
    }
  };

  const purgeSkill = async (skill: TrashSkill) => {
    if (!window.confirm(`彻底删除技能「${skill.title}」？删除后无法恢复。`)) return;
    setSkillBusyId(skill.id);
    try {
      await skillsApi.purgeTrash(skill.id);
      await loadSkillTrash();
    } catch (error) {
      setNotice(`彻底删除技能失败：${errorMessage(error)}`);
    } finally {
      setSkillBusyId(null);
    }
  };

  const restorePlugin = async (pluginId: string) => {
    await pluginsState.restorePlugin(pluginId);
  };

  const purgePlugin = async (plugin: { title: string; id: string }) => {
    if (!window.confirm(`彻底删除插件「${plugin.title}」？删除后无法恢复。`)) return;
    await pluginsState.purgePlugin(plugin.id);
  };

  // 删除/筛选后当前页可能越界：收敛到最后一页
  useEffect(() => {
    if (total > 0 && page > Math.max(1, Math.ceil(total / pageSize))) {
      setPage(Math.max(1, Math.ceil(total / pageSize)));
    }
  }, [page, pageSize, total]);

  const activeTrashCount = trashTotal;
  const extensionTrashCount = pluginsState.trashedPlugins.length + skillTrash.length;
  const activeCount =
    view === 'trash'
      ? recycleMode === 'extensions'
        ? extensionTrashCount
        : activeTrashCount
      : total;

  const selectedIds = useMemo(() => {
    // 选择集只覆盖「产物回收」当前页；插件/技能回收用单条操作，不参与批量。
    if (view === 'trash' && recycleMode === 'extensions') return [];
    // 选择集覆盖当前视图（全部产物 / 产物回收）；只算当前页可见的条目，避免删掉看不见的项
    const visible =
      view === 'trash'
        ? trash.map((item) => item.artifact_id)
        : artifacts.map((item) => item.artifact_id);
    return visible.filter((id) => selected.has(id));
  }, [artifacts, recycleMode, selected, trash, view]);
  const currentIds =
    view === 'trash' && recycleMode === 'extensions'
      ? []
      : view === 'trash'
        ? trash.map((item) => item.artifact_id)
        : artifacts.map((item) => item.artifact_id);
  const allSelected = currentIds.length > 0 && selectedIds.length === currentIds.length;
  const partlySelected = selectedIds.length > 0 && !allSelected;

  const toggleAll = () => {
    setSelected(allSelected ? new Set() : new Set(currentIds));
  };

  const removeSelected = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`把选中的 ${selectedIds.length} 个产物移入回收站？之后可以恢复。`)) return;
    setBatchBusy(true);
    try {
      const response = await artifactsApi.deleteArtifacts(selectedIds);
      const { deleted, failed } = response.data;
      // 删除成功不再往页面顶部插整宽提示：那一条会把筛选条整体往下推，
      // 列表自己刷新就是结果。只有失败需要说话。
      if (failed.length > 0) {
        setNotice(`已删除 ${deleted} 个，${failed.length} 个失败：${failed[0]?.message || '未知原因'}`);
      }
      clearSelection();
      // 会话 chip 上的数字来自 artifact_count，删/恢复之后要跟着变，否则「3」永远不动
      await load();
      void refreshSessions();
    } catch (error) {
      setNotice(`批量删除失败：${errorMessage(error)}`);
    } finally {
      setBatchBusy(false);
    }
  };

  /** 回收站批量恢复：逐个调恢复接口，失败只报数，不中断其它条目。 */
  const restoreSelected = async () => {
    if (selectedIds.length === 0) return;
    setBatchBusy(true);
    try {
      const results = await Promise.allSettled(
        selectedIds.map((id) => artifactsApi.restoreArtifact(id)),
      );
      const failed = results.filter((result) => result.status === 'rejected').length;
      // 成功恢复同样不插整宽提示，列表刷新即可；失败才提示。
      if (failed > 0) {
        setNotice(`已恢复 ${selectedIds.length - failed} 个，${failed} 个失败`);
      }
      clearSelection();
      // 会话 chip 上的数字来自 artifact_count，删/恢复之后要跟着变，否则「3」永远不动
      await load();
      void refreshSessions();
    } finally {
      setBatchBusy(false);
    }
  };

  /** 回收站批量彻底删除（不可恢复，二次确认）。 */
  const purgeSelected = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`彻底删除选中的 ${selectedIds.length} 个产物？删除后无法恢复。`)) return;
    setBatchBusy(true);
    try {
      const results = await Promise.allSettled(
        selectedIds.map((id) => artifactsApi.purgeArtifact(id)),
      );
      const failed = results.filter((result) => result.status === 'rejected').length;
      // 彻底删除也一样：成功不插提示条，失败才说。
      if (failed > 0) {
        setNotice(`已删除 ${selectedIds.length - failed} 个，${failed} 个失败`);
      }
      clearSelection();
      // 会话 chip 上的数字来自 artifact_count，删/恢复之后要跟着变，否则「3」永远不动
      await load();
      void refreshSessions();
    } finally {
      setBatchBusy(false);
    }
  };

  const restore = async (item: TrashItem) => {
    setBusyId(item.artifact_id);
    setBusyKind('restore');
    try {
      await artifactsApi.restoreArtifact(item.artifact_id);
      // 成功不插提示条：列表刷新 + 条目回到全部产物就是反馈。
      // 会话 chip 上的数字来自 artifact_count，删/恢复之后要跟着变，否则「3」永远不动
      await load();
      void refreshSessions();
    } catch (error) {
      setNotice(`恢复失败：${errorMessage(error)}`);
    } finally {
      setBusyId(null);
      setBusyKind(null);
    }
  };

  const purge = async (item: TrashItem) => {
    if (!window.confirm(`彻底删除「${item.filename}」？删除后无法恢复。`)) return;
    setBusyId(item.artifact_id);
    setBusyKind('purge');
    try {
      await artifactsApi.purgeArtifact(item.artifact_id);
      // 彻底删除成功也不插整宽提示：条目消失就是结果。
      // 会话 chip 上的数字来自 artifact_count，删/恢复之后要跟着变，否则「3」永远不动
      await load();
      void refreshSessions();
    } catch (error) {
      setNotice(`彻底删除失败：${errorMessage(error)}`);
    } finally {
      setBusyId(null);
      setBusyKind(null);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const viewTabs: { key: ViewKey; label: string; count: number }[] = [
    { key: 'active', label: '全部产物', count: total },
    { key: 'trash', label: '回收站', count: activeTrashCount + extensionTrashCount },
  ];

  /** 胶囊上显示「当前筛的是什么」：收起状态也要能一眼看出筛了没 */
  const typeLabel = type
    ? isSpecialFilter(type)
      ? SPECIAL_FILTERS[type].label
      : (ARTIFACT_TYPE_LABELS[type] ?? type)
    : '全部类型';
  const threadLabel = threadId ? activeSession?.title || '这个会话' : '全部对话';
  const closeMenu = useCallback(() => setMenu(null), []);

  return (
    <PageShell
      title="产物与回收"
      description="Agent 生成的所有产物，以及误删后仍可恢复的文件、插件与技能。产物可按类型和会话筛选、预览、下载；回收站里分成「产物回收」和「插件与技能回收」两种，互不混在一起。"
      actions={
        <Button
          variant="secondary"
          size="sm"
          className="oa-btn-soft"
          aria-label="刷新"
          title="刷新"
          onClick={() => void refreshAll()}
          leading={<IconRefresh size={13} />}
          loading={loading}
        >
          {/* R132：<640 顶栏只留刷新图标，避免 375 下动作区把页面撑出横向滚动 */}
          <span className="max-sm:hidden">刷新</span>
        </Button>
      }
    >
      {/* R51：照搬预览稿 .content —— 纵向排列、块间距 14 */}
      <div className="flex flex-col gap-[14px]">
      {notice ? (
        <div className="rounded-[10px] border border-brand-line bg-brand-soft px-3 py-2 text-[11.5px] text-brand-strong">
          {notice}
        </div>
      ) : null}

      {/* 页面级总概括框（R51 照搬预览稿 .panel.filter-panel）：
          18px 玻璃大面板，padding 12/14，两行间距 10，行间分隔用 line-soft。 */}
      <div className="oa-panel-lg flex flex-col gap-[10px] px-[14px] py-[12px]">
        {/* 两个分类维度收成胶囊：一行、只占左侧一小块，点开才浮出选项面板。
            它们能叠着用（会话 × 类型），所以是两个独立的下拉，不是二选一的开关。 */}
        {view === 'active' ? (
          <div className="flex flex-wrap items-center gap-2">
            <ArtifactTypeMenu
              label="类型"
              value={typeLabel}
              active={Boolean(type)}
              open={menu === 'type'}
              current={type}
              onToggle={() => setMenu(menu === 'type' ? null : 'type')}
              onClose={closeMenu}
              onSelect={switchType}
            />

            {sessionChips.length > 0 ? (
              <FilterMenu
                label="会话"
                value={threadLabel}
                active={Boolean(threadId)}
                open={menu === 'session'}
                onToggle={() => setMenu(menu === 'session' ? null : 'session')}
                onClose={closeMenu}
                widthRem={18}
                stacked
              >
                <FilterChip active={!threadId} onClick={() => switchThread('')} full>
                  全部对话
                </FilterChip>
                {sessionChips.map((thread) => {
                  const active = threadId === thread.thread_id;
                  return (
                    <FilterChip
                      key={thread.thread_id}
                      active={active}
                      onClick={() => switchThread(thread.thread_id)}
                      ref={active ? activeChipRef : undefined}
                      label={thread.title || '未命名会话'}
                      full
                    >
                      <span className="min-w-0 flex-1 truncate">
                        {thread.title || '未命名会话'}
                      </span>
                      {thread.artifact_count > 0 ? (
                        <span className="shrink-0 text-faint tabular-nums">
                          {thread.artifact_count}
                        </span>
                      ) : null}
                    </FilterChip>
                  );
                })}
              </FilterMenu>
            ) : null}
          </div>
        ) : null}

        {/* 主视图切换：全部产物 / 回收站（回收站带条数）。这一行仍独占整宽——
            它是主视图而不是细分类，位置放在两个维度下面，和改造前一样。 */}
        <div
          className={`flex flex-wrap items-center gap-2 ${
            view === 'active' ? 'border-t border-line-soft pt-[10px]' : ''
          }`}
        >
           {/* 视图切换：全部产物 / 回收站（回收站带条数）。
               白底不再挂在选中项上，改由容器里一块绝对定位的滑块承担，
               切换时滑块左右平移过去，而不是「这块灭、那块亮」的硬跳。 */}
          <div
            ref={setViewSlide}
            className="pill-slot relative flex items-center gap-0.5 rounded-[10px] border border-line bg-surface-sunken p-[3px]"
          >
            <span
              aria-hidden
              className={`pill-knob pointer-events-none absolute top-[3px] bottom-[3px] rounded-[7px] bg-surface shadow-card transition-[left,width] duration-[280ms] ease-[cubic-bezier(0.22,0.8,0.28,1)] ${
                viewSlideBox.ready ? 'opacity-100' : 'opacity-0'
              }`}
              style={{ left: viewSlideBox.left, width: viewSlideBox.width }}
            />
            {viewTabs.map((tab) => {
              const active = view === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => {
                    // 切视图时筛选行整块收起；从回收站回到产物时顺手回到「产物回收」，
                    // 避免下次再进来看到的是上次留下的技能回收。
                    setView(tab.key);
                    setMenu(null);
                    clearSelection();
                    if (tab.key === 'active') setRecycleMode('artifacts');
                  }}
                  aria-pressed={active}
                  data-active={active ? 'true' : 'false'}
                  className={`relative z-[1] inline-flex items-center gap-1 rounded-[7px] px-[11px] py-[4px] text-[11.5px] leading-[1.32] transition-colors ${
                    active ? 'font-semibold text-ink' : 'text-muted hover:text-ink'
                  }`}
                >
                  {tab.label}
                  {tab.count > 0 ? <span className="px-[11px]">{tab.count}</span> : null}
                </button>
              );
            })}
          </div>

          {view === 'trash' ? (
            <>
              {/* 二级切换：和上面「全部产物 / 回收站」同一套分段控件语言（浅槽 + 白色滑片），
                  不再一块白底里塞一块淡蓝，两个分段叠在一起时层级才分得清。 */}
              <div
                ref={setTrashSlide}
                className="pill-slot relative flex items-center gap-0.5 rounded-[10px] border border-line bg-surface-sunken p-[3px]"
              >
                <span
                  aria-hidden
                  className={`pill-knob pointer-events-none absolute top-[3px] bottom-[3px] rounded-[7px] bg-surface shadow-card transition-[left,width] duration-[280ms] ease-[cubic-bezier(0.22,0.8,0.28,1)] ${
                    trashSlideBox.ready ? 'opacity-100' : 'opacity-0'
                  }`}
                  style={{ left: trashSlideBox.left, width: trashSlideBox.width }}
                />
                {[
                  { key: 'artifacts' as const, label: '产物回收', count: activeTrashCount },
                  { key: 'extensions' as const, label: '插件与技能回收', count: extensionTrashCount },
                ].map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    aria-pressed={recycleMode === item.key}
                    data-active={recycleMode === item.key ? 'true' : 'false'}
                    onClick={() => {
                      setRecycleMode(item.key);
                      clearSelection();
                      setMenu(null);
                    }}
                    className={`relative z-[1] inline-flex items-center gap-1 rounded-[7px] px-[11px] py-[4px] text-[11.5px] leading-[1.32] transition-colors ${
                      recycleMode === item.key
                        ? 'font-semibold text-ink'
                        : 'text-muted hover:text-ink'
                    }`}
                  >
                    {item.label}
                    {item.count > 0 ? (
                      <span className="px-[11px] tabular-nums">{item.count}</span>
                    ) : null}
                  </button>
                ))}
              </div>
              <span className="text-caption text-faint">
                {recycleMode === 'extensions'
                  ? '删除的插件与技能会先停用，确认不用了再彻底删除'
                  : '删除的产物会在这里保留，随时可以恢复'}
              </span>
            </>
          ) : null}

          <div className="ml-auto flex flex-wrap items-center gap-2">
            {currentIds.length > 0 ? (
              <label
                htmlFor="artifacts-select-all"
                className="flex cursor-pointer select-none items-center gap-1.5 text-[11px] text-faint"
              >
                <Checkbox
                  id="artifacts-select-all"
                  checked={allSelected}
                  indeterminate={partlySelected}
                  onChange={() => toggleAll()}
                  label="全选本页"
                  size="sm"
                />
                全选本页
              </label>
            ) : null}
            {selectedIds.length > 0 ? (
              <>
                <span className="text-caption font-medium text-brand-strong">
                  已选 {selectedIds.length} 项
                </span>
                {view === 'active' ? (
                  <Button
                    variant="danger"
                    size="sm"
                    loading={batchBusy}
                    onClick={() => void removeSelected()}
                    leading={<IconTrash size={13} />}
                  >
                    删除选中
                  </Button>
                ) : (
                  <>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={batchBusy}
                      onClick={() => void restoreSelected()}
                      leading={<IconRotate size={13} />}
                    >
                      恢复选中
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      loading={batchBusy}
                      onClick={() => void purgeSelected()}
                      leading={<IconTrash size={13} />}
                    >
                      彻底删除
                    </Button>
                  </>
                )}
                <Button variant="ghost" size="sm" disabled={batchBusy} onClick={clearSelection}>
                  取消
                </Button>
              </>
            ) : null}
            {currentIds.length > 0 ? (
              <span aria-hidden className="text-[11px] text-faint opacity-60">
                ·
              </span>
            ) : null}
            <span className="text-[11px] text-faint">共 {activeCount} 个</span>
          </div>
        </div>
      </div>

      {loading ? (
        <Card>
          <CardLoading label="正在加载产物…" rows={4} />
        </Card>
      ) : loadError ? (
        <Card>
          <CardError message={loadError} onRetry={() => void load()} />
        </Card>
      ) : view === 'trash' && recycleMode === 'extensions' ? (
        <ExtensionTrash
          plugins={pluginsState.trashedPlugins}
          skills={skillTrash}
          loading={skillTrashLoading || pluginsState.status === 'loading'}
          busyPluginId={pluginsState.busyId}
          busySkillId={skillBusyId}
          onRestorePlugin={(plugin) => void restorePlugin(plugin.id)}
          onPurgePlugin={(plugin) => void purgePlugin(plugin)}
          onRestoreSkill={(skill) => void restoreSkill(skill)}
          onPurgeSkill={(skill) => void purgeSkill(skill)}
        />
      ) : view === 'trash' ? (
        trash.length === 0 ? (
          <RecycleEmpty
            icon={<IconInbox size={16} />}
            label="回收站是空的"
            hint="删除产物后会先放进这里，确认不需要再彻底删除。"
          />
        ) : (
          <div className="grid gap-[13px] sm:grid-cols-2 lg:grid-cols-3">
            {trash.map((item) => {
              const isSelected = selected.has(item.artifact_id);
              const style = artifactTypeStyle(item.type);
              const TypeIcon = style.icon;
              const busyHere = busyId === item.artifact_id;
              return (
                <Card
                  key={item.artifact_id}
                  className={`trash-artifact-card oa-art-card card-lift group relative flex h-full flex-col gap-[9px] overflow-hidden px-[14px] py-[12px] ${
                    isSelected ? 'ring-1 ring-brand-line' : ''
                  }`}
                >
                  {/* hover 时左侧亮一条品牌色细条：一眼看出鼠标停在哪张卡 */}
                  <span
                    aria-hidden
                    className="pointer-events-none absolute inset-y-2.5 left-0 w-[2px] rounded-full bg-brand opacity-0 transition-opacity duration-150 group-hover:opacity-100"
                  />
                  <div className="flex items-start gap-[9px]">
                    <Checkbox
                      checked={isSelected}
                      onChange={() => toggleOne(item.artifact_id)}
                      label={`选择 ${item.filename}`}
                      size="sm"
                      className="mt-[2px]"
                    />
                    <span
                      className={`grid h-[30px] w-[30px] shrink-0 place-items-center rounded-[9px] ${style.tile}`}
                    >
                      <TypeIcon size={15} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div
                        className="truncate text-[12.5px] leading-[1.28] font-semibold text-ink"
                        title={item.filename}
                      >
                        {item.filename}
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-[6px] gap-y-1 text-[10.5px] leading-[1.3] text-faint">
                        <span className="inline-flex items-center rounded-[6px] border border-brand-line bg-brand-soft px-[7px] py-[2px] text-[10px] leading-[1.3] font-medium whitespace-nowrap text-brand">
                          {ARTIFACT_TYPE_LABELS[item.type] ?? item.type}
                        </span>
                        <span className="tabular-nums">{formatBytes(item.size)}</span>
                        <span aria-hidden>·</span>
                        <span>
                          删除于 {item.deleted_at ? formatDateTime(item.deleted_at) : '未知时间'}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="mt-auto flex items-center justify-end gap-[6px]">
                    <Button
                      variant="secondary"
                      size="sm"
                      className="oa-mini-btn oa-mini-btn-soft hover-lift-pill active:scale-[0.97]"
                      loading={busyHere && busyKind === 'restore'}
                      disabled={busyHere && busyKind !== 'restore'}
                      onClick={() => void restore(item)}
                      leading={<IconRotate size={11} />}
                      title="恢复到全部产物"
                    >
                      恢复
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      className="oa-mini-btn active:scale-[0.97]"
                      loading={busyHere && busyKind === 'purge'}
                      disabled={busyHere && busyKind !== 'purge'}
                      onClick={() => void purge(item)}
                      leading={<IconTrash size={11} />}
                      title="永久删除，不可恢复"
                    >
                      彻底删除
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        )
      ) : artifacts.length === 0 ? (
        <Card>
          {threadId || type ? (
            <CardEmpty
              label="没有符合条件的产物"
              hint={
                type === 'recording'
                  ? '把录音传进工作台后，音频素材会出现在这里'
                  : type === 'meeting'
                    ? '用「会议纪要」技能生成后，Word 稿会出现在这里'
                    : '换一个类型，或把会话切回「全部对话」看看'
              }
            />
          ) : (
            <CardEmpty label="还没有产物" hint="在工作台完成一次运行后，生成的文档会出现在这里" />
          )}
        </Card>
      ) : (
        <>
          <div className="grid gap-[13px] sm:grid-cols-2 lg:grid-cols-3">
            {artifacts.map((artifact) => {
              const isSelected = selected.has(artifact.artifact_id);
              // 类型色不是装饰：Word 蓝 / Excel 绿 / PDF 红 / PPT 橙 / MD 紫，
              // 12 张卡扫下来先靠左上角这块颜色分类型，再读文件名。
              const style = artifactTypeStyle(artifact.type);
              const TypeIcon = style.icon;
              return (
                <Card
                  key={artifact.artifact_id}
                  // hover 要一眼看出来：边框变品牌色 + 阴影加深 + 轻微上浮（见 tokens.css .card-lift）
                  // h-full + flex-col：同一排卡片文件名长短不同，操作行不在一条水平线上，
                  // 眼睛扫过去会以为按钮对不上号。mt-auto 把操作行压到卡底对齐。
                  // R51 照搬预览稿 .card.art-card：padding 12/14，纵向 gap 9。
                  className={`oa-art-card card-lift flex h-full flex-col gap-[9px] px-[14px] py-[12px] ${isSelected ? 'ring-1 ring-brand-line' : ''}`}
                >
                  <div className="flex items-start gap-[9px]">
                    <Checkbox
                      checked={isSelected}
                      onChange={() => toggleOne(artifact.artifact_id)}
                      label={`选择 ${artifact.filename}`}
                      size="sm"
                      className="mt-[2px]"
                    />
                    <span
                      className={`grid h-[30px] w-[30px] shrink-0 place-items-center rounded-[9px] ${style.tile}`}
                    >
                      <TypeIcon size={15} />
                    </span>
                    <div className="min-w-0 flex-1">
                      {/* 文件名可点开预览：右栏产物行就是点名字看内容，
                          产物页这边点了没反应，两处手感对不上。
                          R51：单行省略（预览稿 .art-name nowrap ellipsis），完整名走 title。 */}
                      <button
                        type="button"
                        onClick={() => setPreview(artifact)}
                        title={artifact.filename}
                        className="block w-full truncate rounded-[4px] text-left text-[12.5px] leading-[1.28] font-semibold whitespace-nowrap text-ink transition-colors hover:text-brand-strong focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brand-line"
                      >
                        {artifact.filename}
                      </button>
                      {/* 4 列之后卡片只有 297px：把「大小 · 时间」锁成一块，
                          换行就整块下去，不会把「·」单吊在行尾 */}
                      <div className="mt-1 flex flex-wrap items-center gap-x-[6px] gap-y-1 text-[10.5px] leading-[1.3] text-faint">
                        <span className="inline-flex items-center rounded-[6px] border border-brand-line bg-brand-soft px-[7px] py-[2px] text-[10px] leading-[1.3] font-medium whitespace-nowrap text-brand">
                          {type === 'recording'
                            ? '录音'
                            : type === 'meeting'
                              ? '会议摘要'
                              : (ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type)}
                        </span>
                        <span className="whitespace-nowrap tabular-nums">
                          {formatBytes(artifact.size)} · 创建于 {formatDateTime(artifact.created_at)}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="mt-auto flex items-center gap-[6px]">
                    <Button
                      variant="secondary"
                      size="sm"
                      className="oa-mini-btn oa-mini-btn-soft oa-hover-layer"
                      onClick={() => void downloadArtifact(artifact.artifact_id, artifact.filename)}
                      leading={<IconDownload size={11} />}
                    >
                      下载
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      className="oa-mini-btn oa-mini-btn-soft oa-hover-layer"
                      onClick={() => setPreview(artifact)}
                      leading={<IconExternal size={11} />}
                    >
                      预览
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>

          {totalPages > 1 ? (
            <div className="mt-[1px] flex flex-wrap items-center justify-end gap-2 text-[11px] text-muted">
              <Button
                variant="secondary"
                size="sm"
                className="oa-mini-btn oa-mini-btn-soft hover-lift-pill"
                disabled={page <= 1}
                onClick={() => {
                  setPage((value) => Math.max(1, value - 1));
                  clearSelection();
                }}
              >
                上一页
              </Button>
              <div className="flex items-center gap-1.5">
                <span className="shrink-0 text-faint">跳转</span>
                <Select
                  value={String(page)}
                  options={Array.from({ length: totalPages }, (_, index) => index + 1).map(
                    (value) => ({ value: String(value), label: `第 ${value} / ${totalPages} 页` }),
                  )}
                  onChange={(next) => {
                    setPage(Number(next));
                    clearSelection();
                  }}
                  ariaLabel="选择页码"
                  className="oa-select-sm w-[8.5rem]"
                  minWidth={130}
                />
              </div>
              <Button
                variant="secondary"
                size="sm"
                className="oa-mini-btn oa-mini-btn-soft hover-lift-pill"
                disabled={page >= totalPages}
                onClick={() => {
                  setPage((value) => Math.min(totalPages, value + 1));
                  clearSelection();
                }}
              >
                下一页
              </Button>
            </div>
          ) : null}
        </>
      )}

      {preview ? (
        <ArtifactPreviewModal artifact={preview} onClose={() => setPreview(null)} />
      ) : null}
      </div>
    </PageShell>
  );
}

/**
 * 竖排面板里同时可见的行数。
 *
 * 会话会一直攒下去（几十上百条），面板要是跟着内容长高，边框迟早撑到屏幕外面去。
 * 所以高度按「整行」封顶：第 7 行开始就在面板内部滚，边框永远这么高。
 * 取整行而不是随便给个 max-height，是为了不出现「最后一行被切掉半截」——
 * 那看着像样式崩了，而不像「下面还有，可以滚」。
 */
const PANEL_VISIBLE_ROWS = 6;
/** 一行占的高度：chip 1.75rem + 行距 0.25rem */
const PANEL_ROW_STEP_REM = 2;

/** 按行数算面板的最大高度：rows 行内容 + 上下内边距（p-2），末尾减去一条行距 */
function panelMaxHeight(rows: number): string {
  return `calc(${rows * PANEL_ROW_STEP_REM}rem - 0.25rem + 1rem)`;
}

/**
 * 收起式的分类维度：一个带小箭头的胶囊，收起时只写着「类型 · PDF」这样的一行字，
 * 点开才在下方浮出选项面板。
 *
 * 为什么不平铺成一行 chip：类型十来项、会话几十条，平铺出来会把筛选区顶成半屏高，
 * 页面看着又乱又挤（而且一行放不下就只能横向滚，滚出来的还是方头方脑的滚动条）。
 * 收起后整块只占左侧一小块，选项再多也是点开才出现。
 *
 * 面板用绝对定位挂在胶囊下方、不做 portal：这张卡片就在页面顶部，不会被容器裁切；
 * 点外面或按 Esc 收起，选完选项也立刻收起——面板浮在列表上，开着会挡住刚筛出来的结果。
 */
/**
 * 产物类型菜单（职责）：把「文件格式」收进「办公文档」大类，和图片、视频、录音、
 * 会议摘要并列，避免下拉里只剩 Word/Excel/PDF 这种格式清单。
 *
 * 交互按知识库的领域栏来：大类 hover 时右侧弹一层小面板（行尾的加号转成叉号），
 * 小类在浮层里选；图片/视频/录音/会议摘要本身就是一类，点一下直接筛。
 * 面板高度跟内容走，最多 6 行（全部类型 + 5 个大类）；以后大类变多只在面板内部滚，
 * 不再为了「预留一行」在底部留一块空。
 */
function ArtifactTypeMenu({
  label,
  value,
  active,
  open,
  current,
  onToggle,
  onClose,
  onSelect,
}: {
  label: string;
  value: string;
  active: boolean;
  open: boolean;
  current: string;
  onToggle: () => void;
  onClose: () => void;
  onSelect: (value: string) => void;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [flyout, setFlyout] = useState<'office' | null>(null);
  const officeActive = ARTIFACT_TYPES.includes(current);

  useEffect(() => {
    if (!open) {
      setFlyout(null);
      return;
    }
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) onClose();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose]);

  const choose = (next: string) => {
    onSelect(next);
    setFlyout(null);
  };

  const directRows: { key: string; label: string; hint: string; tone: string }[] = [
    { key: 'image', label: '图片', hint: '生成/编辑', tone: 'bg-accent' },
    { key: 'video', label: '视频', hint: '生成/剪辑', tone: 'bg-brand' },
    { key: 'recording', label: '录音', hint: '音频素材', tone: 'bg-warn' },
    { key: 'meeting', label: '会议摘要', hint: '纪要文档', tone: 'bg-ok' },
  ];

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        onClick={onToggle}
        className={`inline-flex h-[30px] max-w-[18rem] items-center gap-[7px] rounded-[9px] border px-[11px] text-[11.5px] transition-colors ${
          open
            ? 'border-brand-line bg-brand-soft text-brand-strong'
            : active
              ? 'border-brand-line bg-surface text-ink hover:bg-brand-soft'
              : 'oa-hover-layer border-line bg-surface-soft text-ink-soft hover:border-line-strong hover:bg-surface-hover hover:text-ink'
        }`}
      >
        <span className="mr-[4px] shrink-0 text-faint">{label}</span>
        <span className="min-w-0 truncate font-medium">{value}</span>
        <IconChevronDown
          size={11}
          className={`shrink-0 text-muted transition-transform duration-150 ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open ? (
        <div className="absolute top-full left-0 z-30 mt-1.5 flex">
          <div
            role="group"
            aria-label="类型筛选"
            className="flex max-h-[16.25rem] w-[12.5rem] flex-col overflow-hidden rounded-card border border-line bg-surface p-2 shadow-pop"
          >
            {/* 全部类型固定在顶部，不跟着大类列表滚：清空筛选永远只差一下 */}
            <button
              type="button"
              onClick={() => choose('')}
              aria-pressed={!current}
              className={`flex h-8 shrink-0 items-center rounded-control px-2 text-left text-caption transition-colors ${
                !current
                  ? 'bg-brand-soft font-medium text-brand-strong'
                  : 'oa-hover-row text-ink-soft hover:bg-surface-hover hover:text-ink'
              }`}
            >
              全部类型
            </button>
            <div className="my-1 h-px shrink-0 bg-line" />
            {/* 一行一个大类：办公文档在右侧开小类浮层，其余点一下直接筛 */}
            <div className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto overscroll-contain">
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={flyout === 'office'}
                onMouseEnter={() => setFlyout('office')}
                onFocus={() => setFlyout('office')}
                // 鼠标悬停会先把小类浮层打开，点击时再 toggle 会把浮层点没（触屏点按同样经过 mouseenter）；
                // 所以点击只负责打开，关闭交给移出/选小类/Esc 收起整个面板。
                onClick={() => setFlyout('office')}
                className={`flex h-8 w-full shrink-0 items-center gap-2 rounded-control px-2 text-left text-caption transition-colors ${
                  officeActive
                    ? 'bg-brand-soft font-medium text-brand-strong'
                    : flyout === 'office'
                      ? 'bg-surface-hover text-ink'
                      : 'oa-hover-row text-ink-soft hover:bg-surface-hover hover:text-ink'
                }`}
              >
                <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-brand" />
                <span>办公文档</span>
                <span className="ml-auto flex items-center gap-1 text-[calc(10px*var(--font-scale))] text-faint">
                  {officeActive ? (ARTIFACT_TYPE_LABELS[current] ?? '已筛') : null}
                  <IconPlus
                    size={11}
                    className={`transition-transform duration-150 ${
                      flyout === 'office' ? 'rotate-45' : ''
                    }`}
                  />
                </span>
              </button>

              {directRows.map((row) => (
                <button
                  key={row.key}
                  type="button"
                  onClick={() => choose(row.key)}
                  onMouseEnter={() => setFlyout(null)}
                  aria-pressed={current === row.key}
                  className={`flex h-8 w-full shrink-0 items-center gap-2 rounded-control px-2 text-left text-caption transition-colors ${
                    current === row.key
                      ? 'bg-brand-soft font-medium text-brand-strong'
                      : 'oa-hover-row text-ink-soft hover:bg-surface-hover hover:text-ink'
                  }`}
                >
                  <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${row.tone}`} />
                  <span>{row.label}</span>
                  <span className="ml-auto truncate text-[calc(10px*var(--font-scale))] text-faint">
                    {row.hint}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {flyout === 'office' ? (
            <div
              role="menu"
              aria-label="办公文档类型"
              tabIndex={-1}
              onMouseLeave={() => setFlyout(null)}
              className="absolute top-0 left-full z-40 ml-2 w-[12.5rem] rounded-card border border-line bg-surface p-2 shadow-pop"
            >
              <div className="px-2 pt-0.5 pb-1.5">
                <div className="text-caption font-medium text-ink">办公文档</div>
                <div className="mt-0.5 text-[calc(10px*var(--font-scale))] text-faint">
                  按文件格式选
                </div>
              </div>
              <div className="flex flex-col gap-1">
                {ARTIFACT_TYPES.map((type) => (
                  <button
                    key={type}
                    type="button"
                    role="menuitemradio"
                    aria-checked={current === type}
                    onClick={() => choose(type)}
                    className={`flex h-7 w-full items-center rounded-control px-2 text-left text-caption transition-colors ${
                      current === type
                        ? 'bg-brand-soft font-medium text-brand-strong'
                        : 'oa-hover-row text-ink-soft hover:bg-surface-hover hover:text-ink'
                    }`}
                  >
                    {ARTIFACT_TYPE_LABELS[type] ?? type}
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function FilterMenu({
  label,
  value,
  active,
  open,
  onToggle,
  onClose,
  widthRem,
  stacked = false,
  visibleRows = PANEL_VISIBLE_ROWS,
  children,
}: {
  label: string;
  /** 当前选中的值，收起状态下写在胶囊上 */
  value: string;
  /** 是否筛过（筛过就一直带着品牌色，不点开也知道「现在不是全部」） */
  active: boolean;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
  /** 平铺面板的宽度上限（rem）；竖排面板只把它当最大宽度用 */
  widthRem: number;
  /**
   * 竖排：一行一个选项，宽度按最长的那个走。
   *
   * 会话名长短差得远（「全部对话」四个字，旁边是「默认档验证 8」），平铺成 chip 云
   * 时短的那些凑不满一行，面板右侧会空出一大块——用户看到的就是「留那么多空白干嘛」。
   * 换成列表：每行都撑满同一列宽，数量靠右，没有长尾空白，读起来也像正常的会话菜单。
   */
  stacked?: boolean;
  /**
   * 面板最多同时露出几行，多了就在面板内滚。
   *
   * 会话会一直攒下去（几十上百条），高度必须封顶；类型是固定的几个类别，
   * 留点余量（多一种格式也不至于马上要滚），别让用户为一项「文本」去滚面板。
   */
  visibleRows?: number;
  children: ReactNode;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  /** 面板下面还藏着一行以上：底部压一层渐隐，一眼看出「还能往下滚」 */
  const [moreBelow, setMoreBelow] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) onClose();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose]);

  /**
   * 滚动到底了就把渐隐收掉：滚到最下面还压着一层雾，
   * 用户会以为「最后一项被挡住了」，反而更慌。
   */
  useEffect(() => {
    if (!open) {
      setMoreBelow(false);
      return;
    }
    const node = panelRef.current;
    if (!node) return;
    const sync = () => {
      setMoreBelow(node.scrollHeight - node.scrollTop - node.clientHeight > 2);
    };
    sync();
    node.addEventListener('scroll', sync, { passive: true });
    // 选项是异步来的（会话列表比面板晚到）：内容变高也要重新判一次
    const watcher = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(sync);
    watcher?.observe(node);
    return () => {
      node.removeEventListener('scroll', sync);
      watcher?.disconnect();
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        onClick={onToggle}
        className={`inline-flex h-[30px] max-w-[18rem] items-center gap-[7px] rounded-[9px] border px-[11px] text-[11.5px] transition-colors ${
          open
            ? 'border-brand-line bg-brand-soft text-brand-strong'
            : active
              ? 'border-brand-line bg-surface text-ink hover:bg-brand-soft'
              : 'oa-hover-layer border-line bg-surface-soft text-ink-soft hover:border-line-strong hover:bg-surface-hover hover:text-ink'
        }`}
      >
        <span className="mr-[4px] shrink-0 text-faint">{label}</span>
        <span className="min-w-0 truncate font-medium">{value}</span>
        <IconChevronDown
          size={11}
          className={`shrink-0 text-muted transition-transform duration-150 ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open ? (
        <div className="absolute top-full left-0 z-30 mt-1.5">
          <div
            ref={panelRef}
            role="group"
            aria-label={`${label}筛选`}
            style={
              stacked
                ? {
                    maxWidth: `min(${widthRem}rem, calc(100vw - 2.5rem))`,
                    maxHeight: panelMaxHeight(visibleRows),
                  }
                : {
                    width: `${widthRem}rem`,
                    maxWidth: 'calc(100vw - 2.5rem)',
                    maxHeight: panelMaxHeight(visibleRows),
                  }
            }
            className={`overflow-x-hidden overflow-y-auto overscroll-contain rounded-card border border-line bg-surface p-2 shadow-pop ${
              // 竖排由内容定宽（fit-content）：宽度贴着最长那一行，短行也不留白
              stacked ? 'w-fit' : ''
            }`}
          >
            <div
              className={
                stacked
                  ? 'flex flex-col items-stretch gap-1'
                  : 'flex flex-wrap items-center gap-1.5'
              }
            >
              {children}
            </div>
          </div>

          {moreBelow ? (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-px bottom-px h-6 rounded-b-card bg-gradient-to-t from-surface to-transparent"
            />
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/**
 * 分类选项。选中态用品牌色淡底 + 细边（和产物卡片上的 Badge 同一套色调），
 * 未选中保持透明边框——只换底色不动盒子尺寸，切换时选项不会左右抖。
 *
 * 一律全圆角：这是「按一下选一个」的胶囊，不是表格里的格子，带棱角会显得像输入框。
 * 也不用原生 title 提示——那个浮出来的方块提示框四角是硬的，比选项本身更扎眼。
 */
function FilterChip({
  active,
  onClick,
  label,
  full = false,
  ref,
  children,
}: {
  active: boolean;
  onClick: () => void;
  /** 名字被截断时的完整叫法（只给读屏用，不弹原生提示框） */
  label?: string;
  /** 竖排面板里撑满整行：名称在左、数量靠右，各行左右都对齐 */
  full?: boolean;
  ref?: Ref<HTMLButtonElement>;
  children: ReactNode;
}) {
  return (
    <button
      ref={ref}
      type="button"
      onClick={onClick}
      aria-pressed={active}
      aria-label={label}
      className={`inline-flex h-7 shrink-0 items-center gap-1.5 rounded-full border px-3 whitespace-nowrap text-caption transition-colors ${
        full ? 'w-full justify-between text-left' : ''
      } ${
        active
          ? 'border-brand-line bg-brand-soft font-medium text-brand-strong'
          : 'border-transparent bg-surface-sunken text-muted hover:bg-surface-hover hover:text-ink'
      }`}
    >
      {children}
    </button>
  );
}
