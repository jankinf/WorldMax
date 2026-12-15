import {useI18n, type MessageKey, type Translate} from './i18n';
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
  const {t, errorText} = useI18n();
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
                (isCurrent && lastDetail) || entry?.progress?.detail || t('运行中')}</span>}
              {status === 'done' && <span className="step-detail">{summarize(key, done[key], t)}</span>}
              {status === 'failed' && <span className="step-detail">{t('失败 · 可续跑')}</span>}
            </button>
          </li>
        );
      })}
      {job?.error && (
        <li className="timeline-error"><XCircle size={13} /> {errorText(job.error)}</li>
      )}
    </ol>
  );
}

function summarize(key: string, stage: Record<string, unknown>, t: Translate): string {
  const quantity = (field: string, unit: MessageKey, fallback = '?') => {
    const count = String(stage[field] ?? fallback);
    return `${count} ${t(unit, {count: Number(count)})}`;
  };
  const seconds = Math.round(Number(stage.seconds ?? 0));
  switch (key) {
    case 'script':
      return `${quantity('beats', '个情节')} · ${quantity('characters', '个角色')}`;
    case 'world':
      return `${quantity('modules', '个模块')} · ${quantity('sessions', '轮')}`;
    case 'storyboard':
      return `${quantity('shots', '个镜头')} · ${seconds} ${t('秒')}`;
    case 'assets':
      return [quantity('characters', '个角色', '0'), quantity('locations', '个场景', '0'),
        quantity('props', '个道具', '0')].join(' / ');
    case 'shots':
      return `${stage.coded ?? 0} / ${quantity('total', '个 proxy', '0')}`;
    case 'references':
      return `${stage.done ?? 0} / ${quantity('total', '张参考帧', '0')}`;
    case 'video':
      return `${stage.done ?? 0} / ${quantity('total', '个片段', '0')}${stage.degraded ? ' ' + t('· 有降级') : ''}`;
    case 'final':
      return `${seconds} ${t('秒成片')}`;
    default:
      return '';
  }
}
