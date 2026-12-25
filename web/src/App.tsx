import {planLabel} from './messages';
import {useCatalog, useI18n, type MessageKey, type Translate} from './i18n';
import {useCallback, useEffect, useRef, useState} from 'react';
import {ChevronDown, Moon, Play, Plus, Settings as SettingsIcon, Square, Sun, Trash2, X} from 'lucide-react';
import {ArtifactView, LogView, TABS, tabForStage} from './ArtifactViews';
import {EventPanel} from './EventPanel';
import {CanvasView} from './CanvasView';
import {NewProjectDialog} from './NewProjectDialog';
import {RebuildDialog, describeStale} from './RebuildDialog';
import {StageTimeline} from './StageTimeline';
import {SettingsView} from './SettingsView';
import {JobHome, JobDrawer, JobTitle, jobState} from './JobHub';
import type {Catalog, Config, EditResult, JobDetail, JobSummary, RebuildPlan, RunEvent} from './types';

import {BookOpen, FileText, LayoutGrid, Box, Images, Film, MonitorPlay, Terminal, Workflow, Menu, List, Clapperboard} from 'lucide-react';

const tabIcons = {plot: BookOpen, screenplay: FileText, storyboard: LayoutGrid, world: Box,
  assets: Images, shots: Film, final: MonitorPlay, log: Terminal, canvas: Workflow};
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

function routeFromLocation() {
  const match = JOB_ROUTE.exec(location.pathname);
  const query = new URLSearchParams(location.search);
  const raw = match?.[2] || query.get('tab') || '';
  let id = query.get('job') || '';
  try { if (match) id = decodeURIComponent(match[1]); } catch { id = ''; }
  return {id, tab: TAB_KEYS.has(raw) ? raw : 'plot',
    layer: query.get('dialog') === 'new' ? 'new' : id && query.get('panel') === 'jobs' ? 'jobs'
      : id && raw === 'canvas' && query.get('preview') ? 'preview' : '',
    preview: query.get('preview') || '',
    status: query.get('status') || '', search: query.get('q') || '', list: query.get('view') === 'list'};
}

type Route = ReturnType<typeof routeFromLocation>;
function routeUrl(route: Route) {
  const query = new URLSearchParams();
  if (!route.id) {
    if (route.status) query.set('status', route.status);
    if (route.search) query.set('q', route.search);
    if (route.list) query.set('view', 'list');
  }
  if (route.layer === 'preview' && route.id && route.tab === 'canvas') query.set('preview', route.preview);
  if (route.layer === 'new') query.set('dialog', 'new');
  if (route.layer === 'jobs' && route.id) query.set('panel', 'jobs');
  return (route.id ? `/job/${encodeURIComponent(route.id)}/${route.tab}` : '/') + (query.size ? '?' + query : '');
}

function recent(id = '') {
  try { return localStorage.getItem('worldmax-recent:' + id) || ''; } catch { return ''; }
}

function runningStatus(job: JobSummary, stages: Catalog['stages'], t: Translate) {
  const stage = job.status?.stage;
  const name = stages.find((step) => step.key === stage)?.label || t('app.generating');
  const progress = stage && job.stages[stage]?.progress;
  return progress && progress.total ? `${name} · ${progress.done}/${progress.total}` : name;
}

