import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {ChevronLeft, ChevronRight, Maximize, Minimize, X} from 'lucide-react';
import {useI18n} from './i18n';
import './viewer.css';

type Media = {id: string; stage: string; label: string; sub: string; media?: string; subtitles?: string};

export function MediaViewer({id, items, onChange, onClose}: {
  id: string; items: Media[]; onChange: (id: string) => void; onClose: () => void;
}) {
  const {t} = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const screen = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  const [supported, setSupported] = useState(Boolean(document.fullscreenEnabled));
  const index = items.findIndex(item => item.id === id);
  const item = items[index];
  function move(delta: number) {
    const next = items[index + delta];
    if (next) onChange(next.id);
  }
  useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    const sync = () => setFull(document.fullscreenElement === screen.current);
    document.addEventListener('fullscreenchange', sync);
    return () => {
      document.removeEventListener('fullscreenchange', sync);
      el.close();
    };
  }, []);
  const fullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
    else if (supported) void screen.current?.requestFullscreen().catch(() => setSupported(false));
  };
  return <dialog ref={dialog} role="dialog" className="media-viewer" aria-label={t('viewer.open')}
    onCancel={e => {e.preventDefault(); onClose();}}
    onKeyDown={e => {
      e.stopPropagation();
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        if (document.fullscreenElement) void document.exitFullscreen(); else onClose();
      } else if (e.target instanceof HTMLVideoElement) return;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault(); move(e.key === 'ArrowLeft' ? -1 : 1);
      } else if (e.key.toLowerCase() === 'f') fullscreen();
      else if (e.code === 'Space' && !(e.target instanceof HTMLButtonElement)) {
        const video = screen.current?.querySelector('video');
        if (video) {e.preventDefault(); if (video.paused) void video.play().catch(() => {}); else video.pause();}
      }
    }}>
    <div className="viewer-screen" ref={screen} tabIndex={-1} autoFocus>
      <header><strong aria-live="polite">{item?.label || t('viewer.open')}</strong><small>{item?.sub}</small>
        {items.length > 1 && <div className="viewer-nav">
          <button disabled={!index} aria-label={t('viewer.previous')} title={`${t('viewer.previous')} (←)`} onClick={() => move(-1)}><ChevronLeft size={19}/></button>
          <span>{index + 1} / {items.length}</span>
          <button disabled={index === items.length - 1} aria-label={t('viewer.next')} title={`${t('viewer.next')} (→)`} onClick={() => move(1)}><ChevronRight size={19}/></button>
        </div>}
        {supported && <button onClick={fullscreen} title={t(full ? 'viewer.shrink' : 'viewer.expand') + ' (F)'} aria-label={t(full ? 'viewer.shrink' : 'viewer.expand')}>{full ? <Minimize size={16}/> : <Maximize size={16}/>}</button>}
        <button aria-label={t('hub.close')} title={`${t('hub.close')} (Esc)`} onClick={onClose}><X size={20}/></button>
      </header>
      <ViewerContent key={id + item?.media} item={item}/>
    </div>
  </dialog>;
}

function ViewerContent({item}: {item?: Media}) {
  const {t} = useI18n();
  const [error, setError] = useState(false);
  const [size, setSize] = useState('');
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const player = video.current;
    return () => player?.pause();
  }, [error]);
  if (error || !item?.media) return <div className="viewer-error" role="alert">{t('viewer.error')}
    {item?.media && <button onClick={() => setError(false)}>{t('viewer.retry')}</button>}</div>;
  return <div className="viewer-content">
    {item.stage === 'references' ? <img src={item.media} alt={item.label} draggable={false}
      onLoad={e => setSize(`${e.currentTarget.naturalWidth} × ${e.currentTarget.naturalHeight}`)} onError={() => setError(true)}/> :
      <video ref={video} src={item.media} aria-label={item.label} controls playsInline autoPlay
        onLoadedMetadata={e => setSize(`${e.currentTarget.videoWidth} × ${e.currentTarget.videoHeight}`)} onError={() => setError(true)}>
        {item.subtitles && <track kind="subtitles" srcLang="und" label={t('artifact.subtitles')} src={item.subtitles} default />}
      </video>}
    {size && <small className="viewer-resolution">{size}</small>}
  </div>;
}
