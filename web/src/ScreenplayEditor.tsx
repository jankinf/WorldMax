import {useState} from 'react';
import {Plus, Trash2} from 'lucide-react';
import {postJson} from './api';
import {Field, SaveBar, TextArea, TextInput} from './editing';
import type {EditResult, JobDetail, Screenplay} from './types';

type Props = {
  job: JobDetail;
  onSaved: (result: EditResult, message: string) => void;
  onCancel: () => void;
};

export function ScreenplayEditor({job, onSaved, onCancel}: Props) {
  const [draft, setDraft] = useState<Screenplay>(() => structuredClone(job.screenplay!));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  if (!job.screenplay) return null;
  const castFor = (plotId: number) => {
    const plot = job.chain?.plots.find((item) => item.plotId === plotId);
    return plot?.involvedCharacters || [];
  };
  const setScene = (index: number, patch: object) =>
    setDraft((current) => ({...current, scenes: current.scenes.map((scene, i) => i === index ? {...scene, ...patch} : scene)}));
  const setLine = (sceneIndex: number, lineIndex: number, patch: object) =>
    setDraft((current) => ({
      ...current,
      scenes: current.scenes.map((scene, i) => i !== sceneIndex ? scene : {
        ...scene,
        dialogues: scene.dialogues.map((line, j) => j === lineIndex ? {...line, ...patch} : line),
      }),
    }));
  const addLine = (sceneIndex: number) =>
    setDraft((current) => ({
      ...current,
      scenes: current.scenes.map((scene, i) => i !== sceneIndex ? scene : {
        ...scene,
        dialogues: [...scene.dialogues, {character: castFor(scene.plotId)[0] || '', line: '', parenthetical: ''}],
      }),
    }));
  const removeLine = (sceneIndex: number, lineIndex: number) =>
    setDraft((current) => ({
      ...current,
      scenes: current.scenes.map((scene, i) => i !== sceneIndex ? scene : {
        ...scene, dialogues: scene.dialogues.filter((_, j) => j !== lineIndex),
      }),
    }));

  const save = async () => {
    setBusy(true);
    setError('');
    try {
      const result = await postJson<EditResult>('/api/edit', {job: job.id, kind: 'screenplay', payload: draft});
      onSaved(result, '剧本已保存；需要重新分镜后才能进入镜头。');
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
          <h2>编辑剧本</h2>
          <p>{draft.title} · 台词只保留原文，不要把镜头语言写进行动段落。</p>
        </div>
      </header>
      {draft.scenes.map((scene, index) => (
        <section className="edit-card" key={scene.plotId}>
          <h3><span className="tag">情节 {scene.plotId}</span> 第 {index + 1} 场</h3>
          <Field label="场景标题"><TextInput value={scene.sceneHeading} onChange={(value) => setScene(index, {sceneHeading: value})} /></Field>
          <Field label="梗概"><TextArea value={scene.synopsis} rows={2} onChange={(value) => setScene(index, {synopsis: value})} /></Field>
          <Field label="动作段落" hint="写看得见的走位、朝向和与道具的接触；不写景别和运镜">
            <TextArea value={scene.actionBlock} rows={4} onChange={(value) => setScene(index, {actionBlock: value})} />
          </Field>
          <h4>台词</h4>
          {scene.dialogues.length === 0 && <p className="muted">（本场无对白）</p>}
          {scene.dialogues.map((line, lineIndex) => (
            <div className="dialogue-row" key={lineIndex}>
              <select value={line.character} onChange={(event) => setLine(index, lineIndex, {character: event.target.value})}>
                {castFor(scene.plotId).map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              <TextInput value={line.line} onChange={(value) => setLine(index, lineIndex, {line: value})} placeholder="台词" />
              <TextInput value={line.parenthetical || ''} onChange={(value) => setLine(index, lineIndex, {parenthetical: value})} placeholder="情绪/动作括注" />
              <button type="button" className="link-danger" onClick={() => removeLine(index, lineIndex)}><Trash2 size={13} /></button>
            </div>
          ))}
          <button type="button" className="ghost-button" onClick={() => addLine(index)}><Plus size={13} /> 添加台词</button>
        </section>
      ))}
      <SaveBar busy={busy} error={error} onCancel={onCancel} onSave={() => void save()} />
    </div>
  );
}