export default function App() {
  const {t, label, separator, errorText} = useI18n();
  const [theme, setTheme] = useState<Theme>(resolveTheme);
  const [config, setConfig] = useState<Config | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [route, setRoute] = useState(routeFromLocation);
  const {id: selected, tab, layer} = route;
  const sidebarOpen = layer === 'jobs';
  const newOpen = layer === 'new';
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [ready, setReady] = useState(false);
  const [logLines, setLogLines] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [notice, setNotice] = useState<{error: string} | {message: MessageKey; count?: number} | {plan: RebuildPlan} | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<JobSummary | null>(null);
  const [progressOpen, setProgressOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const navigate = useCallback((patch: Partial<Route>, replace = false) => {
    const prev = routeFromLocation();
    const next = {...prev, ...patch};
    const url = routeUrl(next);
    if (url !== location.pathname + location.search) {
      const method = replace || prev.layer ? 'replaceState' : 'pushState';
      history[method]({overlay: Boolean(next.layer && (!prev.layer && !replace || history.state?.overlay))}, '', url);
    }
    setRoute(next);
    setProgressOpen(false);
    setMenuOpen(false);
  }, []);
  const closeLayer = useCallback(() => {
    if (history.state?.overlay) history.back();
    else navigate({layer: ''}, true);
  }, [navigate]);
  function openNew() { setCreateError(''); navigate({layer: 'new'}); }
  function home() { navigate({id: '', layer: '', status: '', search: '', list: false}); }
  function openJob(id: string) {
    if (id === selected) return closeLayer();
    const saved = recent(id);
    navigate({id, tab: TAB_KEYS.has(saved) ? saved : 'canvas', layer: ''});
  }
  function setTab(tab: string) { navigate({tab, layer: ''}); }
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menuOpen && !sidebarOpen) return;
    const outside = (event: Event) => {
      if (!menu.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || document.querySelector('[role="dialog"]')) return;
      event.stopPropagation();
      if (sidebarOpen) closeLayer();
      setMenuOpen(false);
      if (menuOpen) menu.current?.querySelector('button')?.focus();
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    document.addEventListener('keydown', escape, true);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
      document.removeEventListener('keydown', escape, true);
    };
  }, [menuOpen, sidebarOpen, closeLayer]);
  const canvas = Boolean(selected) && tab === 'canvas';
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
      const list = await refreshJobs();
      const initial = routeFromLocation();
      if (list && initial.id && !jobsRef.current.some(job => job.id === initial.id)) {
        navigate({id: '', layer: ''}, true);
      } else navigate({}, true);
      setReady(true);
    })().catch(error => setNotice({error: String(error)}));
  }, [navigate, refreshJobs]);

  useEffect(() => {
    const onPop = () => {
      const next = routeFromLocation();
      if (ready && next.id && !jobsRef.current.some(job => job.id === next.id)) navigate({id: '', layer: ''}, true);
      else setRoute(next);
      setProgressOpen(false);
      setMenuOpen(false);
      setDeleteTarget(null);
      setSettingsOpen(false);
      setRebuildRequest(null);
      setCreateError('');
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [ready, navigate]);

  useEffect(() => {
    if (!current) return;
    try {
      localStorage.setItem('worldmax-recent:', current.id);
      localStorage.setItem('worldmax-recent:' + current.id, tab);
    } catch { /* private browsing */ }
  }, [current?.id, tab]);

  useEffect(() => {
    void loadDetail(selected);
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
    if (!layer && !canvas && tab !== 'log' && lastStage && tab !== tabForStage(lastStage) && catalog?.stages.some(stage => stage.key === lastStage)) {
      navigate({tab: tabForStage(lastStage)}, true);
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
      if (routeFromLocation().layer === 'new') navigate({id: payload.id, tab: 'plot', layer: ''}, true);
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
    await refreshJobs();
    if (selected === job.id) navigate({id: '', layer: ''}, true);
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

  const running = jobs.filter(job => job.running).length;
  return (
    <div className={`app-shell studio${canvas ? ' graph-mode' : ''}`}>
      <div className="studio-rail">
        <a className="rail-home" href="/" title={t('hub.home')} aria-label={t('hub.home')}
          onClick={event => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault(); home();
          }}><img className="rail-logo" src="/worldmax-mark.svg" alt="WorldMax" width={32} height={32} /></a>
        <div className="rail-global">
          <button className="rail-new" disabled={!catalog} onClick={openNew} title={t('app.newVideo')}><Plus size={19}/>{t('hub.new')}</button>
          <button className="sidebar-toggle" aria-expanded={sidebarOpen} aria-label={t('hub.tasks')} title={t('hub.tasks')}
            aria-current={!selected ? 'page' : undefined} onClick={() => selected ? (sidebarOpen ? closeLayer() : navigate({layer: 'jobs'})) : home()}>
            <List size={18}/>{t('hub.tasks')}{running > 0 && <b>{running}</b>}
          </button>
        </div>
        <nav className="tabs" aria-label="WorldMax">
          {current && TABS.map(entry => {
            const Icon = tabIcons[entry.key];
            return <button key={entry.key} type="button" title={t(entry.label)} aria-label={t(entry.label)}
              aria-current={tab === entry.key ? 'page' : undefined} className={tab === entry.key ? 'is-selected' : ''}
              onClick={() => {setTab(entry.key); setProgressOpen(false);}}>
              <Icon size={18} /><span>{t(entry.label)}</span>
            </button>;
          })}
        </nav>
        <div className="rail-menu" ref={menu}>
          <button type="button" className="rail-trigger" aria-expanded={menuOpen} aria-controls="rail-options"
            title={t('app.settings')} aria-label={t('app.settings')} onClick={() => setMenuOpen(open => !open)}>
            <Menu size={20} />
          </button>
          {menuOpen && <div id="rail-options" className="rail-popover">
            <button type="button" onClick={() => {setMenuOpen(false); setSettingsOpen(true);}}>
              <SettingsIcon size={16} />{t('app.settings')}
            </button>
            <button type="button" onClick={() => {setTheme(theme === 'dark' ? 'light' : 'dark'); setMenuOpen(false);}}>
              {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}{theme === 'dark' ? t('app.light') : t('app.dark')}
            </button>
          </div>}
        </div>
      </div>
      {sidebarOpen && <>
        <button className="sidebar-shade" aria-label={t('app.toggleSidebar')} onClick={closeLayer}/>
        <JobDrawer jobs={jobs} selected={selected} onOpen={openJob} onHome={home} onClose={closeLayer}/>
      </>}
      <main className="workspace">
        {current && <header className="topbar">
          <JobTitle key={current.id} job={current} refresh={refreshJobs} onError={error => setNotice({error})}/>
          <span className="job-state" data-state={jobState(current)}>{current.running ? runningStatus(current, stages, t) : t(`hub.${jobState(current)}`)}</span>
          <div className="topbar-actions">
            {current && <button type="button" className="stage-toggle" aria-expanded={progressOpen}
              aria-label={t('app.stageProgress')} title={t('app.stageProgress')} onClick={() => setProgressOpen(open => !open)}>
              <Clapperboard size={15} />{stages.filter(s => current.stages[s.key]?.finished && !current.stages[s.key]?.error).length}/{stages.length}
              <ChevronDown size={12} />
            </button>}
            {current?.external ? (
              <span className="hint">{t('app.externalRunStopItInIts')}</span>
            ) : current?.running ? (
              <button type="button" className="danger-button" onClick={() => void stop()}><Square size={14} /> {t('app.stop')}</button>
            ) : current ? (
              <RunMenu stages={stages} job={current} disabled={!current} onRun={(flags, from) => {
                if (from) requestRebuild({from});
                else if (Object.keys(current.stale || {}).length) requestRebuild({all_stale: true});
                else void run(current, flags);
              }} />
            ) : null}
          </div>
        </header>}

        {notice && <div className="notice" onClick={() => setNotice(null)} role="status">
          {'error' in notice ? errorText(notice.error)
            : 'plan' in notice ? t('workspace.rebuildStarted') + ' · ' + planLabel(notice.plan, t, label)
            : notice.message === 'storyboard.storyboardSaved' && notice.count
              ? t('workspace.storyboardSavedShotsToRebuild', {count: notice.count})
              : t(notice.message)}
          <X size={13} />
        </div>}
        {current?.status?.state === 'failed' && (
          <div className="notice is-error" role="alert">
            {t('workspace.failedAt', {stage: stages.find(({key}) => key === current.status?.stage)?.label || current.status.stage || 'WorldMax'})}
            {current.status.detail && ' · ' + errorText(current.status.detail)}
            <button type="button" className="link-button"
              onClick={() => Object.keys(current.stale || {}).length
                ? requestRebuild({all_stale: true})
                : void run(current, [])}>{t('app.resumeHere')}</button>
          </div>
        )}
        {detail && detail.id === selected && Object.keys(detail.meta.stale || {}).length > 0 && !current?.running && (
          <div className="notice is-warning" role="status">
            {t('workspace.pendingChangesInDownstreamFilesStill', {stages: describeStale(detail.meta.stale, label, separator)})}
            <button type="button" className="link-button" onClick={() => requestRebuild({all_stale: true})}>{t('app.reviewAndRebuild')}</button>
          </div>
        )}

        {current && catalog ? (
          <>
            {progressOpen && <StageTimeline catalog={catalog} job={current} lastStage={lastStage} lastDetail={lastDetail}
              onPick={(stage) => {setTab(tabForStage(stage)); setProgressOpen(false);}} />}

            <section className="content">
              {!detail || detail.id !== selected ? (
                <div className="artifact-empty">{t('app.loading')}</div>
              ) : tab === 'log' ? (
                <div className="log-with-events">
                  <LogView job={detail} lines={logLines} stages={stages} />
                  <EventPanel job={detail.id} stages={stages.map(step => step.key)}
                    shots={(detail.shots ?? []).map(shot => shot.idx)}
                    running={Boolean(current?.running)} />
                </div>
              ) : tab === 'canvas' ? (
                <CanvasView key={detail.id} job={detail} summary={current} catalog={catalog}
                  preview={layer === 'preview' ? route.preview : ''} onClosePreview={closeLayer}
                  onPreview={preview => navigate({layer: 'preview', preview})} onRebuild={requestRebuild} />
              ) : (
                <ArtifactView job={detail} tab={tab} catalog={catalog}
                  onSaved={(result, message) => void handleSaved(result, message)}
                  onRequestRebuild={requestRebuild} />
              )}
            </section>
          </>
        ) : !ready || selected ? <div className="artifact-empty">{t('app.loading')}</div> : jobs.length ? (
          <JobHome jobs={jobs} recent={recent()} onOpen={openJob} onNew={openNew} onDelete={setDeleteTarget}
            status={route.status} search={route.search} list={route.list} change={navigate}/>
        ) : (
          <section className="welcome">
            <img src={theme === 'dark' ? '/worldmax-light.svg' : '/worldmax-dark.svg'} alt="WorldMax" />
            <p>{t('app.startWithAnIdeaBuildA')}</p>
            <button type="button" className="primary-button" onClick={openNew}><Play size={15} /> {t('app.newVideo')}</button>
          </section>
        )}

        {current?.running && (
          <footer className="live-log" ref={logRef}>
            {logLines.slice(-4).map((line, index) => <div key={index}>{line}</div>)}
          </footer>
        )}
      </main>

      {newOpen && catalog && (
        <NewProjectDialog open={newOpen} catalog={catalog} busy={creating} error={createError}
          videoBackend={config?.video_backend ?? 'api'} profiles={config?.profiles}
          onCreate={(body) => void create(body)} onClose={closeLayer} />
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
            </header>
            <div className="dialog-copy">
              <h2>{t('app.deleteProject2')}</h2>
              <p><strong>{deleteTarget.title || deleteTarget.idea.slice(0, 30)}</strong> {t('app.andItsScreenplayWorldShotsAnd')}</p>
            </div>
            <div className="dialog-actions">
              <button type="button" onClick={() => setDeleteTarget(null)}>{t('app.cancel')}</button>
              <button type="button" className="danger" onClick={() => void remove(deleteTarget)}>{t('app.delete')}</button>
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
        <Play size={14} /> {overrides.shots_limit ? (pending.length ? t('app.resumePreview') : t('app.reassemblePreview')) : (pending.length ? t('app.resume') : t('app.reassemble'))}
      </button>
      <button type="button" className="icon-button" onClick={() => setOpen((value) => !value)} aria-label={t('app.moreRunOptions')}>
        <ChevronDown size={16} />
      </button>
      {open && (
        <div className="run-menu-pop">
          <p>{t('app.resumingUsesTheSettingsSavedWith')}</p>
          {overrides.shots_limit ? (
            <button type="button" onClick={() => { setOpen(false); onRun(['--all-shots']); }}>
              {t('workspace.finishFilmPreviewLimit', {count: overrides.shots_limit})}
            </button>
          ) : (
            <button type="button" onClick={() => { setOpen(false); onRun(['--shots-limit', String(half)]); }}>
              {t('workspace.previewFirstShots', {count: half})}
            </button>
          )}
          <hr />
          <p>{t('app.rebuildAffectedStagesAndMoveOld')}</p>
          {stages.filter(({key}) => key !== 'script').map(({key: stage, label}) => (
            <button key={stage} type="button" onClick={() => { setOpen(false); onRun([], stage); }}>
              {t('workspace.rebuildFrom', {stage: label})}
            </button>
          ))}
          <hr />
          <button type="button" onClick={() => { setOpen(false); onRun(['--video-backend', 'api']); }}>
            {t('app.generateRemainingClipsViaTheGateway')}
          </button>
        </div>
      )}
    </div>
  );
}
