import {LanguageSelect, useI18n, type MessageKey} from './i18n';
import {useState} from 'react';
import {Building2, Loader2, X} from 'lucide-react';
import {postJson} from './api';
import type {JobDetail} from './types';

export function WorldReviseDialog({job, onStarted, onClose}: {
  job: JobDetail;
  onStarted: (message: MessageKey) => void;
  onClose: () => void;
}) {
  const {t, errorText} = useI18n();
  const [instruction, setInstruction] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const blocked = Boolean(job.meta.stale?.world);

  const start = async () => {
    setBusy(true);
    setError('');
    try {
      await postJson('/api/world/revise', {job: job.id, instruction});
      onStarted('世界修改已开始；完成后资产和镜头会标记为待重建。');
      onClose();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setBusy(false);
    }
  };

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}>
      <section className="project-dialog" role="dialog" aria-modal="true" aria-labelledby="world-revise-title">
        <header className="dialog-head">
          <span className="dialog-icon"><Building2 size={18} /></span>
          <div className="dialog-copy">
            <h2 id="world-revise-title">{t('修改世界')}</h2>
            <p>{t('用一句话说明要改什么。coding agent 会在现有世界里修改，不会重建整部片。')}</p>
          </div>
          <LanguageSelect />
          <button type="button" className="icon-button" onClick={onClose} disabled={busy} aria-label={t('关闭')}><X size={16} /></button>
        </header>
        {blocked ? (
          <p className="form-error">{t('情节链改过世界输入但还没重建世界；请先「重建世界」，再修改。')}</p>
        ) : (
          <>
            <label className="field">
              <span>{t('修改说明')} <b>*</b></span>
              <textarea rows={6} value={instruction} maxLength={4000} disabled={busy}
                onChange={(event) => setInstruction(event.target.value)}
                placeholder={t('例如：钟表店的柜台再靠窗一些，门口增加一块地毯；保持所有角色、点位和机位 id 不变。')} />
              <small>{instruction.length} / 4000</small>
            </label>
            <p className="hint">{t('会运行 coding agent，可能耗时数分钟；完成后世界、资产与镜头需要重建，重建前不会自动花钱。')}</p>
          </>
        )}
        {error && <p className="form-error" role="alert">{errorText(error)}</p>}
        <div className="dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>{t('取消')}</button>
          <button type="button" className="primary" onClick={() => void start()}
            disabled={busy || blocked || !instruction.trim()}>
            {busy ? <><Loader2 size={14} className="spin" /> {t('启动中…')}</> : t('开始修改')}
          </button>
        </div>
      </section>
    </div>
  );
}
