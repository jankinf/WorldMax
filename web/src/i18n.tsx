import i18next from 'i18next';
import {I18nextProvider, useTranslation} from 'react-i18next';
import {useEffect, useMemo, type ReactNode} from 'react';
import type {Catalog} from './types';
import {workspaceError} from './messages';
import zhCN from './locales/zh-CN.json';
import en from './locales/en.json';
import type {MessageKey} from './locales/keys';

export type {MessageKey};
export type Locale = 'zh-CN' | 'en';
export type Translate = (key: MessageKey, values?: Record<string, string | number>) => string;
const storageKey = 'worldmax-language';

function initialLocale(): Locale {
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved === 'en' || saved === 'zh-CN') return saved;
  } catch {
    // Storage may be blocked. The selector still works for this page.
  }
  return /^zh(-|$)/i.test(navigator.language) ? 'zh-CN' : 'en';
}

// Both locales ship with the app, so lookups stay synchronous and never suspend.
// `translation` holds UI copy; `catalog` holds backend source-text labels that
// label() resolves at runtime (genres, stages, rebuild plans, ...).
void i18next.init({
  resources: {'zh-CN': zhCN, en},
  lng: initialLocale(),
  fallbackLng: 'zh-CN',
  supportedLngs: ['zh-CN', 'en'],
  ns: ['translation', 'catalog'],
  defaultNS: 'translation',
  interpolation: {escapeValue: false},
  react: {useSuspense: false},
});

export function LanguageProvider({children}: {children: ReactNode}) {
  useEffect(() => {
    const apply = (language: string) => {
      document.documentElement.lang = language;
      document.title = i18next.t('workspace.worldMaxOneWorldOneFilm');
    };
    apply(i18next.language);
    i18next.on('languageChanged', apply);
    return () => {
      i18next.off('languageChanged', apply);
    };
  }, []);
  return <I18nextProvider i18n={i18next}>{children}</I18nextProvider>;
}

export function useI18n() {
  const {t: translate, i18n} = useTranslation();
  const locale: Locale = i18n.resolvedLanguage === 'en' ? 'en' : 'zh-CN';
  return useMemo(() => {
    const isEn = locale === 'en';
    const t: Translate = (key, values) => (values ? translate(key, {...values}) : translate(key)) as string;
    // Only for labels supplied by WorldMax. Never pass prompts, logs or project text.
    const label = (source: string) => (isEn && i18n.exists(source, {ns: 'catalog'})
      ? i18n.t(source, {ns: 'catalog'})
      : source);
    return {
      locale,
      t,
      label,
      errorText: (raw: string) => workspaceError(raw, isEn),
      separator: isEn ? ', ' : '、',
      select(next: Locale) {
        try {
          localStorage.setItem(storageKey, next);
        } catch {
          // Keep the in-memory choice.
        }
        void i18next.changeLanguage(next);
      },
    };
  }, [locale, translate, i18n]);
}

export function useCatalog(source?: Catalog): Catalog | undefined {
  const {locale, label} = useI18n();
  return useMemo(() => {
    if (!source || locale === 'zh-CN') return source;
    const choices = (options: Record<string, string>) =>
      Object.fromEntries(Object.entries(options).map(([key, text]) => [key, label(text)]));
    const option = <T extends {label: string; hint: string}>(item: T) =>
      ({...item, label: label(item.label), hint: label(item.hint)});
    return {
      ...source,
      genres: source.genres.map(option),
      styles: source.styles.map(option),
      stages: source.stages.map((step) => ({...step, label: label(step.label), desc: label(step.desc)})),
      plotStages: choices(source.plotStages),
      atmospheres: choices(source.atmospheres),
      shotSizes: choices(source.shotSizes),
      cameraMoves: choices(source.cameraMoves),
      relationshipTypes: choices(source.relationshipTypes),
    };
  }, [source, locale, label]);
}