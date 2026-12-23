import {useI18n, type MessageKey} from './i18n';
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
      onStarted('worldRevise.worldRevisionStartedAssetsAndShots');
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
            <h2 id="world-revise-title">{t('artifact.reviseWorld')}</h2>
            <p>{t('worldRevise.describeAChangeTheCodingAgent')}</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} disabled={busy} aria-label={t('assets.close')}><X size={16} /></button>
        </header>
        {blocked ? (
          <p className="form-error">{t('worldRevise.thePlotChainChangedTheWorld')}</p>
        ) : (
          <>
            <label className="field">
              <span>{t('worldRevise.instructions')} <b>*</b></span>
              <textarea rows={6} value={instruction} maxLength={4000} disabled={busy}
                onChange={(event) => setInstruction(event.target.value)}
                placeholder={t('worldRevise.moveTheWatchShopCounterCloser')} />
              <small>{instruction.length} / 4000</small>
            </label>
            <p className="hint">{t('worldRevise.theCodingAgentMayTakeSeveral')}</p>
          </>
        )}
        {error && <p className="form-error" role="alert">{errorText(error)}</p>}
        <div className="dialog-actions">
          <button type="button" onClick={onClose} disabled={busy}>{t('app.cancel')}</button>
          <button type="button" className="primary" onClick={() => void start()}
            disabled={busy || blocked || !instruction.trim()}>
            {busy ? <><Loader2 size={14} className="spin" /> {t('worldRevise.starting')}</> : t('worldRevise.startRevision')}
          </button>
        </div>
      </section>
    </div>
  );
}
