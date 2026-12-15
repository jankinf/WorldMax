import {planLabel} from './messages';
import {LanguageSelect, useI18n} from './i18n';
import {useEffect, useState} from 'react';
import {Clapperboard, Loader2, RotateCcw, X} from 'lucide-react';
import {postJson} from './api';
import type {JobDetail, RebuildPlan} from './types';

const STAGE_LABELS: Record<string, string> = {
  screenplay: '剧本', world: '世界', storyboard: '分镜', assets: '资产库',
  shots: '镜头编排', references: '参考帧', video: '视频', final: '成片',
};

export function describeStale(stale: Record<string, {reason?: string}> | undefined, label: (key: string) => string, separator: string): string {
  const keys = Object.keys(stale || {});
  return keys.map((key) => label(STAGE_LABELS[key] || key)).join(separator);
}

export function RebuildDialog({job, request, onClose, onStarted}: {
  job: JobDetail;
  request: Record<string, unknown> | null;
  onClose: () => void;
  onStarted: (plan: RebuildPlan) => void;
}) {
  const {t, separator, label, errorText} = useI18n();
  const [plan, setPlan] = useState<RebuildPlan | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!request) {
      setPlan(null);
      setError('');
      return;
    }
    let alive = true;
    setPlan(null);
    setError('');
    void postJson<RebuildPlan>('/api/rebuild/plan', {job: job.id, ...request})
      .then((result) => alive && setPlan(result))
      .catch((exc) => alive && setError(exc instanceof Error ? exc.message : String(exc)));
    return () => { alive = false; };
  }, [job.id, request]);

  if (!request) return null;
  const start = async () => {
    if (!plan || busy) return;
    setBusy(true);
    setError('');
    try {
      const result = await postJson<RebuildPlan>('/api/rebuild', {job: job.id, ...request, revision: plan.revision});
      onStarted(result);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}>
      <section className="project-dialog" role="dialog" aria-modal="true" aria-labelledby="rebuild-title">
        <header className="dialog-head">
          <span className="dialog-icon"><RotateCcw size={18} /></span>
          <div className="dialog-copy">
            <h2 id="rebuild-title">{t('重新生成')}</h2>
            <p>{plan ? planLabel(plan, t, label) : t('正在计算受影响的范围…')}</p>
          </div>
          <LanguageSelect />
          <button type="button" className="icon-button" onClick={onClose} disabled={busy} aria-label={t('关闭')}><X size={16} /></button>
        </header>

        {error && <p className="form-error" role="alert">{errorText(error)}</p>}
        {!plan && !error && <p className="hint"><Loader2 size={14} className="spin" /> {t('读取本次修改影响到的阶段…')}</p>}
        {plan && (
          <>
            <div className="plan-counts">
              <span><b>{plan.counts.shots_restaged}</b> {t('个镜头重排', {count: plan.counts.shots_restaged})}</span>
              <span><b>{plan.counts.image_calls}</b> {t('张参考帧', {count: plan.counts.image_calls})}</span>
              <span><b>{plan.counts.video_clips}</b> {t('段视频', {count: plan.counts.video_clips})}</span>
            </div>
            <div className="plan-columns">
              <div>
                <h3>{t('会重做')}</h3>
                <ul className="plan-list">
                  {plan.stages.map((stage, index) => (
                    <li key={`${stage.stage}-${index}`}>
                      {label(STAGE_LABELS[stage.stage] || stage.stage)}
                      {stage.shots?.length ? ` · ${t('镜头')} ${stage.shots.map((idx) => idx + 1).join(separator)}` : ''}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h3>{t('会保留')}</h3>
                <ul className="plan-list is-keep">{plan.keep.map((item) => <li key={item}>{label(item)}</li>)}</ul>
              </div>
            </div>
            <p className="hint"><Clapperboard size={13} /> {t('旧文件会移到项目的 archive/，不会删除。开始后按流水线日志显示进度。')}</p>
          </>
        )}

        <div className="dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>{t('取消')}</button>
          <button type="button" className="primary" onClick={() => void start()} disabled={busy || !plan}>
            {busy ? <><Loader2 size={14} className="spin" /> {t('开始中…')}</> : t('开始重建')}
          </button>
        </div>
      </section>
    </div>
  );
}
