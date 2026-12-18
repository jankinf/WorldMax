import {planLabel} from './messages';
import {LanguageSelect, useCatalog, useI18n, type MessageKey, type Translate} from './i18n';
import {useCallback, useEffect, useRef, useState} from 'react';
import {ChevronDown, Clapperboard, Loader2, Moon, Play, Settings as SettingsIcon, Square, Sun, Trash2, X, Zap} from 'lucide-react';
import {ArtifactView, LogView, TABS, tabForStage} from './ArtifactViews';
import {EventPanel} from './EventPanel';
import {CanvasView} from './CanvasView';
import {NewProjectDialog} from './NewProjectDialog';
import {RebuildDialog, describeStale} from './RebuildDialog';
import {StageTimeline} from './StageTimeline';
import {SettingsView} from './SettingsView';
import {genreLabel, styleLabel} from './params';
import type {Catalog, Config, EditResult, JobDetail, JobSummary, RebuildPlan, RunEvent} from './types';

type Theme = 'light' | 'dark';
const THEME_KEY = 'worldmax-theme';

function resolveTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    if (stored === 'light' || stored === 'dark') return stored;
  } catch {
    // ignore
  }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

const TAB_KEYS = new Set<string>(TABS.map((entry) => entry.key));
const JOB_ROUTE = /^\/job\/([^/]+)(?:\/([^/]+))?\/?$/;

/** The workspace keeps project and tab in the URL: /job/<id>/<tab>. */
function routeFromLocation(): {id: string; tab: string} {
  const match = JOB_ROUTE.exec(window.location.pathname);
  const query = new URLSearchParams(window.location.search);
  const raw = match?.[2] || query.get('tab') || '';
  return {
    id: match ? decodeURIComponent(match[1]) : query.get('job') || '',
    tab: TAB_KEYS.has(raw) ? raw : 'plot',
  };
}

function jobPath(id: string, tab: string): string {
  return id ? `/job/${encodeURIComponent(id)}/${tab}` : '/';
}

function runningStatus(job: JobSummary, stages: Catalog['stages'], t: Translate) {
  const stage = job.status?.stage;
  const name = stages.find((step) => step.key === stage)?.label || t('生成中');
  const progress = stage && job.stages[stage]?.progress;
  return progress && progress.total ? `${name} · ${progress.done}/${progress.total}` : name;
}

