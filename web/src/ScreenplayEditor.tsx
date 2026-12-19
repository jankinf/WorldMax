import {useI18n, type MessageKey} from './i18n';
import {useState} from 'react';
import {Plus, Trash2} from 'lucide-react';
import {postJson} from './api';
import {Field, SaveBar, TextArea, TextInput} from './editing';
import type {EditResult, JobDetail, Screenplay} from './types';

type Props = {
  job: JobDetail;
  onSaved: (result: EditResult, message: MessageKey) => void;
  onCancel: () => void;
};

export function ScreenplayEditor({job, onSaved, onCancel}: Props) {
  const {t} = useI18n();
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
      onSaved(result, 'screenplay.screenplaySavedRebuildTheStoryboardBefore');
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
          <h2>{t('screenplay.editScreenplay')}</h2>
          <p>{draft.title} {t('screenplay.keepDialogueVerbatimAndCameraDirections')}</p>
        </div>
      </header>
      {draft.scenes.map((scene, index) => (
        <section className="edit-card" key={scene.plotId}>
          <h3><span className="tag">{t('artifact.plot')} {scene.plotId}</span> {t('workspace.scene', {index: index + 1})}</h3>
          <Field label={t('screenplay.sceneHeading')}><TextInput value={scene.sceneHeading} onChange={(value) => setScene(index, {sceneHeading: value})} /></Field>
          <Field label={t('screenplay.synopsis')}><TextArea value={scene.synopsis} rows={2} onChange={(value) => setScene(index, {synopsis: value})} /></Field>
          <Field label={t('screenplay.action')} hint={t('screenplay.describeVisibleMovementOrientationAndContact')}>
            <TextArea value={scene.actionBlock} rows={4} onChange={(value) => setScene(index, {actionBlock: value})} />
          </Field>
          <h4>{t('artifact.dialogue')}</h4>
          {scene.dialogues.length === 0 && <p className="muted">{t('artifact.noDialogueInThisScene')}</p>}
          {scene.dialogues.map((line, lineIndex) => (
            <div className="dialogue-row" key={lineIndex}>
              <select aria-label={t('workspace.speaker')} value={line.character} onChange={(event) => setLine(index, lineIndex, {character: event.target.value})}>
                {castFor(scene.plotId).map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              <TextInput value={line.line} onChange={(value) => setLine(index, lineIndex, {line: value})} placeholder={t('artifact.dialogue')} />
              <TextInput value={line.parenthetical || ''} onChange={(value) => setLine(index, lineIndex, {parenthetical: value})} placeholder={t('screenplay.deliveryOrAction')} />
              <button type="button" className="link-danger" aria-label={t('workspace.removeDialogue')} onClick={() => removeLine(index, lineIndex)}><Trash2 size={13} /></button>
            </div>
          ))}
          <button type="button" className="ghost-button" onClick={() => addLine(index)}><Plus size={13} /> {t('screenplay.addDialogue')}</button>
        </section>
      ))}
      <SaveBar busy={busy} error={error} onCancel={onCancel} onSave={() => void save()} />
    </div>
  );
}
