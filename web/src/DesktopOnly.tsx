import {useEffect, useState, type ReactNode} from 'react';
import {useI18n} from './i18n';

const QUERY = '(max-width: 1023px)';

/** WorldMax is a desktop workbench. Narrow windows and phones get the gate, not a broken layout. */
export function DesktopOnly({children}: {children: ReactNode}) {
  const {t} = useI18n();
  const [blocked, setBlocked] = useState(() => window.matchMedia(QUERY).matches);
  const [width, setWidth] = useState(() => window.innerWidth);

  useEffect(() => {
    const query = window.matchMedia(QUERY);
    const onChange = () => {
      setBlocked(query.matches);
      setWidth(window.innerWidth);
    };
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  if (!blocked) return <>{children}</>;

  return (
    <div className="desktop-gate" role="alert">
      <section className="desktop-gate-card">
        <img src="/worldmax-mark.svg" alt="WorldMax" width={56} height={56} />
        <h1>{t('app.desktopOnlyTitle')}</h1>
        <p>{t('app.desktopOnlyHint')}</p>
        <small>{t('app.desktopOnlyWidth', {width})}</small>
      </section>
    </div>
  );
}
