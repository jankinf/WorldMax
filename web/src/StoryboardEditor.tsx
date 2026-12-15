import {useI18n, type MessageKey} from './i18n';
import {useState} from 'react';
import {ArrowDown, ArrowUp, Copy, Plus, Trash2} from 'lucide-react';
import {postJson} from './api';
import {Field, SaveBar, Select, TextArea, TextInput, ToggleChips} from './editing';
import type {Catalog, EditResult, JobDetail, Shot} from './types';

type Props = {
  job: JobDetail;
  catalog: Catalog;
  onSaved: (result: EditResult, message: MessageKey) => void;
  onCancel: () => void;
};

type DraftShot = Omit<Shot, 'files'>;

export function StoryboardEditor({job, catalog, onSaved, onCancel}: Props) {
  const {t} = useI18n();
  const [draft, setDraft] = useState<DraftShot[]>(() => (job.shots || []).map((shot) => {
    const copy = structuredClone(shot) as DraftShot & {files?: unknown};
    delete copy.files;
    return copy;
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!job.shots || !job.chain) return null;

  const plotFor = (plotId: number) => job.chain!.plots.find((plot) => plot.plotId === plotId);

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
      onSaved(result, '分镜已保存。');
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
          <h2>{t('编辑分镜')}</h2>
          <p>{t('每个镜头按约两秒一拍写清动作与相机；保存后按提示重做受影响镜头。')}</p>
        </div>
      </header>
      {draft.map((shot, index) => {
        const plot = plotFor(shot.plotId);
        const castOptions = plot?.involvedCharacters || [];
        const propOptions = plot?.keyProps || [];
        return (
          <section className="edit-card shot-edit-card" key={index}>
            <header className="shot-edit-head">
              <b>{t('镜头 {index}', {index: index + 1})}</b>
              <Select value={String(shot.plotId)} options={job.chain!.plots.map((item) => ({value: String(item.plotId), label: `${t('情节')} ${item.plotId} · ${item.title}`}))}
                onChange={(value) => setShot(index, {plotId: Number(value), cast: [], props: [], dialogue: []})} />
              <span className="tag is-muted">{plot?.location || '—'}</span>
              <span className="tag is-muted">{plot?.timeOfDay || t('单一光照')}</span>
              <div className="shot-edit-tools">
                <button type="button" className="icon-button" onClick={() => move(index, -1)} disabled={index === 0} title={t('上移')}><ArrowUp size={14} /></button>
                <button type="button" className="icon-button" onClick={() => move(index, 1)} disabled={index === draft.length - 1} title={t('下移')}><ArrowDown size={14} /></button>
                <button type="button" className="icon-button" onClick={() => duplicate(index)} title={t('复制')}><Copy size={14} /></button>
                <button type="button" className="icon-button" onClick={() => remove(index)} title={t('删除')}><Trash2 size={14} /></button>
              </div>
            </header>
            <div className="edit-grid">
              <Field label={t('景别')}><Select value={shot.shotSize} options={catalog.shotSizes} onChange={(value) => setShot(index, {shotSize: value})} /></Field>
              <Field label={t('运镜')}><Select value={shot.cameraMove} options={catalog.cameraMoves} onChange={(value) => setShot(index, {cameraMove: value})} /></Field>
              <Field label={t('焦距 (mm)')}><TextInput type="number" value={String(shot.lens ?? 35)} onChange={(value) => setShot(index, {lens: Number(value) || 35})} /></Field>
              <Field label={t('机位说明')} hint={t('在哪、朝哪、多高；运镜在这里写清')}><TextInput value={shot.cameraNote || ''} onChange={(value) => setShot(index, {cameraNote: value})} /></Field>
            </div>
            <Field label={t('首帧画面')} hint={t('第一帧的静态快照：景别、构图、站位、朝向、光线；不写进行中的动作')}>
              <TextArea value={shot.ffDesc} rows={3} onChange={(value) => setShot(index, {ffDesc: value})} />
            </Field>
            <Field label={t('逐拍动作')} hint={t('约两秒一拍：t0–t1、动作、相机')}>
              <div className="field-list">
                {(shot.beats || []).map((beat, beatIndex) => (
                  <div className="dialogue-row" key={beatIndex}>
                    <span className="tag is-muted">{beat.t0.toFixed(2)}–{beat.t1.toFixed(2)}s</span>
                    <TextArea value={beat.action} rows={2}
                      onChange={(value) => setShot(index, {beats: (shot.beats || []).map((item, j) => j === beatIndex ? {...item, action: value} : item)})} />
                    <TextInput value={beat.camera || ''}
                      onChange={(value) => setShot(index, {beats: (shot.beats || []).map((item, j) => j === beatIndex ? {...item, camera: value} : item)})} />
                  </div>
                ))}
              </div>
            </Field>
            <Field label={t('声音')}><TextArea value={shot.audioDesc || ''} rows={2} onChange={(value) => setShot(index, {audioDesc: value})} /></Field>
            <Field label={t('出场角色')}><ToggleChips options={castOptions} value={shot.cast || []}
              onChange={(value) => {
                setShot(index, {
                  cast: value,
                  dialogue: (shot.dialogue || []).filter((line) => value.includes(line.character)),
                });
              }} /></Field>
            <Field label={t('关键道具')}><ToggleChips options={propOptions} value={shot.props || []} onChange={(value) => setShot(index, {props: value})} /></Field>
            <div className="shot-derived">
              <span>{t('场景状态：')}{plot?.locationState || t('常态')}</span>
              {Object.entries(plot?.propStates || {}).map(([name, state]) => <span key={name}>{name}：{state}</span>)}
            </div>
            <h4>{t('台词')}</h4>
            {(shot.dialogue || []).length === 0 && <p className="muted">{t('（本镜无对白）')}</p>}
            {(shot.dialogue || []).map((line, lineIndex) => (
              <div className="dialogue-row" key={lineIndex}>
                <select aria-label={t('角色名')} value={line.character} onChange={(event) => setShot(index, {
                  dialogue: (shot.dialogue || []).map((item, j) => j === lineIndex ? {...item, character: event.target.value} : item),
                })}>
                  {(shot.cast || []).map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
                <TextInput value={line.line} onChange={(value) => setShot(index, {
                  dialogue: (shot.dialogue || []).map((item, j) => j === lineIndex ? {...item, line: value} : item),
                })} placeholder={t('台词')} />
                <button type="button" className="link-danger" aria-label={t('删除台词')} onClick={() => setShot(index, {dialogue: (shot.dialogue || []).filter((_, j) => j !== lineIndex)})}><Trash2 size={13} /></button>
              </div>
            ))}
            <button type="button" className="ghost-button" disabled={(shot.cast || []).length === 0}
              onClick={() => setShot(index, {dialogue: [...(shot.dialogue || []), {character: (shot.cast || [])[0], line: ''}]})}>
              <Plus size={13} /> {t('添加台词')}
            </button>
          </section>
        );
      })}
      <SaveBar busy={busy} error={error} onCancel={onCancel} onSave={() => void save()} />
    </div>
  );
}
