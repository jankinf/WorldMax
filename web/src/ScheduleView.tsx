import type {ShotSchedule} from './types';

const labels = {parallel: '并行', anchor: '锚定', serial: '串行'};

export function ScheduleView({schedule, current, select}: {
  schedule: ShotSchedule;
  current: number;
  select: (idx: number) => void;
}) {
  const cut = schedule.boundaries.find((row) => row.after === current);
  if (!schedule.levels.some((level) => level.includes(current))) return null;
  return (
    <section className="shot-schedule" aria-label="视频调度">
      <div className="schedule-row">
        <strong>生成顺序</strong>
        <div className="schedule-levels">
          {schedule.levels.map((level, index) => (
            <div className="schedule-level" key={index}>
              <span>第 {index + 1} 组</span>
              {level.map((idx) => (
                <button key={idx} type="button" aria-pressed={idx === current}
                  onClick={() => select(idx)}>镜头 {idx}</button>
              ))}
            </div>
          ))}
        </div>
      </div>
      {cut ? (
        <div className="schedule-row">
          <strong>{cut.before} → {cut.after}</strong>
          <span className="tag">{labels[cut.mode]}</span>
          {cut.reason || (cut.mode === 'serial' && cut.role === 'reference') ? (
            <span>实体采样不可用，按顺序生成，仅参考外观。</span>
          ) : (
            <>
              <meter min="0" max="1" value={cut.score} aria-label="实体重叠率" />
              <span>重叠 {(cut.score * 100).toFixed(1)}%</span>
              <span>共享实体 · {cut.shared.join('、') || '无'}</span>
            </>
          )}
        </div>
      ) : <span>起始镜头 · 同组镜头可在 API 后端并发生成。</span>}
    </section>
  );
}
