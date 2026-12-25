import {useI18n} from './i18n';
import {useEffect, useMemo, useState} from 'react';
import {Boxes, Clapperboard, FileJson, FileText, Film, Info, Loader2, Sparkles, Wand2, X} from 'lucide-react';
import {readFileAsText} from './api';
import {formatDuration, loadDraft, saveDraft} from './params';
import type {Catalog, Params, Profiles} from './types';

const LABELS = {
  api: 'newProject.gatewayApiNoLocalGpuRequired',
  local: 'newProject.localMinimaxH3OptionalRequiresA',
  h3: 'newProject.h3Ref2vaServiceNoLocalGpu',
} as const;

type Mode = 'idea' | 'script' | 'json';
const MAX_SCRIPT = 60000;

export function NewProjectDialog({open, catalog, videoBackend, profiles, busy, error, onCreate, onClose}: {
  open: boolean;
  catalog: Catalog;
  videoBackend: Params['video_backend'];
  profiles?: Profiles;
  busy: boolean;
  error: string;
  onCreate: (body: Record<string, unknown>) => void;
  onClose: () => void;
}) {
  const {t, errorText} = useI18n();
  const [mode, setMode] = useState<Mode>('idea');
  const [idea, setIdea] = useState('');
  const [title, setTitle] = useState('');
  const [scriptText, setScriptText] = useState('');
  const [bundleText, setBundleText] = useState('');
  const [fileError, setFileError] = useState('');
  const [params, setParams] = useState<Params>(() => loadDraft(videoBackend, catalog));
  const [keywordText, setKeywordText] = useState(() => params.keywords.join(', '));
  const [advanced, setAdvanced] = useState(false);

  useEffect(() => {
    if (open) {
      setMode('idea');
      const draft = loadDraft(videoBackend, catalog);
      const videoId = draft.video_id && profiles?.videos.some((item) => item.id === draft.video_id)
        ? draft.video_id : (profiles?.defaults.video_id || null);
      const service = profiles?.videos.find((item) => item.id === videoId);
      const agentId = draft.agent_id && profiles?.agents.some((item) => item.id === draft.agent_id)
        ? draft.agent_id : (profiles?.defaults.agent_id || null);
      const next = {...draft, gateway_id: profiles?.defaults.gateway_id || null, video_id: videoId, agent_id: agentId,
        video_backend: (service?.backend as Params['video_backend'] | undefined) ?? draft.video_backend};
      setParams(next);
      setKeywordText(next.keywords.join(', '));
      setFileError('');
    }
  }, [open, videoBackend, catalog, profiles]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose, open]);

  const set = <K extends keyof Params>(key: K, value: Params[K]) => {
    const next = {...params, [key]: value};
    setParams(next);
    saveDraft(next);
  };

  const selectedStyle = catalog.styles.find((style) => style.key === params.style);
  const importedBeats = useMemo(() => {
    if (mode !== 'json') return 0;
    try {
      const plots = JSON.parse(bundleText).plotChain?.plots;
      return Array.isArray(plots) ? plots.length : 0;
    } catch { return 0; }
  }, [mode, bundleText]);
  const beats = mode === 'idea' ? params.plots : importedBeats;
  const minShots = Math.max(catalog.limits.shots[0], beats);
  const maxShots = beats ? Math.max(minShots, Math.min(catalog.limits.shots[1], beats * catalog.workflow.shotsPerPlot))
    : catalog.limits.shots[1];
  const shots = Math.max(minShots, Math.min(maxShots, params.shots));
  const trial = params.shots_limit === null ? null : Math.min(shots, params.shots_limit);
  const perShot = catalog.workflow.durations[params.shot_seconds];
  const seconds = shots * perShot;
  const tooLong = useMemo(() => seconds > 600, [seconds]);
  const jsonError = useMemo(() => {
    if (mode !== 'json' || !bundleText.trim()) return '';
    try {
      const parsed = JSON.parse(bundleText);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return t('newProject.enterAJsonObject');
      if (!parsed.plotChain || !parsed.screenplay) return t('newProject.bothPlotchainAndScreenplayAreRequired');
      return '';
    } catch (exc) {
      return t('workspace.invalidJson') + ' · ' + String(exc);
    }
  }, [bundleText, mode, t]);

  const ready = mode === 'idea'
    ? Boolean(idea.trim())
    : mode === 'script'
      ? Boolean(scriptText.trim()) && scriptText.length <= MAX_SCRIPT
      : Boolean(bundleText.trim()) && !jsonError;

  const submit = () => {
    if (!ready || busy) return;
    // In script modes the real beat count comes from the script, not the hidden
    // plots slider; keep the create-time parameters mutually legal.
    const effective = {...params, shots, shots_limit: trial,
      plots: mode === 'idea' ? params.plots : catalog.limits.plots[0]};
    if (mode === 'idea') {
      onCreate({mode, idea: idea.trim(), title: title.trim(), params: effective});
      return;
    }
    if (mode === 'script') {
      onCreate({mode, script: scriptText.trim(), title: title.trim(), params: effective});
      return;
    }
    onCreate({mode, bundle: JSON.parse(bundleText), title: title.trim(), params: effective});
  };

  const readFile = async (file: File | null, kind: 'script' | 'json') => {
    if (!file) return;
    try {
      const text = await readFileAsText(file);
      if (kind === 'script') setScriptText(text);
      else setBundleText(text);
      setFileError('');
    } catch (exc) {
      setFileError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  if (!open) return null;
  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}>
      <form className="project-dialog is-wide" role="dialog" aria-modal="true" aria-labelledby="new-project-title"
        onSubmit={(event) => { event.preventDefault(); submit(); }}>
        <header className="dialog-head">
          <span className="dialog-icon is-create"><Sparkles size={18} /></span>
          <div className="dialog-copy">
            <h2 id="new-project-title">{t('app.newVideo')}</h2>
            <p>{t('newProject.startWithAnIdeaOrUse')}</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} disabled={busy} aria-label={t('assets.close')}><X size={18} /></button>
        </header>

        <div className="mode-grid">
          <button type="button" className={`mode-card${mode === 'idea' ? ' is-selected' : ''}`}
            onClick={() => setMode('idea')} disabled={busy}>
            <Sparkles size={16} /><strong>{t('newProject.oneLineIdea')}</strong><small>{t('newProject.generateAPlotChainAndScreenplay')}</small>
          </button>
          <button type="button" className={`mode-card${mode === 'script' ? ' is-selected' : ''}`}
            onClick={() => setMode('script')} disabled={busy}>
            <FileText size={16} /><strong>{t('newProject.pasteScreenplay')}</strong><small>{t('newProject.extractStructureAndPreserveTheStory')}</small>
          </button>
          <button type="button" className={`mode-card${mode === 'json' ? ' is-selected' : ''}`}
            onClick={() => setMode('json')} disabled={busy}>
            <FileJson size={16} /><strong>{t('newProject.structuredJson')}</strong><small>{t('newProject.importYourOwnAssetLists')}</small>
          </button>
        </div>

        {mode === 'idea' && (
          <label className="field">
            <span>{t('newProject.idea')} <b>*</b></span>
            <textarea value={idea} onChange={(event) => setIdea(event.target.value)}
              placeholder={t('newProject.onARainyNightAWatchmaker')}
              maxLength={catalog.limits.idea} rows={3} autoFocus disabled={busy} />
            <small>{idea.length} / {catalog.limits.idea}</small>
          </label>
        )}

        {mode === 'script' && (
          <label className="field">
            <span>{t('newProject.screenplayText')} <b>*</b></span>
            <textarea value={scriptText} onChange={(event) => setScriptText(event.target.value)}
              placeholder={t('newProject.pasteYourScreenplayHereWorldmaxExtracts')}
              rows={12} disabled={busy} autoFocus />
            <small>{scriptText.length} / {MAX_SCRIPT} {t('newProject.theScreenplayDeterminesTheBeatCount')}</small>
            <input type="file" accept=".txt,.md,text/plain,text/markdown"
              onChange={(event) => void readFile(event.target.files?.[0] || null, 'script')} disabled={busy} />
            <small className="hint"><Info size={12} /> {t('newProject.worldMaxExtractsTheStructureCreatesA')}</small>
          </label>
        )}

        {mode === 'json' && (
          <div className="field">
            <span>{t('newProject.screenplayBundle')} <b>*</b></span>
            <textarea value={bundleText} onChange={(event) => setBundleText(event.target.value)}
              placeholder={'{"plotChain": {...}, "screenplay": {...}}'} rows={10} disabled={busy} autoFocus />
            <input type="file" accept=".json,application/json"
              onChange={(event) => void readFile(event.target.files?.[0] || null, 'json')} disabled={busy} />
            <small>
              {t('newProject.bothPlotchainAndScreenplayAreRequired2')}<a href="/api/script-template" download="worldmax-script-bundle.json">{t('newProject.downloadTemplate')}</a>
              {' '}{t('newProject.includeYourOwnCharactersLocationsAnd')}
            </small>
            {jsonError && <p className="form-error">{jsonError}</p>}
          </div>
        )}

        <div className="field-row">
          <label className="field">
            <span>{t('newProject.titleOptional')}</span>
            <input type="text" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={80}
              placeholder={mode === 'idea' ? t('newProject.leaveBlankToUseTheIdea') : t('newProject.leaveBlankToUseTheScreenplay')} disabled={busy} />
          </label>
          <label className="field">
            <span>{t('newProject.genre')}</span>
            <select value={params.genre} onChange={(event) => set('genre', event.target.value)} disabled={busy}>
              {catalog.genres.map((genre) => (
                <option key={genre.key} value={genre.key}>{genre.label}</option>
              ))}
            </select>
            <small>{catalog.genres.find((genre) => genre.key === params.genre)?.hint}</small>
          </label>
        </div>

        <fieldset className="field">
          <legend>{t('newProject.visualStyle')}</legend>
          <div className="style-grid">
            {catalog.styles.map((style) => (
              <button type="button" key={style.key}
                className={`style-card${params.style === style.key ? ' is-selected' : ''}`}
                onClick={() => set('style', style.key)} disabled={busy}>
                <span className="swatch">{style.swatch.map((color) => <i key={color} style={{background: color}} />)}</span>
                <strong>{style.label}</strong>
                <small>{style.hint}</small>
              </button>
            ))}
          </div>
          {selectedStyle && <p className="hint"><Info size={13} /> {t('newProject.theVisualStylePromptAppliesTo')}</p>}
        </fieldset>

        <div className={mode === 'idea' ? 'slider-grid' : ''}>
          {mode === 'idea' && (
            <Slider label={t('newProject.plotBeats')} value={params.plots} min={catalog.limits.plots[0]} max={catalog.limits.plots[1]}
              hint={t('newProject.try3BeatsForAPreview')}
              onChange={(value) => {
                const next = {...params, plots: value};
                if (next.shots < value) next.shots = value;
                setParams(next);
                saveDraft(next);
              }} disabled={busy} />
          )}
          <Slider label={t('newProject.shotCount')} value={shots} min={minShots} max={maxShots}
            hint={mode === 'idea'
              ? t('workspace.eachShotLastsSecondsSecondsRendered', {
                duration: params.shot_seconds,
                actual: perShot.toFixed(2),
              })
              : t('newProject.importIncreasesTheShotCountIf')}
            onChange={(value) => set('shots', value)} disabled={busy} />
          <label className="field">
            <span>{t('newProject.shotLength')}</span>
            <select value={params.shot_seconds} disabled={busy}
              onChange={(event) => set('shot_seconds', Number(event.target.value) as 5 | 10 | 15)}>
              {Object.keys(catalog.workflow.durations).map(Number).map(seconds => (
                <option key={seconds} value={seconds}>
                  {t(seconds === catalog.workflow.defaults.shot_seconds
                    ? 'newProject.defaultDuration' : 'newProject.duration', {seconds})}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="estimate">
          <Clapperboard size={16} />
          <span>{t('newProject.estimatedDuration')} <b>{formatDuration(seconds)}</b></span>
          {trial && <span>{t('app.trialDuration')} <b>{formatDuration(trial * perShot)}</b></span>}
          {tooLong && <em>{t('newProject.considerSplittingFilmsOver10Minutes')}</em>}
        </div>

        <details className="advanced" open={advanced} onToggle={(event) => setAdvanced((event.target as HTMLDetailsElement).open)}>
          <summary><Wand2 size={15} /> {t('newProject.moreOptions')}</summary>
          {mode === 'idea' && (
            <>
              <div className="field-row">
                <label className="field">
                  <span>{t('newProject.keywords')}</span>
                  <input value={keywordText} onChange={({target}) => {
                    setKeywordText(target.value);
                    set('keywords', target.value.split(/[，,、]/).map(k => k.trim()).filter(Boolean));
                  }} placeholder={t('newProject.separateWithCommasEGPocket')} disabled={busy} />
                </label>
                <label className="field">
                  <span>{t('newProject.protagonist')}</span>
                  <input value={params.protagonist} onChange={(event) => set('protagonist', event.target.value)} placeholder={t('newProject.aLeftHandedTwentyYearOld')} disabled={busy} />
                </label>
              </div>
              <label className="field">
                <span>{t('newProject.additionalRequirements')}</span>
                <textarea value={params.extra} onChange={(event) => set('extra', event.target.value)} rows={2} placeholder={t('newProject.noNarrationOpenEndingAvoidGore')} disabled={busy} />
              </label>
            </>
          )}
          <label className="field">
            <span>{t('newProject.videoBackend')}</span>
            <select value={params.video_backend} disabled={busy || Boolean(profiles?.videos.some((item) => item.id === params.video_id))}
              onChange={(event) => set('video_backend', event.target.value as Params['video_backend'])}>
              {(catalog.workflow.videoBackends ?? ['api', 'h3', 'local']).map(backend => (
                <option key={backend} value={backend}>{t(LABELS[backend])}</option>
              ))}
            </select>
          </label>
          {Boolean(profiles?.videos.length) && (
            <label className="field">
              <span>{t('newProject.videoService')}</span>
              <select value={params.video_id ?? ''} disabled={busy}
                onChange={(event) => {
                  const videoId = event.target.value;
                  const service = profiles?.videos.find((item) => item.id === videoId);
                  const backend = (service?.backend as Params['video_backend'] | undefined) ?? videoBackend;
                  const next = {...params, video_id: videoId || null, video_backend: backend};
                  setParams(next);
                  saveDraft(next);
                }}>
                <option value="">{t('newProject.followDefault')}</option>
                {profiles?.videos.map((item) => <option key={item.id} value={item.id}>{item.name || item.id}</option>)}
              </select>
            </label>
          )}
          {Boolean(profiles?.agents.length) && (
            <label className="field">
              <span>{t('newProject.codingAgent')}</span>
              <select value={params.agent_id ?? ''} disabled={busy}
                onChange={(event) => set('agent_id', event.target.value || null)}>
                <option value="">{t('newProject.followDefault')}</option>
                {profiles?.agents.map((item) => <option key={item.id} value={item.id}>{item.name || item.id}</option>)}
              </select>
            </label>
          )}
          <label className="field">
            <span>{t('newProject.previewOnlyTheFirstNShots')}</span>
            <input type="number" min={1} max={shots} placeholder={t('newProject.leaveBlankForAllShots')}
              value={trial ?? ''}
              onChange={(event) => set('shots_limit', event.target.value ? Math.max(1, Math.min(shots, Number(event.target.value))) : null)}
              disabled={busy} />
            <small>{t('newProject.checkTheWorldAndVisualStyle')}</small>
          </label>
        </details>

        {(error || fileError) && <p className="form-error" role="alert">{errorText(error || fileError)}</p>}

        <div className="dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>{t('app.cancel')}</button>
          <button type="submit" className="primary" disabled={busy || !ready}>
            {busy ? <><Loader2 size={15} className="spin" /> {t('newProject.creating')}</> : <><Film size={15} /> {t('newProject.createAndStart')}</>}
          </button>
        </div>
      </form>
    </div>
  );
}

function Slider({label, value, min, max, hint, onChange, disabled}: {
  label: string;
  value: number;
  min: number;
  max: number;
  hint: string;
  onChange: (value: number) => void;
  disabled: boolean;
}) {
  return (
    <label className="slider-field">
      <span><Boxes size={14} /> {label}<b>{value}</b></span>
      <input type="range" min={min} max={max} value={value} disabled={disabled}
        onChange={(event) => onChange(Number(event.target.value))} />
      <small>{min}–{max} · {hint}</small>
    </label>
  );
}
