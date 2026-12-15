import {useI18n} from './i18n';
import type {ShotSchedule} from './types';

const labels = {parallel: '并行', anchor: '锚定', serial: '串行'} as const;

export function ScheduleView({schedule, current, select}: {
  schedule: ShotSchedule;
  current: number;
  select: (idx: number) => void;
}) {
  const {t, separator} = useI18n();
  const cut = schedule.boundaries.find((row) => row.after === current);
  if (!schedule.levels.some((level) => level.includes(current))) return null;
  return (
    <section className="shot-schedule" aria-label={t('视频调度')}>
      <div className="schedule-row">
        <strong>{t('生成顺序')}</strong>
        <div className="schedule-levels">
          {schedule.levels.map((level, index) => (
            <div className="schedule-level" key={index}>
              <span>{t('第 {index} 组', {index: index + 1})}</span>
              {level.map((idx) => (
                <button key={idx} type="button" aria-pressed={idx === current}
                  onClick={() => select(idx)}>{t('镜头 {index}', {index: idx + 1})}</button>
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
            <span>{t('实体采样不可用，按顺序生成，仅参考外观。')}</span>
          ) : (
            <>
              <meter min="0" max="1" value={cut.score} aria-label={t('实体重叠率')} />
              <span>{t('重叠')} {(cut.score * 100).toFixed(1)}%</span>
              <span>{t('共享实体 ·')} {cut.shared.join(separator) || t('无')}</span>
            </>
          )}
        </div>
      ) : <span>{t('起始镜头 · 同组镜头可在 API 后端并发生成。')}</span>}
    </section>
  );
}
