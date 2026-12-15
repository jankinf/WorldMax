import {LanguageSelect, useI18n, type MessageKey} from './i18n';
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
      setError('图片超过 20 MB');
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
            <p>{t(target.label)} · {target.slot === 'base' || target.slot === 'front' ? t('基础图') : target.slot}</p>
          </div>
          <LanguageSelect />
          <button type="button" className="icon-button" onClick={onClose} disabled={Boolean(busy)} aria-label={t('关闭')}><X size={16} /></button>
        </header>

        <div className="asset-dialog-body">
          <figure className="asset-preview">
            <img src={upload || artifactUrl(job.id, target.path)} alt={target.name} />
            <figcaption>{upload ? t('待替换的新图预览') : t('当前资产图')}</figcaption>
          </figure>
          <div className="asset-fields">
            <label className="field">
              <span>{target.isBase ? t('描述（会写进这张资产的提示词）') : t('附加方向（这只变体/状态的额外描述）')}</span>
              <textarea rows={4} value={description} onChange={(event) => setDescription(event.target.value)} />
            </label>
            <label className="field">
              <span>{t('额外提示词（可选）')}</span>
              <input value={promptExtra} onChange={(event) => setPromptExtra(event.target.value)}
                placeholder={t('例如：换红色外套；背景更暗；不要笑')} />
            </label>
            <label className="field">
              <span>{t('上传替换（会按原图尺寸裁切）')}</span>
              <input type="file" accept="image/png,image/jpeg,image/webp"
                onChange={(event) => void choose(event.target.files?.[0] || null)} />
            </label>
          </div>
        </div>

        {error && <p className="form-error" role="alert">{error === '图片超过 20 MB' ? t(error) : errorText(error)}</p>}
        <p className="hint">{t('替换或重画后，用到这张图的镜头会标记为待重建；不会自动花钱重跑。')}</p>
        <div className="dialog-actions asset-actions">
          <button type="button" onClick={() => void call('describe', {}, '资产描述已保存。')} disabled={Boolean(busy)}>
            {busy === 'describe' ? <Loader2 size={14} className="spin" /> : <Save size={14} />} {t('保存描述')}
          </button>
          <button type="button" onClick={() => upload && void call('replace', {data: upload}, '资产图已替换；请重建受影响镜头。')}
            disabled={Boolean(busy) || !upload}>
            {busy === 'replace' ? <Loader2 size={14} className="spin" /> : <ImageUp size={14} />} {t('替换这张图')}
          </button>
          <button type="button" className="primary" onClick={() => void call('regenerate_request', {}, '已开始重画这张资产图。')}
            disabled={Boolean(busy)}>
            {busy === 'regenerate_request' ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />} {t('按描述重画')}
          </button>
        </div>
      </section>
    </div>
  );
}
