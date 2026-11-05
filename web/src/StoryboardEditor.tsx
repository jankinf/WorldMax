import {useState} from 'react';
import {ArrowDown, ArrowUp, Copy, Plus, Trash2} from 'lucide-react';
import {postJson} from './api';
import {Field, SaveBar, Select, TextArea, TextInput, ToggleChips} from './editing';
import type {Catalog, EditResult, JobDetail, Shot} from './types';

type Props = {
  job: JobDetail;
  catalog: Catalog;
  onSaved: (result: EditResult, message: string) => void;
  onCancel: () => void;
};

type DraftShot = Omit<Shot, 'files'>;

export function StoryboardEditor({job, catalog, onSaved, onCancel}: Props) {
  const [draft, setDraft] = useState<DraftShot[]>(() => (job.shots || []).map((shot) => {
    const copy = structuredClone(shot) as DraftShot & {files?: unknown};
    delete copy.files;
    return copy;
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!job.shots || !job.chain || !job.world) return null;

  const plotFor = (plotId: number) => job.chain!.plots.find((plot) => plot.plotId === plotId);
  const placeFor = (plotId: number) => job.world!.locations.find((row) => row.name === plotFor(plotId)?.location);

  const setShot = (index: number, patch: Partial<DraftShot>) =>
    setDraft((current) => current.map((shot, i) => i === index ? {...shot, ...patch} : shot));
  const remove = (index: number) => setDraft((current) => current.filter((_, i) => i !== index));
  const duplicate = (index: number) => setDraft((current) => {
    const copy = structuredClone(current[index]);
    return [...current.slice(0, index + 1), copy, ...current.slice(index + 1)];
  });
  const move = (index: number, delta: number) => setDraft((current) => {
    const next = [...current];
    const target = index + delta;
    if (target < 0 || target >= next.length) return current;
    [next[index], next[target]] = [next[target], next[index]];
    return next;
  });

  const save = async () => {
    setBusy(true);
    setError('');
    try {
      const result = await postJson<EditResult>('/api/edit', {job: job.id, kind: 'storyboard', payload: {shots: draft}});
      onSaved(result, result.affectedShots?.length
        ? `分镜已保存；${result.affectedShots.length} 个镜头需要重做。`
        : '分镜已保存。');
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="artifact-stack edit-form">
      <header className="artifact-head">
        <div>
          <h2>编辑分镜</h2>
          <p>每个镜头必须落在所属情节的场景里；机位和站位只能取世界里已有的 id。保存后按提示重做受影响镜头。</p>
        </div>
      </header>
      {draft.map((shot, index) => {
        const plot = plotFor(shot.plotId);
        const place = placeFor(shot.plotId);
        const castOptions = plot?.involvedCharacters || [];
        const propOptions = plot?.keyProps || [];
        const cameras = (place?.cameras || []).map((camera) => ({value: camera.id, label: `${camera.id}${camera.note ? ` · ${camera.note}` : ''}`}));
        if (!cameras.some((camera) => camera.value === shot.cameraPreset)) cameras.push({value: shot.cameraPreset, label: shot.cameraPreset});
        const marks = (place?.marks || []).map((mark) => ({value: mark.id, label: `${mark.id}${mark.note ? ` · ${mark.note}` : ''}`}));
        const setMark = (name: string, mark: string) => setShot(index, {marks: {...(shot.marks || {}), [name]: mark}});
        return (
          <section className="edit-card shot-edit-card" key={index}>
            <header className="shot-edit-head">
              <b>镜头 {index + 1}</b>
              <Select value={String(shot.plotId)} options={job.chain!.plots.map((item) => ({value: String(item.plotId), label: `情节 ${item.plotId} · ${item.title}`}))}
                onChange={(value) => setShot(index, {plotId: Number(value), cast: [], props: [], marks: {}, dialogue: []})} />
              <span className="tag is-muted">{plot?.location || '—'}</span>
              <span className="tag is-muted">{plot?.timeOfDay || '单一光照'}</span>
              <div className="shot-edit-tools">
                <button type="button" className="icon-button" onClick={() => move(index, -1)} disabled={index === 0} title="上移"><ArrowUp size={14} /></button>
                <button type="button" className="icon-button" onClick={() => move(index, 1)} disabled={index === draft.length - 1} title="下移"><ArrowDown size={14} /></button>
                <button type="button" className="icon-button" onClick={() => duplicate(index)} title="复制"><Copy size={14} /></button>
                <button type="button" className="icon-button" onClick={() => remove(index)} title="删除"><Trash2 size={14} /></button>
              </div>
            </header>
            <div className="edit-grid">
              <Field label="景别"><Select value={shot.shotSize} options={catalog.shotSizes} onChange={(value) => setShot(index, {shotSize: value})} /></Field>
              <Field label="运镜"><Select value={shot.cameraMove} options={catalog.cameraMoves} onChange={(value) => setShot(index, {cameraMove: value})} /></Field>
              <Field label="起始机位"><Select value={shot.cameraPreset} options={cameras} onChange={(value) => setShot(index, {cameraPreset: value})} /></Field>
              <Field label="机位组" hint="相同编号 + 同一情节 = 延续上一镜"><TextInput type="number" value={shot.camIdx} onChange={(value) => setShot(index, {camIdx: Number(value) || 0})} /></Field>
            </div>
            <Field label="首帧画面" hint="第一帧的静态快照：景别、构图、站位、朝向、光线；不写进行中的动作">
              <TextArea value={shot.ffDesc} rows={3} onChange={(value) => setShot(index, {ffDesc: value})} />
            </Field>
            <Field label="运动" hint="这 10 秒内的镜头运动与画面内运动">
              <TextArea value={shot.motionDesc} rows={3} onChange={(value) => setShot(index, {motionDesc: value})} />
            </Field>
            <Field label="声音"><TextArea value={shot.audioDesc || ''} rows={2} onChange={(value) => setShot(index, {audioDesc: value})} /></Field>
            <Field label="出场角色"><ToggleChips options={castOptions} value={shot.cast || []}
              onChange={(value) => {
                const fallback = marks[0]?.value || '';
                const nextMarks = Object.fromEntries(Object.entries(shot.marks || {}).filter(([name]) => value.includes(name)));
                for (const name of value) nextMarks[name] = nextMarks[name] || fallback;
                setShot(index, {
                  cast: value,
                  marks: nextMarks,
                  dialogue: (shot.dialogue || []).filter((line) => value.includes(line.character)),
                });
              }} /></Field>
            <Field label="关键道具"><ToggleChips options={propOptions} value={shot.props || []} onChange={(value) => setShot(index, {props: value})} /></Field>
            {(shot.cast || []).length > 0 && marks.length > 0 && (
              <div className="edit-grid">
                {(shot.cast || []).map((name) => (
                  <Field key={name} label={`${name} 站位`}>
                    <Select value={(shot.marks || {})[name] || marks[0]?.value || ''} options={marks}
                      onChange={(value) => setMark(name, value)} />
                  </Field>
                ))}
              </div>
            )}
            <div className="shot-derived">
              <span>场景状态：{plot?.locationState || '常态'}</span>
              {Object.entries(plot?.propStates || {}).map(([name, state]) => <span key={name}>{name}：{state}</span>)}
            </div>
            <h4>台词</h4>
            {(shot.dialogue || []).length === 0 && <p className="muted">（本镜无对白）</p>}
            {(shot.dialogue || []).map((line, lineIndex) => (
              <div className="dialogue-row" key={lineIndex}>
                <select value={line.character} onChange={(event) => setShot(index, {
                  dialogue: (shot.dialogue || []).map((item, j) => j === lineIndex ? {...item, character: event.target.value} : item),
                })}>
                  {(shot.cast || []).map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
                <TextInput value={line.line} onChange={(value) => setShot(index, {
                  dialogue: (shot.dialogue || []).map((item, j) => j === lineIndex ? {...item, line: value} : item),
                })} placeholder="台词" />
                <button type="button" className="link-danger" onClick={() => setShot(index, {dialogue: (shot.dialogue || []).filter((_, j) => j !== lineIndex)})}><Trash2 size={13} /></button>
              </div>
            ))}
            <button type="button" className="ghost-button" disabled={(shot.cast || []).length === 0}
              onClick={() => setShot(index, {dialogue: [...(shot.dialogue || []), {character: (shot.cast || [])[0], line: ''}]})}>
              <Plus size={13} /> 添加台词
            </button>
          </section>
        );
      })}
      <SaveBar busy={busy} error={error} onCancel={onCancel} onSave={() => void save()} />
    </div>
  );
}
