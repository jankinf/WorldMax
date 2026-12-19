import {useEffect, useRef, useState} from 'react';
import {ArrowRight, Clapperboard, LayoutGrid, List, Pencil, Plus, Search, Trash2, X} from 'lucide-react';
import {postJson, shotUrl} from './api';
import {useI18n} from './i18n';
import type {JobSummary} from './types';

const name = (j: JobSummary) => j.title || j.idea.slice(0, 40) || j.id;
const time = (j: JobSummary) => j.updated || Date.parse(j.status?.updated || j.created) || 0;
function matching(jobs: JobSummary[], search: string) {
  const text = search.trim().toLowerCase();
  return jobs.filter(j => `${j.title} ${j.idea} ${j.id}`.toLowerCase().includes(text)).sort((a,b) => time(b) - time(a));
}
export function jobState(j: JobSummary) {
  if (j.running) return 'running';
  if (j.status?.state === 'failed' || j.error || j.stages.final?.error) return 'failed';
  if (j.status?.state === 'interrupted') return 'interrupted';
  if (Object.keys(j.stale || {}).length) return 'stale';
  if (j.stages.final?.finished || j.final) return j.params.shots_limit ? 'preview' : 'done';
  return 'pending';
}

export function JobTitle({job, refresh, onError}: {job: JobSummary; refresh: () => Promise<unknown>; onError: (error: string) => void}) {
  const {t} = useI18n();
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  async function save(title: string) {
    setEditing(false);
    if (!title || title === name(job)) return;
    setSaving(true);
    try {
      await postJson('/api/edit', {job: job.id, kind: 'rename', payload: {title}});
      await refresh();
    } catch (e) { onError(e instanceof Error ? e.message : String(e)); }
    finally { setSaving(false); }
  }
  return <div className="title-block hub-title">
    {editing ? <input autoFocus maxLength={100} defaultValue={name(job)} aria-label={t('hub.rename')}
      onFocus={e => e.target.select()} onBlur={e => void save(e.target.value.trim())}
      onKeyDown={e => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') {e.currentTarget.value = ''; setEditing(false);}
      }}/> : <><h1 onDoubleClick={() => !job.running && !saving && setEditing(true)}>{name(job)}</h1>
      {!job.running && <button className="hub-icon" disabled={saving} title={t('hub.rename')} onClick={() => setEditing(true)}><Pencil size={13}/></button>}</>}
  </div>;
}

function Cover({job}: {job: JobSummary}) {
  const {t} = useI18n();
  const ref = useRef<HTMLSpanElement>(null);
  const [visible, setVisible] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), {rootMargin: '160px'});
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  const src = job.final ? 'final/final.mp4' : 'shots/shot_000/video.mp4';
  return <span ref={ref} className="hub-cover">
    <Clapperboard size={32} strokeWidth={1.3}/>
    {visible && (job.final || job.first) && !failed ? <video muted loop playsInline preload="metadata"
      src={shotUrl(job.id, src, String(job.final || job.first)) + '#t=0.1'}
      onLoadedMetadata={e => setSeconds(Math.round(e.currentTarget.duration))} onError={() => setFailed(true)}
      onPointerEnter={e => void e.currentTarget.play().catch(() => {})} onPointerLeave={e => e.currentTarget.pause()}/>
      : visible && job.reference ? <img alt="" src={shotUrl(job.id, 'shots/shot_000/reference.png', String(job.reference))}/> : null}
    {seconds > 0 && Number.isFinite(seconds) && <small>{!job.final && t('hub.first') + ' · '}{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</small>}
  </span>;
}

function SearchBox({value, change, focus}: {value: string; change: (text: string) => void; focus?: boolean}) {
  const {t} = useI18n();
  return <label className="hub-search"><Search size={16}/><input type="search" autoFocus={focus} placeholder={t('hub.search')}
    aria-label={t('hub.search')} value={value} onChange={e => change(e.target.value)}/></label>;
}