export default function App() {
  const {t, label, separator, errorText} = useI18n();
  const [theme, setTheme] = useState<Theme>(resolveTheme);
  const [config, setConfig] = useState<Config | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [selected, setSelected] = useState(() => routeFromLocation().id);
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [tab, setTab] = useState(() => routeFromLocation().tab);
  const [ready, setReady] = useState(false);
  const [logLines, setLogLines] = useState<string[]>([]);
  const [newOpen, setNewOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [notice, setNotice] = useState<{error: string} | {message: MessageKey; count?: number} | {plan: RebuildPlan} | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<JobSummary | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [rebuildRequest, setRebuildRequest] = useState<Record<string, unknown> | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  const catalog = useCatalog(config?.catalog);
  const stages = catalog?.stages ?? [];
  const current = jobs.find((job) => job.id === selected) || null;
  const lastStage = current?.running && current.status?.state === 'running' ? current.status.stage || '' : '';
  const lastDetail = current?.status?.detail || '';


  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      // ignore
    }
  }, [theme]);

  const latestDetail = useRef(0);
  const latestList = useRef(0);
  const jobsRef = useRef<JobSummary[]>([]);
  const urlMode = useRef<'push' | 'replace'>('push');
  const refreshJobs = useCallback(async () => {
    const request = ++latestList.current;
    const response = await fetch('/api/jobs');
    if (!response.ok) return;
    const payload = await response.json();
    if (request === latestList.current) {
      jobsRef.current = payload.jobs || [];
      setJobs(payload.jobs || []);
    }
    return payload.jobs as JobSummary[];
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    const request = ++latestDetail.current;
    if (!id) {
      setDetail(null);
      return;
    }
    const response = await fetch(`/api/job?id=${encodeURIComponent(id)}`);
    if (!response.ok) {
      if (request === latestDetail.current) setDetail(null);
      return;
    }
    const payload = (await response.json()) as JobDetail;
    if (request !== latestDetail.current) return;
    // Optional storyboard lists can be absent.
    payload.shots = payload.shots?.map(shot => ({
      ...shot, cast: shot.cast ?? [], props: shot.props ?? [], dialogue: shot.dialogue ?? [],
    })) ?? null;
    setDetail(payload);
    setLogLines(payload.log || []);
  }, []);

  useEffect(() => {
    void (async () => {
      const response = await fetch('/api/config');
      if (response.ok) setConfig(await response.json());
      const list = (await refreshJobs()) || [];
      const route = routeFromLocation();
      const fallback = list[0]?.id || '';
      const known = Boolean(route.id) && list.some(job => job.id === route.id);
      // A click made while the boot request is in flight already updated the
      // state (tab, or a project once the list arrived); keep it and replace the
      // initial history entry instead of overwriting it with the old URL.
      if (route.id && !known) {
        urlMode.current = 'replace';
        setSelected(fallback);
      } else if (!route.id && fallback) {
        urlMode.current = 'replace';
        setSelected(fallback);
      }
      setReady(true);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Project and tab live in the URL. User navigation pushes a history entry so
  // Back/Forward work; bookkeeping writes (auto-follow during a run) replace.
  useEffect(() => {
    if (!ready) return;
    const next = jobPath(selected, tab);
    const mode = urlMode.current;
    urlMode.current = 'push';
    if (window.location.pathname + window.location.search === next) return;
    if (mode === 'replace') window.history.replaceState({job: selected, tab}, '', next);
    else window.history.pushState({job: selected, tab}, '', next);
  }, [ready, selected, tab]);

  useEffect(() => {
    const onPop = () => {
      const route = routeFromLocation();
      const list = jobsRef.current;
      const known = route.id && (list.length === 0 || list.some(job => job.id === route.id));
      setSelected(known ? route.id : '');
      setTab(route.tab);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  useEffect(() => {
    if (selected) void loadDetail(selected);
  }, [loadDetail, selected]);

  useEffect(() => {
    setRebuildRequest(null);
  }, [selected]);

  // External jobs emit no server events. Read structured progress even when
  // a long-running stage has not logged a line or the event stream reconnects.
  useEffect(() => {
    const timer = window.setInterval(async () => {
      if (document.hidden) return;
      try {
        const list = await refreshJobs();
        if (selected && (current?.running || list?.some(job => job.id === selected && job.running))) {
          await loadDetail(selected);
        }
      } catch { /* retry on the next tick */ }
    }, current?.running ? 2500 : 10000);
    return () => window.clearInterval(timer);
  }, [current?.running, selected, refreshJobs, loadDetail]);

  // Live events: logs and a refresh whenever a run starts or ends.
  useEffect(() => {
    const source = new EventSource('/api/events');
    source.onmessage = (message) => {
      const event = JSON.parse(message.data) as RunEvent;
      if (event.type === 'log') {
        if (event.job !== selected) return;
        setLogLines((lines) => [...lines.slice(-1500), event.line]);
      } else if (event.type === 'jobs_changed') {
        void refreshJobs();
        if (selected) void loadDetail(selected);
      }
    };
    return () => source.close();
  }, [loadDetail, refreshJobs, selected]);

  useEffect(() => {
    if (lastStage && catalog?.stages.some(stage => stage.key === lastStage)) {
      urlMode.current = 'replace';
      setTab(tabForStage(lastStage));
    }
    // only follow the pipeline, not the user's own tab clicks
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastStage]);

  useEffect(() => {
    const element = logRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [logLines]);

  async function create(body: Record<string, unknown>) {
    setCreating(true);
    setCreateError('');
    try {
      const response = await fetch('/api/create', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || 'create failed');
      setNewOpen(false);
      setSelected(payload.id);
      setTab('plot');
      await run({id: payload.id}, []);
      await refreshJobs();
    } catch (error) {
      setCreateError(error instanceof Error ? error.message : String(error));
    } finally {
      setCreating(false);
    }
  }

  async function run(target: {id: string}, flags: string[], from?: string) {
    const response = await fetch('/api/run', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({job: target.id, flags, from}),
    });
    const payload = await response.json();
    if (!response.ok) setNotice({error: payload.error || 'could not start'});
    await refreshJobs();
  }

  async function stop() {
    if (!selected) return;
    const response = await fetch('/api/stop', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({job: selected})});
    if (!response.ok) setNotice({error: (await response.json()).error});
    await refreshJobs();
  }

  async function remove(job: JobSummary) {
    const response = await fetch(`/api/job?id=${encodeURIComponent(job.id)}`, {method: 'DELETE'});
    const payload = await response.json();
    if (!response.ok) {
      setNotice({error: payload.error || 'delete failed'});
      return;
    }
    setDeleteTarget(null);
    const list = (await refreshJobs()) || [];
    if (selected === job.id) setSelected(list[0]?.id || '');
  }

  async function handleSaved(result: EditResult, message: MessageKey) {
    setNotice({message, count: result.affectedShots?.length});
    if (selected) {
      await loadDetail(selected);
      await refreshJobs();
    }
  }

  function requestRebuild(request: Record<string, unknown>) {
    if (!selected) return;
    setRebuildRequest(request);
  }

  function rebuildStarted(plan: RebuildPlan) {
    setRebuildRequest(null);
    setNotice({plan});
    void refreshJobs();
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar${sidebarOpen ? '' : ' is-collapsed'}`}>
        <header className="brand">
          <img src={theme === 'dark' ? '/worldmax-light.svg' : '/worldmax-dark.svg'} alt="WorldMax" width={168} />
        </header>
        <button type="button" className="new-project" onClick={() => { setCreateError(''); setNewOpen(true); }}>
          <Zap size={16} /> {t('新建长视频')}
        </button>
        <div className="project-list">
          {jobs.length === 0 && <p className="empty-list">{t('还没有项目。')}</p>}
          {jobs.map((job) => {
            const done = stages.filter(({key}) => job.stages[key]?.finished && !job.stages[key]?.error).length;
            return (
              <div key={job.id} className={`project-item${job.id === selected ? ' is-selected' : ''}`}>
                <button type="button" className="project-open" onClick={() => { setSelected(job.id); setSidebarOpen(false); }}>
                  <span className="project-title">
                    {job.running && <Loader2 size={12} className="spin" />}
                    {job.title || job.idea.slice(0, 24) || job.id}
                  </span>
                  <small>{done}/{stages.length} {t('阶段 ·')} {job.running
                    ? runningStatus(job, stages, t)
                    : job.status?.state === 'failed' ? t('失败 · 可续跑')
                    : job.status?.state === 'interrupted' ? t('已中断 · 可续跑')
                    : job.error ? t('出错') : stages.length && done === stages.length ? (job.params.shots_limit ? t('试跑完成') : t('完成')) : t('未完成')}</small>
                  <span className="project-bar"><i style={{width: `${Math.round((done / Math.max(stages.length, 1)) * 100)}%`}} /></span>
                </button>
                <button type="button" className="project-remove" onClick={() => setDeleteTarget(job)} title={t('删除项目')}><Trash2 size={13} /></button>
              </div>
            );
          })}
        </div>
        <footer className="sidebar-footer">
          <button type="button" className="ghost-button" onClick={() => setSettingsOpen(true)}><SettingsIcon size={14} /> {t('设置')}</button>
          <button type="button" className="ghost-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />} {theme === 'dark' ? t('浅色') : t('深色')}
          </button>
        </footer>
      </aside>

      {sidebarOpen && <button type="button" className="sidebar-shade" aria-label={t('关闭')} onClick={() => setSidebarOpen(false)} />}
      <main className="workspace">
        <header className="topbar">
          <button type="button" className="icon-button mobile-only" onClick={() => setSidebarOpen((open) => !open)} aria-label={t('侧栏')}>
            <Clapperboard size={18} />
          </button>
          <div className="title-block">
            <h1>{current ? current.title || current.idea.slice(0, 40) : 'WorldMax'}</h1>
            {current && (
              <p>
                {genreLabel(catalog, String(current.params.genre || 'modern_urban'))} · {styleLabel(catalog, String(current.params.style || 'cinematic_realism'))} · {current.params.shots ?? '?'} {t('个镜头', {count: current.params.shots ?? '?'})}{current.params.shots_limit ? t('（试跑前 {count}）', {count: current.params.shots_limit}) : ''}
              </p>
            )}
          </div>
          <div className="topbar-actions">
            <LanguageSelect />
            {current?.external ? (
              <span className="hint">{t('外部任务，请在启动它的终端停止。')}</span>
            ) : current?.running ? (
              <button type="button" className="danger-button" onClick={() => void stop()}><Square size={14} /> {t('停止')}</button>
            ) : current ? (
              <RunMenu stages={stages} job={current} disabled={!current} onRun={(flags, from) => {
                if (from) requestRebuild({from});
                else if (Object.keys(current.stale || {}).length) requestRebuild({all_stale: true});
                else void run(current, flags);
              }} />
            ) : null}
          </div>
        </header>

        {notice && <div className="notice" onClick={() => setNotice(null)} role="status">
          {'error' in notice ? errorText(notice.error)
            : 'plan' in notice ? t('重建已开始') + ' · ' + planLabel(notice.plan, t, label)
            : notice.message === '分镜已保存。' && notice.count
              ? t('分镜已保存，待重做镜头数为 {count}。', {count: notice.count})
              : t(notice.message)}
          <X size={13} />
        </div>}
        {current?.status?.state === 'failed' && (
          <div className="notice is-error" role="alert">
            {t('在「{stage}」阶段失败', {stage: stages.find(({key}) => key === current.status?.stage)?.label || current.status.stage || 'WorldMax'})}
            {current.status.detail && ' · ' + errorText(current.status.detail)}
            <button type="button" className="link-button"
              onClick={() => Object.keys(current.stale || {}).length
                ? requestRebuild({all_stale: true})
                : void run(current, [])}>{t('从这里继续')}</button>
          </div>
        )}
        {detail && Object.keys(detail.meta.stale || {}).length > 0 && !current?.running && (
          <div className="notice is-warning" role="status">
            {t('有未重建的修改：{stages}。保存只写了文件，下游还是旧的。', {stages: describeStale(detail.meta.stale, label, separator)})}
            <button type="button" className="link-button" onClick={() => requestRebuild({all_stale: true})}>{t('查看并重建')}</button>
          </div>
        )}

        {current && catalog ? (
          <StageTimeline catalog={catalog} job={current} lastStage={lastStage} lastDetail={lastDetail}
            onPick={(stage) => setTab(tabForStage(stage))} />
        ) : (
          <section className="welcome">
            <img src={theme === 'dark' ? '/worldmax-light.svg' : '/worldmax-dark.svg'} alt="WorldMax" />
            <p>{t('一句话创意，建一个世界，在里面拍一部长片。')}</p>
            <button type="button" className="primary-button" onClick={() => setNewOpen(true)}><Play size={15} /> {t('新建长视频')}</button>
          </section>
        )}

        <nav className="tabs">
          {TABS.map((entry) => (
            <button key={entry.key} type="button" className={tab === entry.key ? 'is-selected' : ''} onClick={() => setTab(entry.key)}>
              {t(entry.label)}
            </button>
          ))}
        </nav>

        <section className="content">
          {!detail || !current || detail.id !== selected ? (
            <div className="artifact-empty">{t('选一个项目，或者新建一个。')}</div>
          ) : tab === 'log' ? (
            <div className="log-with-events">
              <LogView job={detail} lines={logLines} />
              <EventPanel job={detail.id} stages={stages.map(step => step.key)}
                shots={(detail.shots ?? []).map(shot => shot.idx)}
                running={Boolean(current?.running)} />
            </div>
          ) : catalog && tab === 'canvas' ? (
            <CanvasView job={detail} summary={current} catalog={catalog}
              onRebuild={requestRebuild} />
          ) : catalog ? (
            <ArtifactView job={detail} tab={tab} catalog={catalog}
              onSaved={(result, message) => void handleSaved(result, message)}
              onRequestRebuild={requestRebuild} />
          ) : (
            <div className="artifact-empty">{t('正在加载…')}</div>
          )}
        </section>

        {current?.running && (
          <footer className="live-log" ref={logRef}>
            {logLines.slice(-4).map((line, index) => <div key={index}>{line}</div>)}
          </footer>
        )}
      </main>

      {newOpen && catalog && (
        <NewProjectDialog open={newOpen} catalog={catalog} busy={creating} error={createError}
          videoBackend={config?.video_backend ?? 'api'} onCreate={(body) => void create(body)} onClose={() => setNewOpen(false)} />
      )}
      {detail?.id === selected && rebuildRequest && (
        <RebuildDialog job={detail} request={rebuildRequest}
          onClose={() => setRebuildRequest(null)} onStarted={rebuildStarted} />
      )}
      {settingsOpen && config && (
        <SettingsView config={config} onSaved={setConfig} onClose={() => setSettingsOpen(false)} />
      )}
      {deleteTarget && (
        <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && setDeleteTarget(null)}>
          <section className="delete-dialog" role="dialog" aria-modal="true">
            <header className="dialog-head">
              <span className="dialog-icon"><Trash2 size={18} /></span>
              <LanguageSelect />
            </header>
            <div className="dialog-copy">
              <h2>{t('删除项目？')}</h2>
              <p><strong>{deleteTarget.title || deleteTarget.idea.slice(0, 30)}</strong> {t('的剧本、世界、镜头和成片都会被删掉。')}</p>
            </div>
            <div className="dialog-actions">
              <button type="button" onClick={() => setDeleteTarget(null)}>{t('取消')}</button>
              <button type="button" className="danger" onClick={() => void remove(deleteTarget)}>{t('删除')}</button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

function RunMenu({job, stages, disabled, onRun}: {
  stages: Catalog['stages'];
  job: JobSummary;
  disabled: boolean;
  onRun: (flags: string[], from?: string) => void;
}) {
  const {t} = useI18n();
  const [open, setOpen] = useState(false);
  const pending = stages.filter(({key}) => !job.stages[key]?.finished || job.stages[key]?.error);
  const overrides = job.params;
  const half = Math.max(1, Math.floor(Number(overrides.shots || 6) / 2));
  return (
    <div className="run-menu">
      <button type="button" className="primary-button" disabled={disabled} onClick={() => onRun([], undefined)}>
        <Play size={14} /> {overrides.shots_limit ? (pending.length ? t('继续试跑') : t('重新拼接试片')) : (pending.length ? t('继续生成') : t('重新拼接'))}
      </button>
      <button type="button" className="icon-button" onClick={() => setOpen((value) => !value)} aria-label={t('更多运行方式')}>
        <ChevronDown size={16} />
      </button>
      {open && (
        <div className="run-menu-pop">
          <p>{t('参数保存在项目里，继续生成会沿用它们。')}</p>
          {overrides.shots_limit ? (
            <button type="button" onClick={() => { setOpen(false); onRun(['--all-shots']); }}>
              {t('补齐整片（当前试跑前 {count} 个镜头）', {count: overrides.shots_limit})}
            </button>
          ) : (
            <button type="button" onClick={() => { setOpen(false); onRun(['--shots-limit', String(half)]); }}>
              {t('先试跑前 {count} 个镜头', {count: half})}
            </button>
          )}
          <hr />
          <p>{t('按范围重建（只重做受影响的部分，旧文件进 archive/）：')}</p>
          {stages.filter(({key}) => key !== 'script').map(({key: stage, label}) => (
            <button key={stage} type="button" onClick={() => { setOpen(false); onRun([], stage); }}>
              {t('从「{stage}」重建', {stage: label})}
            </button>
          ))}
          <hr />
          <button type="button" onClick={() => { setOpen(false); onRun(['--video-backend', 'api']); }}>
            {t('用网关 API 生成剩下还没出片的镜头')}
          </button>
        </div>
      )}
    </div>
  );
}
