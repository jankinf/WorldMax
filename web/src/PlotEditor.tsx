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
      onSaved(result, '情节链已保存；先重建，再继续生成。');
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
          <h2>{t('编辑情节链')}</h2>
          <p>{t('三张表是世界要建的对象；情节引用它们的名字。改完保存后，按提示重建世界或分镜。')}</p>
        </div>
      </header>

      <section className="edit-card">
        <h3>{t('基本信息')}</h3>
        <div className="edit-grid">
          <Field label={t('片名')}><TextInput value={script.title} onChange={(value) => setScript({title: value})} /></Field>
          <Field label={t('题材')}>
            <Select value={script.genre} options={Object.fromEntries(catalog.genres.map((genre) => [genre.key, genre.label]))}
              onChange={(value) => setScript({genre: value})} />
          </Field>
          <Field label={t('视觉风格')}>
            <Select value={script.visualStyle} options={Object.fromEntries(catalog.styles.map((style) => [style.key, style.label]))}
              onChange={(value) => setScript({visualStyle: value})} />
          </Field>
          <Field label={t('画幅')}><TextInput value={script.aspectRatio || '16:9'} onChange={() => {}} disabled /></Field>
        </div>
        <Field label={t('一句话梗概')}><TextArea value={script.logline} rows={2} onChange={(value) => setScript({logline: value})} /></Field>
        <Field label={t('基调与主题')}><TextArea value={script.toneAndTheme || ''} rows={2} onChange={(value) => setScript({toneAndTheme: value})} /></Field>
        <Field label={t('画面风格提示词（英文）')} hint={t('会拼进每个镜头的渲染与视频提示')}>
          <TextArea value={script.stylePrompt} rows={2} onChange={(value) => setScript({stylePrompt: value})} />
        </Field>
      </section>

      <section className="edit-card">
        <h3>{t('角色')} <small>{t('名字即身份；改名不会自动改情节里的引用')}</small></h3>
        {characters.map((character, index) => (
          <div className="edit-row" key={`character-${index}`}>
            <div className="edit-grid">
              <Field label={t('名字')}><TextInput value={character.name} onChange={(value) => setTable('globalCharacters', index, {name: value})} /></Field>
              <Field label={t('定位')}><TextInput value={character.role || ''} onChange={(value) => setTable('globalCharacters', index, {role: value})} /></Field>
              <Field label={t('性格关键词')}><TextInput value={character.personality || ''} onChange={(value) => setTable('globalCharacters', index, {personality: value})} /></Field>
            </div>
            <Field label={t('外貌与穿搭')} hint={t('会作为全片定妆照的唯一依据')}>
              <TextArea value={character.appearance} rows={3} onChange={(value) => setTable('globalCharacters', index, {appearance: value})} />
            </Field>
            <button type="button" className="link-danger" onClick={() => removeRow('globalCharacters', index)}><Trash2 size={13} /> {t('删除角色')}</button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => addRow('globalCharacters', {name: t('新角色'), role: '', appearance: '', personality: ''})}><Plus size={13} /> {t('添加角色')}</button>
      </section>

      <section className="edit-card">
        <h3>{t('场景')}</h3>
        {locations.map((location, index) => (
          <div className="edit-row" key={`location-${index}`}>
            <Field label={t('名字')}><TextInput value={location.name} onChange={(value) => setTable('globalLocations', index, {name: value})} /></Field>
            <Field label={t('常态外观')}><TextArea value={location.description} rows={2} onChange={(value) => setTable('globalLocations', index, {description: value})} /></Field>
            <button type="button" className="link-danger" onClick={() => removeRow('globalLocations', index)}><Trash2 size={13} /> {t('删除场景')}</button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => addRow('globalLocations', {name: t('新场景'), description: ''})}><Plus size={13} /> {t('添加场景')}</button>
      </section>

      <section className="edit-card">
        <h3>{t('道具')}</h3>
        {props.map((prop, index) => (
          <div className="edit-row" key={`prop-${index}`}>
            <Field label={t('名字')}><TextInput value={prop.name} onChange={(value) => setTable('globalProps', index, {name: value})} /></Field>
            <Field label={t('常态外观')}><TextArea value={prop.description} rows={2} onChange={(value) => setTable('globalProps', index, {description: value})} /></Field>
            <button type="button" className="link-danger" onClick={() => removeRow('globalProps', index)}><Trash2 size={13} /> {t('删除道具')}</button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => addRow('globalProps', {name: t('新道具'), description: ''})}><Plus size={13} /> {t('添加道具')}</button>
      </section>

      <section className="edit-card">
        <h3>{t('情节节点')} <small>{t('增删节拍请用底部「高级：JSON」或重新导入剧本')}</small></h3>
        {draft.plots.map((plot, index) => (
          <div className="beat-edit" key={plot.plotId}>
            <div className="beat-edit-head"><b>{t('情节')} {plot.plotId}</b><span className="tag">{catalog.plotStages[plot.plotStage] || plot.plotStage}</span></div>
            <div className="edit-grid">
              <Field label={t('小标题')}><TextInput value={plot.title} onChange={(value) => setPlot(index, {title: value})} /></Field>
              <Field label={t('场景')}>
                <Select value={plot.location} options={locationOptions} onChange={(value) => setPlot(index, {location: value})} />
              </Field>
              <Field label={t('时间')}><TextInput value={plot.timeOfDay || ''} onChange={(value) => setPlot(index, {timeOfDay: value})} /></Field>
              <Field label={t('叙事阶段')}>
                <Select value={plot.plotStage} options={catalog.plotStages} onChange={(value) => setPlot(index, {plotStage: value})} />
              </Field>
              <Field label={t('氛围')}>
                <Select value={plot.atmosphere} options={catalog.atmospheres} onChange={(value) => setPlot(index, {atmosphere: value})} />
              </Field>
              <Field label={t('情绪强度 1–10')}>
                <TextInput type="number" value={plot.emotionalIntensity} onChange={(value) => setPlot(index, {emotionalIntensity: Number(value) || 5})} />
              </Field>
            </div>
            <Field label={t('核心事件')}><TextArea value={plot.actionPrompt} rows={2} onChange={(value) => setPlot(index, {actionPrompt: value})} /></Field>
            <Field label={t('出场角色')}><ToggleChips options={characterNames} value={plot.involvedCharacters || []} onChange={(value) => setPlot(index, {involvedCharacters: value})} /></Field>
            <Field label={t('关键道具')}><ToggleChips options={propNames} value={plot.keyProps || []} onChange={(value) => setPlot(index, {keyProps: value, propStates: Object.fromEntries(Object.entries(plot.propStates || {}).filter(([name]) => value.includes(name)))})} /></Field>
            <Field label={t('场景变化')}><TextInput value={plot.locationState || ''} onChange={(value) => setPlot(index, {locationState: value})} /></Field>
            {(plot.keyProps || []).length > 0 && (
              <div className="prop-state-grid">
                {(plot.keyProps || []).map((name) => (
                  <Field key={name} label={t('{name} 的状态', {name})}>
                    <TextInput value={(plot.propStates || {})[name] || ''}
                      onChange={(value) => setPlot(index, {propStates: {...(plot.propStates || {}), [name]: value}})} />
                  </Field>
                ))}
              </div>
            )}
            <div className="edit-grid">
              <Field label={t('目标')}><TextArea value={plot.goal || ''} rows={2} onChange={(value) => setPlot(index, {goal: value})} /></Field>
              <Field label={t('阻力')}><TextArea value={plot.obstacle || ''} rows={2} onChange={(value) => setPlot(index, {obstacle: value})} /></Field>
              <Field label={t('选择')}><TextArea value={plot.choice || ''} rows={2} onChange={(value) => setPlot(index, {choice: value})} /></Field>
              <Field label={t('后果')}><TextArea value={plot.consequence || ''} rows={2} onChange={(value) => setPlot(index, {consequence: value})} /></Field>
            </div>
            <div className="edit-grid">
              <Field label={t('视觉高点')}><TextArea value={plot.visualBeat || ''} rows={2} onChange={(value) => setPlot(index, {visualBeat: value})} /></Field>
              <Field label={t('台词提示')}><TextArea value={plot.dialogueHint || ''} rows={2} onChange={(value) => setPlot(index, {dialogueHint: value})} /></Field>
            </div>
          </div>
        ))}
      </section>

      <section className="edit-card">
        <h3><GitBranch size={14} /> {t('关系边')} <small>{t('因果/反转要覆盖每对相邻情节；伏笔至少 2 组')}</small></h3>
        {draft.relationships.map((edge, index) => (
          <div className="relationship-row" key={`relationship-${index}`}>
            <Select value={String(edge.fromPlotId)} options={draft.plots.map((plot) => ({value: String(plot.plotId), label: `${t('情节')} ${plot.plotId}`}))}
              onChange={(value) => setRel(index, {fromPlotId: Number(value)})} />
            <span>→</span>
            <Select value={String(edge.toPlotId)} options={draft.plots.map((plot) => ({value: String(plot.plotId), label: `${t('情节')} ${plot.plotId}`}))}
              onChange={(value) => setRel(index, {toPlotId: Number(value)})} />
            <Select value={edge.type} options={catalog.relationshipTypes} onChange={(value) => setRel(index, {type: value})} />
            <TextInput value={edge.note || ''} onChange={(value) => setRel(index, {note: value})} placeholder={t('说明')} />
            <button type="button" className="link-danger" aria-label={t('删除关系')} onClick={() => setDraft((current) => ({...current, relationships: current.relationships.filter((_, i) => i !== index)}))}><Trash2 size={13} /></button>
          </div>
        ))}
        <button type="button" className="ghost-button" onClick={() => setDraft((current) => ({
          ...current,
          relationships: [...current.relationships, {
            fromPlotId: current.plots[0]?.plotId || 1,
            toPlotId: current.plots[1]?.plotId || current.plots[0]?.plotId || 1,
            type: 'causes', note: '',
          }],
        }))}><Plus size={13} /> {t('添加关系')}</button>
      </section>

      <details className="edit-card" onToggle={(event) => {
        if ((event.target as HTMLDetailsElement).open) openRaw();
        else setRawOpen(false);
      }}>
        <summary>{t('高级：直接编辑 JSON（含 storyArc）')}</summary>
        {rawOpen && (
          <>
            <TextArea value={raw} rows={18} onChange={setRaw} />
            {rawError && <p className="form-error">{t('无效的情节链 JSON')} · {rawError}</p>}
            <button type="button" className="ghost-button" onClick={applyRaw}>{t('应用 JSON 到表单')}</button>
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