type Shared = {jobs: JobSummary[]; onOpen: (id: string) => void};
type Filters = {search: string; status: string; list: boolean};
export function JobHome({jobs, onOpen, recent, onNew, onDelete, search, status, list, change}: Shared & Filters & {
  recent: string; onNew: () => void; onDelete: (job: JobSummary) => void;
  change: (patch: Partial<Filters>, replace?: boolean) => void;
}) {
  const {t} = useI18n();
  const last = jobs.find(j => j.id === recent);
  const filtered = matching(jobs, search);
  const states = ['running','done','failed','pending','stale','preview','interrupted'] as const;
  const shown = filtered.filter(j => !status || jobState(j) === status);
  return <section className="job-home"><div className="hub-inner">
    <header className="hub-line"><h1>{t('hub.all')} <small>{jobs.length}</small></h1>
      <button className="primary-button" onClick={onNew}><Plus size={16}/>{t('app.newVideo')}</button></header>
    {last && !search && !status && <button className="hub-resume" onClick={() => onOpen(last.id)}>
      {t('hub.resume')}<span>{name(last)}</span><ArrowRight size={15}/></button>}
    <div className="hub-tools">
      <SearchBox value={search} change={search => change({search}, true)}/>
      <select aria-label={t('hub.tasks')} value={status} onChange={e => change({status: e.target.value})}>
        <option value="">{t('hub.all')}</option>
        {states.map(state => <option key={state} value={state}>{t(`hub.${state}`)} · {filtered.filter(j => jobState(j) === state).length}</option>)}
      </select>
      <div className="hub-layout">{[LayoutGrid, List].map((Icon,i) => <button key={i} className="hub-icon" aria-pressed={list === Boolean(i)}
        title={t(i ? 'hub.list' : 'hub.grid')} onClick={() => change({list: Boolean(i)})}><Icon size={16}/></button>)}</div>
    </div>
    {!shown.length && <div className="hub-empty">{t('hub.empty')} <button className="link-button" onClick={() => change({status: '', search: ''})}>{t('hub.reset')}</button></div>}
    <div className={`hub-cards${list ? ' as-list' : ''}`}>{shown.map(job => <article key={job.id}>
      <button className="job-card-open" onClick={() => onOpen(job.id)}>
        <Cover key={`${job.final}-${job.first}`} job={job}/>
        <span className="hub-copy"><strong title={name(job)}>{name(job)}</strong>
          <span className="hub-meta"><span className="job-state" data-state={jobState(job)}>{t(`hub.${jobState(job)}`)}</span>
            {time(job) > 0 && <time title={t('hub.updated')}>{new Date(time(job)).toLocaleString(document.documentElement.lang, {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'})}</time>}
          </span></span>
      </button>
      {!job.running && <button className="hub-icon hub-delete" title={t('app.deleteProject')} onClick={() => onDelete(job)}><Trash2 size={14}/></button>}
    </article>)}</div>
  </div></section>;
}

export function JobDrawer({jobs, onOpen, onClose, onHome, selected}: Shared & {onClose: () => void; onHome: () => void; selected: string}) {
  const {t} = useI18n();
  const [search, setSearch] = useState('');
  const filtered = matching(jobs, search);
  return <aside className="sidebar job-drawer" aria-label={t('hub.switch')}>
    <header className="hub-line">{t('hub.switch')}<button className="hub-icon" title={t('hub.close')} onClick={onClose}><X size={16}/></button></header>
    <SearchBox focus value={search} change={setSearch}/>
    <div className="project-list">
      {!filtered.length && <p className="hub-empty">{t('hub.empty')}</p>}
      {[true,false].map(running => {
        const group = filtered.filter(j => Boolean(j.running) === running);
        return group.length ? <section key={String(running)}><p className="sidebar-label">{t(running ? 'hub.running' : 'hub.recent')}</p>
          {group.map(job => <button key={job.id} aria-current={job.id === selected} className="project-open" onClick={() => onOpen(job.id)}>
            <span className="project-title">{name(job)}</span><small className="job-state" data-state={jobState(job)}>{t(`hub.${jobState(job)}`)}</small>
          </button>)}
        </section> : null;
      })}
    </div>
    <button className="hub-resume" onClick={onHome}>{t('hub.all')}<ArrowRight size={14}/></button>
  </aside>;
}
