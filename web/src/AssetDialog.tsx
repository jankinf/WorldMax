import {useI18n, type MessageKey} from './i18n';
import {useState} from 'react';
import {ImageUp, Loader2, RefreshCw, Save, Wand2, X} from 'lucide-react';
import {artifactUrl, postJson, readFileAsDataUrl} from './api';
import type {EditResult, JobDetail} from './types';

export type AssetTarget = {
  kind: 'character' | 'location' | 'prop';
  name: string;
  slot: string;
  label: MessageKey;
  path: string;
  description: string;
  isBase: boolean;
};

export function AssetDialog({job, target, onSaved, onClose}: {
  job: JobDetail;
  target: AssetTarget;
  onSaved: (result: EditResult, message: MessageKey) => void;
  onClose: () => void;
}) {
  const {t, errorText} = useI18n();
  const key = `${target.kind}:${target.name}:${target.slot}`;
  const override = job.assetOverrides?.[key] || {};
  const [description, setDescription] = useState(override.description ?? target.description ?? '');
  const [promptExtra, setPromptExtra] = useState(override.promptExtra ?? '');
  const [upload, setUpload] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const call = async (action: string, body: object, message: MessageKey) => {
    setBusy(action);
    setError('');
    try {
      const result = await postJson<EditResult>('/api/asset', {
        job: job.id, action,
        selector: {kind: target.kind, name: target.name, slot: target.slot},
        description, promptExtra, ...body,
      });
      onSaved(result, message);
      onClose();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setBusy('');
    }
  };

  const choose = async (file: File | null) => {
    if (!file) return;
    if (file.size > 20 * 1024 * 1024) {
      setError('assets.imageExceeds20Mb');
      return;
    }
    try {
      setUpload(await readFileAsDataUrl(file));
      setError('');
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  };

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}>
      <section className="project-dialog is-wide" role="dialog" aria-modal="true" aria-labelledby="asset-title">
        <header className="dialog-head">
          <span className="dialog-icon"><Wand2 size={18} /></span>
          <div className="dialog-copy">
            <h2 id="asset-title">{target.name}</h2>
            <p>{t(target.label)} · {target.slot === 'base' || target.slot === 'front' ? t('assets.baseImage') : target.slot}</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} disabled={Boolean(busy)} aria-label={t('assets.close')}><X size={16} /></button>
        </header>

        <div className="asset-dialog-body">
          <figure className="asset-preview">
            <img src={upload || artifactUrl(job.id, target.path)} alt={target.name} />
            <figcaption>{upload ? t('assets.replacementPreview') : t('assets.currentImage')}</figcaption>
          </figure>
          <div className="asset-fields">
            <label className="field">
              <span>{target.isBase ? t('assets.descriptionUsedInTheImagePrompt') : t('assets.extraDirectionForThisVariantOr')}</span>
              <textarea rows={4} value={description} onChange={(event) => setDescription(event.target.value)} />
            </label>
            <label className="field">
              <span>{t('assets.additionalPromptOptional')}</span>
              <input value={promptExtra} onChange={(event) => setPromptExtra(event.target.value)}
                placeholder={t('assets.tryARedCoatADarker')} />
            </label>
            <label className="field">
              <span>{t('assets.uploadReplacementCroppedToTheOriginal')}</span>
              <input type="file" accept="image/png,image/jpeg,image/webp"
                onChange={(event) => void choose(event.target.files?.[0] || null)} />
            </label>
          </div>
        </div>

        {error && <p className="form-error" role="alert">{error === 'assets.imageExceeds20Mb' ? t(error) : errorText(error)}</p>}
        <p className="hint">{t('assets.replacingOrRedrawingAnImageMarks')}</p>
        <div className="dialog-actions asset-actions">
          <button type="button" onClick={() => void call('describe', {}, 'assets.assetDescriptionSaved')} disabled={Boolean(busy)}>
            {busy === 'describe' ? <Loader2 size={14} className="spin" /> : <Save size={14} />} {t('assets.saveDescription')}
          </button>
          <button type="button" onClick={() => upload && void call('replace', {data: upload}, 'assets.imageReplacedRebuildTheAffectedShots')}
            disabled={Boolean(busy) || !upload}>
            {busy === 'replace' ? <Loader2 size={14} className="spin" /> : <ImageUp size={14} />} {t('assets.replaceImage')}
          </button>
          <button type="button" className="primary" onClick={() => void call('regenerate_request', {}, 'assets.redrawingAsset')}
            disabled={Boolean(busy)}>
            {busy === 'regenerate_request' ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />} {t('assets.redrawFromDescription')}
          </button>
        </div>
      </section>
    </div>
  );
}
