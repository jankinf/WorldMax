import {useI18n, type MessageKey} from './i18n';
import {useState} from 'react';
import {GitBranch, Plus, Trash2} from 'lucide-react';
import {postJson} from './api';
import {Field, SaveBar, Select, TextArea, TextInput, ToggleChips} from './editing';
import type {Catalog, Chain, EditResult, JobDetail} from './types';

type Props = {
  job: JobDetail;
  catalog: Catalog;
  onSaved: (result: EditResult, message: MessageKey) => void;
  onCancel: () => void;
};

export function PlotEditor({job, catalog, onSaved, onCancel}: Props) {
  const {t} = useI18n();
  const [draft, setDraft] = useState<Chain>(() => normalize(job.chain!));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [raw, setRaw] = useState('');
  const [rawOpen, setRawOpen] = useState(false);
  const [rawError, setRawError] = useState('');

  if (!job.chain) return null;
  const script = draft.script;
  const characters = script.globalCharacters || [];
  const locations = script.globalLocations || [];
  const props = script.globalProps || [];
  const characterNames = characters.map((character) => character.name).filter(Boolean);
  const locationNames = locations.map((location) => location.name).filter(Boolean);
  const propNames = props.map((prop) => prop.name).filter(Boolean);
  const locationOptions = Object.fromEntries(locationNames.map((name) => [name, name]));

  const setScript = (patch: Partial<Chain['script']>) =>
    setDraft((current) => ({...current, script: {...current.script, ...patch}}));
  const setTable = (key: 'globalCharacters' | 'globalLocations' | 'globalProps', index: number, patch: object) =>
    setDraft((current) => ({
      ...current,
      script: {...current.script, [key]: (current.script[key] as object[]).map((row, i) => i === index ? {...row, ...patch} : row)},
    }));
  const addRow = (key: 'globalCharacters' | 'globalLocations' | 'globalProps', row: object) =>
    setDraft((current) => ({...current, script: {...current.script, [key]: [...(current.script[key] as object[]), row]}}));
  const removeRow = (key: 'globalCharacters' | 'globalLocations' | 'globalProps', index: number) =>
    setDraft((current) => ({...current, script: {...current.script, [key]: (current.script[key] as object[]).filter((_, i) => i !== index)}}));
  const setPlot = (index: number, patch: object) =>
    setDraft((current) => ({...current, plots: current.plots.map((plot, i) => i === index ? {...plot, ...patch} : plot)}));
  const setRel = (index: number, patch: object) =>
    setDraft((current) => ({...current, relationships: current.relationships.map((edge, i) => i === index ? {...edge, ...patch} : edge)}));

  const save = async () => {
    setBusy(true);
    setError('');
    try {
      const result = await postJson<EditResult>('/api/edit', {job: job.id, kind: 'chain', payload: draft});
      onSaved(result, 'plot.plotChainSavedRebuildBeforeResuming');
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  const openRaw = () => {
    setRaw(JSON.stringify(draft, null, 2));
    setRawError('');
    setRawOpen(true);
  };
  const applyRaw = () => {
    try {
      const parsed = JSON.parse(raw);
      setDraft(normalize(parsed));
      setRawError('');
      setRawOpen(false);
    } catch (exc) {
      setRawError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  return (
    <div className="artifact-stack edit-form">
      <header className="artifact-head">
        <div>
          <h2>{t('plot.editPlotChain')}</h2>
          <p>{t('plot.plotsReferenceCharactersLocationsAndProps')}</p>
        </div>
      </header>

      <section className="edit-card">
        <h3>{t('plot.basics')}</h3>
        <div className="edit-grid">
          <Field label={t('plot.title')}><TextInput value={script.title} onChange={(value) => setScript({title: value})} /></Field>
          <Field label={t('newProject.genre')}>
            <Select value={script.genre} options={Object.fromEntries(catalog.genres.map((genre) => [genre.key, genre.label]))}
              onChange={(value) => setScript({genre: value})} />
          </Field>
          <Field label={t('newProject.visualStyle')}>
            <Select value={script.visualStyle} options={Object.fromEntries(catalog.styles.map((style) => [style.key, style.label]))}
              onChange={(value) => setScript({visualStyle: value})} />
          </Field>
          <Field label={t('plot.aspectRatio')}><TextInput value={script.aspectRatio || '16:9'} onChange={() => {}} disabled /></Field>
        </div>
        <Field label={t('plot.logline')}><TextArea value={script.logline} rows={2} onChange={(value) => setScript({logline: value})} /></Field>
        <Field label={t('plot.toneAndTheme')}><TextArea value={script.toneAndTheme || ''} rows={2} onChange={(value) => setScript({toneAndTheme: value})} /></Field>
        <Field label={t('plot.visualStylePromptEnglish')} hint={t('plot.includedInEveryShotSRender')}>
          <TextArea value={script.stylePrompt} rows={2} onChange={(value) => setScript({stylePrompt: value})} />
        </Field>
      </section>

      <section className="edit-card">
        <h3>{t('artifact.characters')} <small>{t('plot.updatePlotReferencesManuallyAfterRenaming')}</small></h3>
        {characters.map((character, index) => (
          <div className="edit-row" key={`character-${index}`}>
            <div className="edit-grid">
              <Field label={t('plot.name')}><TextInput value={character.name} onChange={(value) => setTable('globalCharacters', index, {name: value})} /></Field>
              <Field label={t('plot.role')}><TextInput value={character.role || ''} onChange={(value) => setTable('globalCharacters', index, {role: value})} /></Field>
              <Field label={t('plot.personalityTraits')}><TextInput value={character.personality || ''} onChange={(value) => setTable('globalCharacters', index, {personality: value})} /></Field>
            </div>
            <Field label={t('plot.appearanceAndClothing')} hint={t('plot.theSoleSourceForTheCharacter')}>
              <TextArea value={character.appearance} rows={3} onChange={(value) => setTable('globalCharacters', index, {appearance: value})} />
            </Field>
            <button type="button" className="link-danger" onClick={() => removeRow('globalCharacters', index)}><Trash2 size={13} /> {t('plot.removeCharacter')}</button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => addRow('globalCharacters', {name: t('plot.newCharacter'), role: '', appearance: '', personality: ''})}><Plus size={13} /> {t('plot.addCharacter')}</button>
      </section>

      <section className="edit-card">
        <h3>{t('artifact.locations')}</h3>
        {locations.map((location, index) => (
          <div className="edit-row" key={`location-${index}`}>
            <Field label={t('plot.name')}><TextInput value={location.name} onChange={(value) => setTable('globalLocations', index, {name: value})} /></Field>
            <Field label={t('plot.defaultAppearance')}><TextArea value={location.description} rows={2} onChange={(value) => setTable('globalLocations', index, {description: value})} /></Field>
            <button type="button" className="link-danger" onClick={() => removeRow('globalLocations', index)}><Trash2 size={13} /> {t('plot.removeLocation')}</button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => addRow('globalLocations', {name: t('plot.newLocation'), description: ''})}><Plus size={13} /> {t('plot.addLocation')}</button>
      </section>

      <section className="edit-card">
        <h3>{t('artifact.props2')}</h3>
        {props.map((prop, index) => (
          <div className="edit-row" key={`prop-${index}`}>
            <Field label={t('plot.name')}><TextInput value={prop.name} onChange={(value) => setTable('globalProps', index, {name: value})} /></Field>
            <Field label={t('plot.defaultAppearance')}><TextArea value={prop.description} rows={2} onChange={(value) => setTable('globalProps', index, {description: value})} /></Field>
            <button type="button" className="link-danger" onClick={() => removeRow('globalProps', index)}><Trash2 size={13} /> {t('plot.removeProp')}</button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => addRow('globalProps', {name: t('plot.newProp'), description: ''})}><Plus size={13} /> {t('plot.addProp')}</button>
      </section>

      <section className="edit-card">
        <h3>{t('newProject.plotBeats')} <small>{t('plot.toAddOrRemoveBeatsEdit')}</small></h3>
        {draft.plots.map((plot, index) => (
          <div className="beat-edit" key={plot.plotId}>
            <div className="beat-edit-head"><b>{t('artifact.plot')} {plot.plotId}</b><span className="tag">{catalog.plotStages[plot.plotStage] || plot.plotStage}</span></div>
            <div className="edit-grid">
              <Field label={t('plot.beatTitle')}><TextInput value={plot.title} onChange={(value) => setPlot(index, {title: value})} /></Field>
              <Field label={t('artifact.locations')}>
                <Select value={plot.location} options={locationOptions} onChange={(value) => setPlot(index, {location: value})} />
              </Field>
              <Field label={t('plot.timeOfDay')}><TextInput value={plot.timeOfDay || ''} onChange={(value) => setPlot(index, {timeOfDay: value})} /></Field>
              <Field label={t('plot.storyStage')}>
                <Select value={plot.plotStage} options={catalog.plotStages} onChange={(value) => setPlot(index, {plotStage: value})} />
              </Field>
              <Field label={t('plot.mood')}>
                <Select value={plot.atmosphere} options={catalog.atmospheres} onChange={(value) => setPlot(index, {atmosphere: value})} />
              </Field>
              <Field label={t('plot.emotionalIntensity110')}>
                <TextInput type="number" value={plot.emotionalIntensity} onChange={(value) => setPlot(index, {emotionalIntensity: Number(value) || 5})} />
              </Field>
            </div>
            <Field label={t('plot.mainAction')}><TextArea value={plot.actionPrompt} rows={2} onChange={(value) => setPlot(index, {actionPrompt: value})} /></Field>
            <Field label={t('plot.cast')}><ToggleChips options={characterNames} value={plot.involvedCharacters || []} onChange={(value) => setPlot(index, {involvedCharacters: value})} /></Field>
            <Field label={t('plot.keyProps')}><ToggleChips options={propNames} value={plot.keyProps || []} onChange={(value) => setPlot(index, {keyProps: value, propStates: Object.fromEntries(Object.entries(plot.propStates || {}).filter(([name]) => value.includes(name)))})} /></Field>
            <Field label={t('plot.locationChanges')}><TextInput value={plot.locationState || ''} onChange={(value) => setPlot(index, {locationState: value})} /></Field>
            {(plot.keyProps || []).length > 0 && (
              <div className="prop-state-grid">
                {(plot.keyProps || []).map((name) => (
                  <Field key={name} label={t('workspace.stateOf', {name})}>
                    <TextInput value={(plot.propStates || {})[name] || ''}
                      onChange={(value) => setPlot(index, {propStates: {...(plot.propStates || {}), [name]: value}})} />
                  </Field>
                ))}
              </div>
            )}
            <div className="edit-grid">
              <Field label={t('artifact.goal')}><TextArea value={plot.goal || ''} rows={2} onChange={(value) => setPlot(index, {goal: value})} /></Field>
              <Field label={t('artifact.obstacle')}><TextArea value={plot.obstacle || ''} rows={2} onChange={(value) => setPlot(index, {obstacle: value})} /></Field>
              <Field label={t('artifact.choice')}><TextArea value={plot.choice || ''} rows={2} onChange={(value) => setPlot(index, {choice: value})} /></Field>
              <Field label={t('artifact.consequence')}><TextArea value={plot.consequence || ''} rows={2} onChange={(value) => setPlot(index, {consequence: value})} /></Field>
            </div>
            <div className="edit-grid">
              <Field label={t('plot.visualHighlight')}><TextArea value={plot.visualBeat || ''} rows={2} onChange={(value) => setPlot(index, {visualBeat: value})} /></Field>
              <Field label={t('plot.dialogueCue')}><TextArea value={plot.dialogueHint || ''} rows={2} onChange={(value) => setPlot(index, {dialogueHint: value})} /></Field>
            </div>
          </div>
        ))}
      </section>

      <section className="edit-card">
        <h3><GitBranch size={14} /> {t('plot.relationships')} <small>{t('plot.linkEachAdjacentPairWithCause')}</small></h3>
        {draft.relationships.map((edge, index) => (
          <div className="relationship-row" key={`relationship-${index}`}>
            <Select value={String(edge.fromPlotId)} options={draft.plots.map((plot) => ({value: String(plot.plotId), label: `${t('artifact.plot')} ${plot.plotId}`}))}
              onChange={(value) => setRel(index, {fromPlotId: Number(value)})} />
            <span>→</span>
            <Select value={String(edge.toPlotId)} options={draft.plots.map((plot) => ({value: String(plot.plotId), label: `${t('artifact.plot')} ${plot.plotId}`}))}
              onChange={(value) => setRel(index, {toPlotId: Number(value)})} />
            <Select value={edge.type} options={catalog.relationshipTypes} onChange={(value) => setRel(index, {type: value})} />
            <TextInput value={edge.note || ''} onChange={(value) => setRel(index, {note: value})} placeholder={t('plot.note')} />
            <button type="button" className="link-danger" aria-label={t('workspace.removeRelationship')} onClick={() => setDraft((current) => ({...current, relationships: current.relationships.filter((_, i) => i !== index)}))}><Trash2 size={13} /></button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => setDraft((current) => ({
          ...current,
          relationships: [...current.relationships, {
            fromPlotId: current.plots[0]?.plotId || 1,
            toPlotId: current.plots[1]?.plotId || current.plots[0]?.plotId || 1,
            type: 'causes', note: '',
          }],
        }))}><Plus size={13} /> {t('plot.addRelationship')}</button>
      </section>

      <details className="edit-card" onToggle={(event) => {
        if ((event.target as HTMLDetailsElement).open) openRaw();
        else setRawOpen(false);
      }}>
        <summary>{t('plot.advancedJsonEditorIncludesStoryarc')}</summary>
        {rawOpen && (
          <>
            <TextArea value={raw} rows={18} onChange={setRaw} />
            {rawError && <p className="form-error">{t('workspace.invalidPlotChainJson')} · {rawError}</p>}
            <button type="button" className="ghost-button" onClick={applyRaw}>{t('plot.applyJsonToForm')}</button>
          </>
        )}
      </details>

      <SaveBar busy={busy} error={error} onCancel={onCancel} onSave={() => void save()} />
    </div>
  );
}

function normalize(chain: Chain): Chain {
  return {
    ...chain,
    script: {
      ...chain.script,
      toneAndTheme: chain.script.toneAndTheme || '',
      globalCharacters: chain.script.globalCharacters || [],
      globalLocations: chain.script.globalLocations || [],
      globalProps: chain.script.globalProps || [],
    },
    plots: (chain.plots || []).map((plot) => ({
      ...plot,
      involvedCharacters: plot.involvedCharacters || [],
      keyProps: plot.keyProps || [],
      propStates: plot.propStates || {},
      timeOfDay: plot.timeOfDay || '',
      locationState: plot.locationState || '',
      visualBeat: plot.visualBeat || '',
      dialogueHint: plot.dialogueHint || '',
    })),
    relationships: chain.relationships || [],
  };
}
