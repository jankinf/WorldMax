import {useEffect, useState} from 'react';
import {fetchJobEvents} from './api';
import {useI18n} from './i18n';
import type {JobEvents, RunLogEvent} from './types';

const HIDDEN = new Set(['time', 'run_id', 'event', 'stage', 'shot', 'frames']);

function extras(row: RunLogEvent): string[] {
  return Object.entries(row)
    .filter(([key, value]) => !HIDDEN.has(key) &&
      ['string', 'number', 'boolean'].includes(typeof value))
    .slice(0, 6)
    .map(([key, value]) => `${key}=${value}`);
}

function severity(name: string): string {
  if (name.endsWith('.failed') || name.endsWith('.interrupted') ||
      ['task.unconfirmed', 'task.failed', 'task.rejected'].includes(name)) return 'is-error';
  if (['clip.attempt', 'task.poll_retry', 'coder.repair', 'task.resumed',
       'task.download_resumed'].includes(name)) return 'is-warn';
  return '';
}

export function EventPanel({job, stages, shots, running, filter}: {
  job: string;
  stages: string[];
  shots: number[];
  running: boolean;
  filter?: {stage?: string; shot?: string};
}) {
  const {t, label} = useI18n();
  const [data, setData] = useState<JobEvents | null>(null);
  const [failed, setFailed] = useState(false);
  const [run, setRun] = useState('');
  const [stage, setStage] = useState('');
  const [shot, setShot] = useState('');
  const [tick, setTick] = useState(0);

  useEffect(() => {
    setRun('');
    setStage('');
    setShot('');
  }, [job]);

  // A canvas node click narrows the panel to that stage/shot, while the
  // dropdowns remain usable on their own in the run-log tab.
  useEffect(() => {
    setStage(filter?.stage ?? '');
    setShot(filter?.shot ?? '');
  }, [filter?.stage, filter?.shot]);

  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const result = await fetchJobEvents(job, {run, stage, shot});
        if (live) {
          setData(result);
          setFailed(false);
        }
      } catch {
        if (live) {
          setData(null);
          setFailed(true);
        }
      }
    })();
    return () => { live = false; };
  }, [job, run, stage, shot, tick]);

  // The SSE stream only carries text lines. While a run is active, poll the
  // structured rows so a failure shows up without a manual refresh.
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setTick(value => value + 1), 5000);
    return () => window.clearInterval(timer);
  }, [running]);

  return (
    <aside className="event-panel">
      <header>
        <h3>{t('结构化事件')}</h3>
        <button type="button" onClick={() => setTick(value => value + 1)}>{t('刷新')}</button>
      </header>
      <div className="event-filters">
        <label>{t('执行')}
          <select value={run} onChange={event => setRun(event.target.value)}>
            <option value="">{t('全部')}</option>
            {(data?.runs ?? []).map(item => (
              <option key={item.run_id} value={item.run_id}>{item.operation || item.run_id}</option>
            ))}
          </select>
        </label>
        <label>{t('阶段')}
          <select value={stage} onChange={event => setStage(event.target.value)}>
            <option value="">{t('全部')}</option>
            {stages.map(key => <option key={key} value={key}>{label(key)}</option>)}
          </select>
        </label>
        <label>{t('镜头')}
          <select value={shot} onChange={event => setShot(event.target.value)}>
            <option value="">{t('全部')}</option>
            {shots.map(idx => <option key={idx} value={idx}>#{idx}</option>)}
          </select>
        </label>
      </div>
      <p className="event-summary">
        {data?.truncated
          ? t('仅显示最近 {count} 条', {count: data.events.length})
          : t('共 {count} 条', {count: data?.events.length ?? 0})}
      </p>
      {failed ? <p className="event-empty">{t('事件数据不可用')}</p> : (
        <ol className="event-list">
          {(data?.events ?? []).map((row, index) => {
            const extra = extras(row);
            return (
              <li key={`${row.run_id}-${index}`} className={severity(row.event)}>
                <div className="event-row">
                  <span className="event-time">{row.time.slice(11, 23)}</span>
                  <code>{row.event}</code>
                  {row.stage && <span className="event-tag">{label(row.stage)}</span>}
                  {row.shot !== undefined && <span className="event-tag">#{row.shot}</span>}
                  {row.elapsed_ms !== undefined &&
                    <span className="event-tag">{(row.elapsed_ms / 1000).toFixed(1)}s</span>}
                </div>
                {row.error && <p className="event-error">{row.error}</p>}
                {extra.length > 0 && <p className="event-extra">{extra.join(' · ')}</p>}
                {row.frames && row.frames.length > 0 && (
                  <details>
                    <summary>{t('调用栈')}</summary>
                    <ol>{row.frames.map((frame, i) => (
                      <li key={i}>{frame.file}:{frame.line} · {frame.function}</li>
                    ))}</ol>
                  </details>
                )}
              </li>
            );
          })}
        </ol>
      )}
      {!failed && !data?.events.length && <p className="event-empty">{t('暂无事件')}</p>}
    </aside>
  );
}
