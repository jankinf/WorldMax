import {LanguageSelect, useI18n} from './i18n';
import {useEffect, useMemo, useState} from 'react';
import {Boxes, Clapperboard, FileJson, FileText, Film, Info, Loader2, Sparkles, Wand2, X} from 'lucide-react';
import {readFileAsText} from './api';
import {formatDuration, loadDraft, saveDraft} from './params';
import type {Catalog, Params} from './types';

const LABELS = {
  h3: 'H3 ref2va 服务（无需本地 GPU）',
  api: '网关 API（无需本地 GPU）',
  local: '本地 MiniMax-H3（可选，需 GPU 和模型权重）',
} as const;

type Mode = 'idea' | 'script' | 'json';
const MAX_SCRIPT = 60000;

export function NewProjectDialog({open, catalog, videoBackend, busy, error, onCreate, onClose}: {
  open: boolean;
  catalog: Catalog;
  videoBackend: Params['video_backend'];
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
      setParams(draft);
      setKeywordText(draft.keywords.join(', '));
      setFileError('');
    }
  }, [open, videoBackend]);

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
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return t('需要一个 JSON 对象');
      if (!parsed.plotChain || !parsed.screenplay) return t('需要 plotChain 和 screenplay 两个键');
      return '';
    } catch (exc) {
      return t('JSON 格式无效') + ' · ' + String(exc);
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
            <h2 id="new-project-title">{t('新建长视频')}</h2>
            <p>{t('从一句话创意开始，或直接拿已经写好的剧本来出分镜、建世界。')}</p>
          </div>
          <LanguageSelect />
          <button type="button" className="icon-button" onClick={onClose} disabled={busy} aria-label={t('关闭')}><X size={18} /></button>
        </header>

        <div className="mode-grid">
          <button type="button" className={`mode-card${mode === 'idea' ? ' is-selected' : ''}`}
            onClick={() => setMode('idea')} disabled={busy}>
            <Sparkles size={16} /><strong>{t('一句话创意')}</strong><small>{t('让模型写情节链和剧本')}</small>
          </button>
          <button type="button" className={`mode-card${mode === 'script' ? ' is-selected' : ''}`}
            onClick={() => setMode('script')} disabled={busy}>
            <FileText size={16} /><strong>{t('粘贴剧本')}</strong><small>{t('只提取结构，不重新创作')}</small>
          </button>
          <button type="button" className={`mode-card${mode === 'json' ? ' is-selected' : ''}`}
            onClick={() => setMode('json')} disabled={busy}>
            <FileJson size={16} /><strong>{t('结构化 JSON')}</strong><small>{t('带着自己的对象表导入')}</small>
          </button>
        </div>

        {mode === 'idea' && (
          <label className="field">
            <span>{t('创意')} <b>*</b></span>
            <textarea value={idea} onChange={(event) => setIdea(event.target.value)}
              placeholder={t('雨夜，钟表匠的孙女在打烊的旧钟表店里修好了一只停摆二十年的怀表，店里所有的钟开始倒着走')}
              maxLength={catalog.limits.idea} rows={3} autoFocus disabled={busy} />
            <small>{idea.length} / {catalog.limits.idea}</small>
          </label>
        )}

        {mode === 'script' && (
          <label className="field">
            <span>{t('剧本原文')} <b>*</b></span>
            <textarea value={scriptText} onChange={(event) => setScriptText(event.target.value)}
              placeholder={t('把已经写好的剧本粘贴到这里。WorldMax 只从里面提取角色/场景/道具和节拍，不添加新剧情。')}
              rows={12} disabled={busy} autoFocus />
            <small>{scriptText.length} / {MAX_SCRIPT} {t('· 节拍数由剧本决定')}</small>
            <input type="file" accept=".txt,.md,text/plain,text/markdown"
              onChange={(event) => void readFile(event.target.files?.[0] || null, 'script')} disabled={busy} />
            <small className="hint"><Info size={12} /> {t('粘贴剧本后，WorldMax 提取结构、生成分镜，再按分镜建世界。')}</small>
          </label>
        )}

        {mode === 'json' && (
          <div className="field">
            <span>{t('结构化剧本包')} <b>*</b></span>
            <textarea value={bundleText} onChange={(event) => setBundleText(event.target.value)}
              placeholder={'{"plotChain": {...}, "screenplay": {...}}'} rows={10} disabled={busy} autoFocus />
            <input type="file" accept=".json,application/json"
              onChange={(event) => void readFile(event.target.files?.[0] || null, 'json')} disabled={busy} />
            <small>
              {t('需要 plotChain 和 screenplay 两个键。')}<a href="/api/script-template" download="worldmax-script-bundle.json">{t('下载模板')}</a>
              {' '}{t('· 可以带自己的角色/场景/道具表，导入时只做校验，不调用模型。')}
            </small>
            {jsonError && <p className="form-error">{jsonError}</p>}
          </div>
        )}

        <div className="field-row">
          <label className="field">
            <span>{t('片名（可选）')}</span>
            <input type="text" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={80}
              placeholder={mode === 'idea' ? t('留空则用创意自动命名') : t('留空则用剧本标题')} disabled={busy} />
          </label>
          <label className="field">
            <span>{t('题材')}</span>
            <select value={params.genre} onChange={(event) => set('genre', event.target.value)} disabled={busy}>
              {catalog.genres.map((genre) => (
                <option key={genre.key} value={genre.key}>{genre.label}</option>
              ))}
            </select>
            <small>{catalog.genres.find((genre) => genre.key === params.genre)?.hint}</small>
          </label>
        </div>

        <fieldset className="field">
          <legend>{t('视觉风格')}</legend>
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
          {selectedStyle && <p className="hint"><Info size={13} /> {t('画面风格提示词会写进每个镜头的渲染与视频提示。')}</p>}
        </fieldset>

        <div className={mode === 'idea' ? 'slider-grid' : ''}>
          {mode === 'idea' && (
            <Slider label={t('情节节点')} value={params.plots} min={catalog.limits.plots[0]} max={catalog.limits.plots[1]}
              hint={t('选 3 个节点即可试跑。5 个以上需覆盖起因、发展、中点、高潮和结局。')}
              onChange={(value) => {
                const next = {...params, plots: value};
                if (next.shots < value) next.shots = value;
                setParams(next);
                saveDraft(next);
              }} disabled={busy} />
          )}
          <Slider label={t('镜头数')} value={shots} min={minShots} max={maxShots}
            hint={mode === 'idea'
              ? t('每个镜头 {duration} 秒（实际 {actual} 秒），决定片长。', {
                duration: params.shot_seconds,
                actual: perShot.toFixed(2),
              })
              : t('导入后如果节拍数超过镜头数，会自动抬高到每个情节至少一镜。')}
            onChange={(value) => set('shots', value)} disabled={busy} />
          <label className="field">
            <span>{t('镜头时长')}</span>
            <select value={params.shot_seconds} disabled={busy}
              onChange={(event) => set('shot_seconds', Number(event.target.value) as 5 | 10 | 15)}>
              {Object.keys(catalog.workflow.durations).map(Number).map(seconds => (
                <option key={seconds} value={seconds}>
                  {t('{seconds} 秒', {seconds})}{seconds === catalog.workflow.defaults.shot_seconds ? t('（默认）') : ''}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="estimate">
          <Clapperboard size={16} />
          <span>{t('预计片长约')} <b>{formatDuration(seconds)}</b></span>
          {trial && <span>{t('本次试跑约')} <b>{formatDuration(trial * perShot)}</b></span>}
          {tooLong && <em>{t('超过 10 分钟的片子建议先切成几段分别生成')}</em>}
        </div>

        <details className="advanced" open={advanced} onToggle={(event) => setAdvanced((event.target as HTMLDetailsElement).open)}>
          <summary><Wand2 size={15} /> {t('更多选项')}</summary>
          {mode === 'idea' && (
            <>
              <div className="field-row">
                <label className="field">
                  <span>{t('关键词')}</span>
                  <input value={keywordText} onChange={({target}) => {
                    setKeywordText(target.value);
                    set('keywords', target.value.split(/[，,、]/).map(k => k.trim()).filter(Boolean));
                  }} placeholder={t('用逗号分隔，例如：怀表，雨夜，父女')} disabled={busy} />
                </label>
                <label className="field">
                  <span>{t('主角设定')}</span>
                  <input value={params.protagonist} onChange={(event) => set('protagonist', event.target.value)} placeholder={t('例如：二十岁的修表匠学徒，左撇子')} disabled={busy} />
                </label>
              </div>
              <label className="field">
                <span>{t('额外要求')}</span>
                <textarea value={params.extra} onChange={(event) => set('extra', event.target.value)} rows={2} placeholder={t('例如：不要旁白；结尾留白；避免血腥')} disabled={busy} />
              </label>
            </>
          )}
          <label className="field">
            <span>{t('视频后端')}</span>
            <select value={params.video_backend} onChange={(event) => set('video_backend', event.target.value as Params['video_backend'])} disabled={busy}>
              {catalog.workflow.videoBackends.map(key => <option key={key} value={key}>{t(LABELS[key])}</option>)}
            </select>
          </label>
          <label className="field">
            <span>{t('只做前 N 个镜头（试跑）')}</span>
            <input type="number" min={1} max={shots} placeholder={t('留空 = 全部')}
              value={trial ?? ''}
              onChange={(event) => set('shots_limit', event.target.value ? Math.max(1, Math.min(shots, Number(event.target.value))) : null)}
              disabled={busy} />
            <small>{t('先花很少的钱确认世界和画面方向对不对，之后再补全。')}</small>
          </label>
        </details>

        {(error || fileError) && <p className="form-error" role="alert">{errorText(error || fileError)}</p>}

        <div className="dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>{t('取消')}</button>
          <button type="submit" className="primary" disabled={busy || !ready}>
            {busy ? <><Loader2 size={15} className="spin" /> {t('创建中…')}</> : <><Film size={15} /> {t('创建并开始')}</>}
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
