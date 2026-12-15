import {Check, CircleDashed, Loader2, MinusCircle, XCircle} from 'lucide-react';
import type {Catalog, JobSummary} from './types';

type Props = {
  catalog: Catalog;
  job: JobSummary | null;
  lastStage: string;
  lastDetail: string;
  onPick: (stage: string) => void;
};

export function StageTimeline({catalog, job, lastStage, lastDetail, onPick}: Props) {
  const done = job?.stages || {};
  const activeStage = job?.status?.state === 'running' ? job.status.stage : undefined;
  let activeIndex = catalog.stages.findIndex(({key}) => key === activeStage && !done[key]?.finished);
  if (activeIndex < 0) activeIndex = catalog.stages.findIndex(({key}) => !done[key]?.finished || done[key]?.error);
  if (activeIndex < 0) activeIndex = catalog.stages.length;

  return (
    <ol className="timeline">
      {catalog.stages.map((meta, index) => {
        const {key} = meta;
        const entry = done[key];
        const status = entry?.error ? 'failed' : entry?.finished ? 'done'
          : job?.running && index === activeIndex ? 'running' : index < activeIndex ? 'pending' : 'waiting';
        const isCurrent = lastStage === key;
        return (
          <li key={key} className={`timeline-step is-${status}${isCurrent ? ' is-current' : ''}`}>
            <button type="button" onClick={() => onPick(key)} title={`${meta.agent} · ${meta.desc}`}>
              <span className="step-dot">
                {status === 'done' ? <Check size={12} /> : status === 'running' ? <Loader2 size={12} className="spin" />
                  : status === 'failed' ? <XCircle size={12} />
                  : status === 'pending' ? <MinusCircle size={12} /> : <CircleDashed size={12} />}
              </span>
              <span className="step-label">{meta.label}</span>
              {status === 'running' && <span className="step-detail">{
                entry?.progress?.total ? `${entry.progress.done}/${entry.progress.total}` :
                (isCurrent && lastDetail) || entry?.progress?.detail || '运行中'}</span>}
              {status === 'done' && <span className="step-detail">{summarize(key, done[key])}</span>}
              {status === 'failed' && <span className="step-detail">失败 · 可续跑</span>}
            </button>
          </li>
        );
      })}
      {job?.error && (
        <li className="timeline-error"><XCircle size={13} /> {job.error}</li>
      )}
    </ol>
  );
}

function summarize(key: string, stage: Record<string, unknown>): string {
  const value = (name: string) => stage[name];
  switch (key) {
    case 'script':
      return `${value('beats') ?? '?'} 情节 · ${value('characters') ?? '?'} 角色`;
    case 'world':
      return `${value('modules') ?? '?'} 个模块 · ${value('sessions') ?? '?'} 轮`;
    case 'storyboard':
      return `${value('shots') ?? '?'} 个镜头 · ${Math.round(Number(value('seconds') ?? 0))} 秒`;
    case 'assets':
      return `${value('characters') ?? 0} 角色 / ${value('locations') ?? 0} 场景 / ${value('props') ?? 0} 道具`;
    case 'shots':
      return `${value('coded') ?? 0} / ${value('total') ?? 0} 个 proxy`;
    case 'references':
      return `${value('done') ?? 0} / ${value('total') ?? 0} 张参考帧`;
    case 'video':
      return `${value('done') ?? 0} / ${value('total') ?? 0} 段${value('degraded') ? ' · 有降级' : ''}`;
    case 'final':
      return `${Math.round(Number(value('seconds') ?? 0))} 秒成片`;
    default:
      return '';
  }
}
