import {useI18n} from './i18n';
import type {ShotSchedule} from './types';

const labels = {parallel: 'schedule.parallel', anchor: 'schedule.anchored', serial: 'schedule.sequential'} as const;

export function ScheduleView({schedule, current, select}: {
  schedule: ShotSchedule;
  current: number;
  select: (idx: number) => void;
}) {
  const {t, separator} = useI18n();
  const cut = schedule.boundaries.find((row) => row.after === current);
  if (!schedule.levels.some((level) => level.includes(current))) return null;
  return (
    <section className="shot-schedule" aria-label={t('schedule.videoSchedule')}>
      <div className="schedule-row">
        <strong>{t('schedule.generationOrder')}</strong>
        <div className="schedule-levels">
          {schedule.levels.map((level, index) => (
            <div className="schedule-level" key={index}>
              <span>{t('workspace.group', {index: index + 1})}</span>
              {level.map((idx) => (
                <button key={idx} type="button" aria-pressed={idx === current}
                  onClick={() => select(idx)}>{t('workspace.shot', {index: idx + 1})}</button>
              ))}
            </div>
          ))}
        </div>
      </div>
      {cut ? (
        <div className="schedule-row">
          <strong>{cut.before + 1} → {cut.after + 1}</strong>
          <span className="tag">{t(labels[cut.mode])}</span>
          {cut.reason || (cut.mode === 'serial' && cut.role === 'reference') ? (
            <span>{t('schedule.entitySamplingUnavailableShotsRunIn')}</span>
          ) : (
            <>
              <meter min="0" max="1" value={cut.score} aria-label={t('schedule.entityOverlap')} />
              <span>{t('schedule.overlap')} {(cut.score * 100).toFixed(1)}%</span>
              <span>{t('schedule.sharedEntities')} {cut.shared.join(separator) || t('artifact.none')}</span>
            </>
          )}
        </div>
      ) : <span>{t('schedule.firstShotTheApiBackendCan')}</span>}
    </section>
  );
}
