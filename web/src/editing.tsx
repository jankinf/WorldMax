import {useI18n} from './i18n';
import type {ReactNode} from 'react';
import {Loader2, Pencil, Save, X} from 'lucide-react';

export function EditButton({onClick, disabled, label}: {
  onClick: () => void; disabled?: boolean; label?: string;
}) {
  const {t} = useI18n();
  return (
    <button type="button" className="ghost-button" onClick={onClick} disabled={disabled}>
      <Pencil size={13} /> {label ?? t('artifact.edit')}
    </button>
  );
}

export function SaveBar({busy, error, onCancel, onSave, saveLabel}: {
  busy: boolean; error: string; onCancel: () => void; onSave: () => void; saveLabel?: string;
}) {
  const {t, errorText} = useI18n();
  return (
    <div className="edit-actions">
      <span className="edit-error" role="alert">{errorText(error)}</span>
      <button type="button" className="ghost-button" onClick={onCancel} disabled={busy}>{t('app.cancel')}</button>
      <button type="button" className="primary-button" onClick={onSave} disabled={busy}>
        {busy ? <Loader2 size={14} className="spin" /> : <Save size={14} />} {saveLabel ?? t('settings.save')}
      </button>
    </div>
  );
}

export function Field({label, hint, children, wide}: {
  label: string; hint?: string; children: ReactNode; wide?: boolean;
}) {
  return (
    <label className={`field${wide ? ' is-wide' : ''}`}>
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function TextInput({value, onChange, placeholder, disabled, type = 'text'}: {
  value: string | number; onChange: (value: string) => void; placeholder?: string;
  disabled?: boolean; type?: 'text' | 'number';
}) {
  return (
    <input type={type} value={value} placeholder={placeholder} disabled={disabled}
      onChange={(event) => onChange(event.target.value)} />
  );
}

export function TextArea({value, onChange, rows = 3, placeholder, disabled}: {
  value: string; onChange: (value: string) => void; rows?: number; placeholder?: string; disabled?: boolean;
}) {
  return (
    <textarea rows={rows} value={value} placeholder={placeholder} disabled={disabled}
      onChange={(event) => onChange(event.target.value)} />
  );
}

export function Select({value, options, onChange, disabled}: {
  value: string; options: Record<string, string> | {value: string; label: string}[];
  onChange: (value: string) => void; disabled?: boolean;
}) {
  const rows = Array.isArray(options)
    ? options
    : Object.entries(options).map(([key, label]) => ({value: key, label}));
  return (
    <select value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
      {rows.map((row) => <option key={row.value} value={row.value}>{row.label}</option>)}
    </select>
  );
}

export function ToggleChips({options, value, onChange, empty}: {
  options: string[]; value: string[]; onChange: (next: string[]) => void; empty?: string;
}) {
  const {t} = useI18n();
  if (options.length === 0) return <span className="muted">{empty ?? t('editing.noOptionsAvailable')}</span>;
  const toggle = (name: string) => {
    onChange(value.includes(name) ? value.filter((item) => item !== name) : [...value, name]);
  };
  return (
    <div className="chip-picker">
      {options.map((name) => (
        <button type="button" key={name}
          className={`chip-toggle${value.includes(name) ? ' is-selected' : ''}`}
          onClick={() => toggle(name)}>{name}</button>
      ))}
    </div>
  );
}

export function CloseIcon({onClick, disabled}: {onClick: () => void; disabled?: boolean}) {
  const {t} = useI18n();
  return (
    <button type="button" className="icon-button" onClick={onClick} disabled={disabled} aria-label={t('assets.close')}>
      <X size={16} />
    </button>
  );
}
