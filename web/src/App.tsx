import {useCallback, useEffect, useRef, useState} from 'react';
import {ChevronDown, Clapperboard, Loader2, Moon, Play, Settings as SettingsIcon, Square, Sun, Trash2, X, Zap} from 'lucide-react';
import {ArtifactView, LogView, TABS, tabForStage} from './ArtifactViews';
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

const ALL_STAGES = ['script', 'storyboard', 'world', 'assets', 'shots', 'references', 'video', 'final'];
const REBUILD_STAGES = ALL_STAGES.filter((stage) => stage !== 'script');

export default function App() {
  const [theme, setTheme] = useState<Theme>(resolveTheme);
  const [config, setConfig] = useState<Config | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [selected, setSelected] = useState('');
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [tab, setTab] = useState('plot');
  const [logLines, setLogLines] = useState<string[]>([]);
  const [lastStage, setLastStage] = useState('');
  const [lastDetail, setLastDetail] = useState('');
  const [newOpen, setNewOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [notice, setNotice] = useState('');
  const [deleteTarget, setDeleteTarget] = useState<JobSummary | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [rebuildRequest, setRebuildRequest] = useState<Record<string, unknown> | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  const catalog: Catalog | undefined = config?.catalog;
  const current = jobs.find((job) => job.id === selected) || null;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      // ignore
    }
  }, [theme]);

  const refreshJobs = useCallback(async () => {
    const response = await fetch('/api/jobs');
    if (!response.ok) return;
    const payload = await response.json();
    setJobs(payload.jobs || []);
    return payload.jobs as JobSummary[];
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    if (!id) {
      setDetail(null);
      return;
    }
    const response = await fetch(`/api/job?id=${encodeURIComponent(id)}`);
    if (!response.ok) {
      setDetail(null);
      return;
    }
    const payload = (await response.json()) as JobDetail;
    setDetail(payload);
    setLogLines(payload.log || []);
  }, []);

  useEffect(() => {
    void (async () => {
      const response = await fetch('/api/config');
      if (response.ok) setConfig(await response.json());
      const list = (await refreshJobs()) || [];
      if (list.length && !selected) setSelected(list[0].id);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (selected) void loadDetail(selected);
  }, [loadDetail, selected]);

  useEffect(() => {
    setRebuildRequest(null);
  }, [selected]);

  // Live events: logs, progress, and a refresh whenever a run starts or ends.
  useEffect(() => {
    const source = new EventSource('/api/events');
    source.onmessage = (message) => {
      const event = JSON.parse(message.data) as RunEvent;
      if (event.type === 'log') {
        if (event.job !== selected) return;
        setLogLines((lines) => [...lines.slice(-1500), event.line]);
      } else if (event.type === 'progress') {
        if (event.job !== selected) return;
        setLastStage(event.stage);
        setLastDetail(event.detail);
        if (event.stage === 'final' || event.detail.includes('done:')) void refreshJobs().then(() => loadDetail(selected));
      } else if (event.type === 'jobs_changed') {
        void refreshJobs();
        if (selected) void loadDetail(selected);
      }
    };
    return () => source.close();
  }, [loadDetail, refreshJobs, selected]);

  useEffect(() => {
    if (lastStage && catalog) setTab(tabForStage(lastStage));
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
      setLastStage('');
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
    if (!response.ok) setNotice(payload.error || 'could not start');
    await refreshJobs();
  }

  async function stop() {
    if (!selected) return;
    await fetch('/api/stop', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({job: selected})});
    await refreshJobs();
  }

  async function remove(job: JobSummary) {
    const response = await fetch(`/api/job?id=${encodeURIComponent(job.id)}`, {method: 'DELETE'});
    const payload = await response.json();
    if (!response.ok) {
      setNotice(payload.error || 'delete failed');
      return;
    }
    setDeleteTarget(null);
    const list = (await refreshJobs()) || [];
    if (selected === job.id) setSelected(list[0]?.id || '');
  }

  async function handleSaved(_result: EditResult, message: string) {
    setNotice(message);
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
    setNotice(`重建已开始：${plan.label}`);
    void refreshJobs();
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar${sidebarOpen ? '' : ' is-collapsed'}`}>
        <header className="brand">
          <img src={theme === 'dark' ? '/worldmax-light.svg' : '/worldmax-dark.svg'} alt="WorldMax" width={168} />
        </header>
        <button type="button" className="new-project" onClick={() => { setCreateError(''); setNewOpen(true); }}>
          <Zap size={16} /> 新建长视频
        </button>
        <div className="project-list">
          {jobs.length === 0 && <p className="empty-list">还没有项目。</p>}
          {jobs.map((job) => {
            const done = ALL_STAGES.filter((key) => job.stages[key]?.finished && !job.stages[key]?.error).length;
            return (
              <div key={job.id} className={`project-item${job.id === selected ? ' is-selected' : ''}`}>
                <button type="button" className="project-open" onClick={() => { setSelected(job.id); setLastStage(''); }}>
                  <span className="project-title">
                    {job.running && <Loader2 size={12} className="spin" />}
                    {job.title || job.idea.slice(0, 24) || job.id}
                  </span>
                  <small>{done}/8 阶段 · {job.running
                    ? (job.status?.detail || '生成中')
                    : job.status?.state === 'failed' ? '失败 · 可续跑'
                    : job.status?.state === 'interrupted' ? '已中断 · 可续跑'
                    : job.error ? '出错' : done === 8 ? (job.params.shots_limit ? '试跑完成' : '完成') : '未完成'}</small>
                  <span className="project-bar"><i style={{width: `${Math.round((done / 8) * 100)}%`}} /></span>
                </button>
                <button type="button" className="project-remove" onClick={() => setDeleteTarget(job)} title="删除项目"><Trash2 size={13} /></button>
              </div>
            );
          })}
        </div>
        <footer className="sidebar-footer">
          <button type="button" className="ghost-button" onClick={() => setSettingsOpen(true)}><SettingsIcon size={14} /> 设置</button>
          <button type="button" className="ghost-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />} {theme === 'dark' ? '浅色' : '深色'}
          </button>
        </footer>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <button type="button" className="icon-button mobile-only" onClick={() => setSidebarOpen((open) => !open)} aria-label="侧栏">
            <Clapperboard size={18} />
          </button>
          <div className="title-block">
            <h1>{current ? current.title || current.idea.slice(0, 40) : 'WorldMax'}</h1>
            {current && (
              <p>
                {genreLabel(catalog, String(current.params.genre || 'modern_urban'))} · {styleLabel(catalog, String(current.params.style || 'cinematic_realism'))} · {current.params.shots ?? '?'} 镜头{current.params.shots_limit ? `（试跑前 ${current.params.shots_limit}）` : ''}
              </p>
            )}
          </div>
          <div className="topbar-actions">
            {current?.running ? (
              <button type="button" className="danger-button" onClick={() => void stop()}><Square size={14} /> 停止</button>
            ) : current ? (
              <RunMenu job={current} disabled={!current} onRun={(flags, from) => {
                if (from) requestRebuild({from});
                else if (Object.keys(current.stale || {}).length) requestRebuild({all_stale: true});
                else void run(current, flags);
              }} />
            ) : null}
          </div>
        </header>

        {notice && <div className="notice" onClick={() => setNotice('')} role="status">{notice}<X size={13} /></div>}
        {current?.status?.state === 'failed' && (
          <div className="notice is-error" role="alert">
            在「{current.status.stage}」阶段失败：{current.status.detail}
            <button type="button" className="link-button"
              onClick={() => Object.keys(current.stale || {}).length
                ? requestRebuild({all_stale: true})
                : void run(current, [])}>从这里继续</button>
          </div>
        )}
        {detail && Object.keys(detail.meta.stale || {}).length > 0 && !current?.running && (
          <div className="notice is-warning" role="status">
            有未重建的修改：{describeStale(detail.meta.stale)}。保存只写了文件，下游还是旧的。
            <button type="button" className="link-button" onClick={() => requestRebuild({all_stale: true})}>查看并重建</button>
          </div>
        )}

        {current && catalog ? (
          <StageTimeline catalog={catalog} job={current} lastStage={lastStage} lastDetail={lastDetail}
            onPick={(stage) => setTab(tabForStage(stage))} />
        ) : (
          <section className="welcome">
            <img src={theme === 'dark' ? '/worldmax-light.svg' : '/worldmax-dark.svg'} alt="WorldMax" />
            <p>一句话创意，建一个世界，在里面拍一部长片。</p>
            <button type="button" className="primary-button" onClick={() => setNewOpen(true)}><Play size={15} /> 新建长视频</button>
          </section>
        )}

        <nav className="tabs">
          {TABS.map((entry) => (
            <button key={entry.key} type="button" className={tab === entry.key ? 'is-selected' : ''} onClick={() => setTab(entry.key)}>
              {entry.label}
            </button>
          ))}
        </nav>

        <section className="content">
          {!detail || !current ? (
            <div className="artifact-empty">选一个项目，或者新建一个。</div>
          ) : tab === 'log' ? (
            <LogView job={detail} lines={logLines} />
          ) : catalog ? (
            <ArtifactView job={detail} tab={tab} catalog={catalog}
              onSaved={(result, message) => void handleSaved(result, message)}
              onRequestRebuild={requestRebuild} />
          ) : (
            <div className="artifact-empty">正在加载…</div>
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
      {detail && (
        <RebuildDialog job={detail} request={rebuildRequest}
          onClose={() => setRebuildRequest(null)} onStarted={rebuildStarted} />
      )}
      {settingsOpen && config && (
        <SettingsView config={config} onSaved={setConfig} onClose={() => setSettingsOpen(false)} />
      )}
      {deleteTarget && (
        <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && setDeleteTarget(null)}>
          <section className="delete-dialog" role="dialog" aria-modal="true">
            <span className="dialog-icon"><Trash2 size={18} /></span>
            <div className="dialog-copy">
              <h2>删除项目？</h2>
              <p><strong>{deleteTarget.title || deleteTarget.idea.slice(0, 30)}</strong> 的剧本、世界、镜头和成片都会被删掉。</p>
            </div>
            <div className="dialog-actions">
              <button type="button" onClick={() => setDeleteTarget(null)}>取消</button>
              <button type="button" className="danger" onClick={() => void remove(deleteTarget)}>删除</button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

function RunMenu({job, disabled, onRun}: {
  job: JobSummary;
  disabled: boolean;
  onRun: (flags: string[], from?: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const pending = ALL_STAGES.filter((key) => !job.stages[key]?.finished || job.stages[key]?.error);
  const overrides = job.params;
  const half = Math.max(1, Math.floor(Number(overrides.shots || 6) / 2));
  const stageLabels: Record<string, string> = {
    screenplay: '剧本（会覆盖当前剧本）', world: '世界', storyboard: '分镜', assets: '资产库',
    shots: '镜头编排', references: '参考帧', video: '视频', final: '成片',
  };
  return (
    <div className="run-menu">
      <button type="button" className="primary-button" disabled={disabled} onClick={() => onRun([], undefined)}>
        <Play size={14} /> {overrides.shots_limit ? (pending.length ? '继续试跑' : '重新拼接试片') : (pending.length ? '继续生成' : '重新拼接')}
      </button>
      <button type="button" className="icon-button" onClick={() => setOpen((value) => !value)} aria-label="更多运行方式">
        <ChevronDown size={16} />
      </button>
      {open && (
        <div className="run-menu-pop">
          <p>参数保存在项目里，继续生成会沿用它们。</p>
          {overrides.shots_limit ? (
            <button type="button" onClick={() => { setOpen(false); onRun(['--all-shots']); }}>
              补齐整片（当前试跑前 {overrides.shots_limit} 个镜头）
            </button>
          ) : (
            <button type="button" onClick={() => { setOpen(false); onRun(['--shots-limit', String(half)]); }}>
              先试跑前 {half} 个镜头
            </button>
          )}
          <hr />
          <p>按范围重建（只重做受影响的部分，旧文件进 archive/）：</p>
          {REBUILD_STAGES.map((stage) => (
            <button key={stage} type="button" onClick={() => { setOpen(false); onRun([], stage); }}>
              从「{stageLabels[stage] || stage}」重建
            </button>
          ))}
          <hr />
          <button type="button" onClick={() => { setOpen(false); onRun(['--video-backend', 'api']); }}>
            用网关 API 生成剩下还没出片的镜头
          </button>
        </div>
      )}
    </div>
  );
}
