import {createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode} from 'react';
import {Languages} from 'lucide-react';
import {workspaceError} from './messages';
import {english} from './english';
import type {Catalog} from './types';

type Locale = 'zh-CN' | 'en';
export type MessageKey = keyof typeof english;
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

const singular: Partial<Record<MessageKey, string>> = {
  '个镜头': 'shot', '个情节': 'plot beat', '个角色': 'character', '个场景': 'location',
  '个道具': 'prop', '个点位': 'mark', '个机位': 'camera', '个模块': 'module',
  '轮': 'session', '个 proxy': 'proxy', '个片段': 'clip', '张参考帧': 'reference frame',
  '个镜头重排': 'shot to restage', '段视频': 'clip',
  '先试跑前 {count} 个镜头': 'Preview the first shot',
  '{count} 拍/镜': '1 beat per shot',
  '最后 {count} 行 · 完整日志见 outputs/{job}': 'Last line · Full log in outputs/{job}',
};

function translations(locale: Locale) {
  const en = locale === 'en';
  const t: Translate = (key, values) => {
    const one = values?.count === 1 ? singular[key] : undefined;
    const text = en ? one ?? english[key] : key;
    return values ? text.replace(/\{(\w+)\}/g, (_, name) => String(values[name])) : text;
  };
  // Only for labels supplied by WorldMax. Never pass prompts, logs or project text.
  const label = (source: string) => Object.hasOwn(english, source) ? t(source as MessageKey) : source;
  const errorText = (raw: string) => workspaceError(raw, en);
  return {locale, t, label, errorText, separator: en ? ', ' : '、'};
}

const Language = createContext<(ReturnType<typeof translations> & {select: (locale: Locale) => void}) | null>(null);

export function LanguageProvider({children}: {children: ReactNode}) {
  const [locale, setLocale] = useState(initialLocale);
  const value = useMemo(() => ({
    ...translations(locale),
    select(next: Locale) {
      setLocale(next);
      try {
        localStorage.setItem(storageKey, next);
      } catch {
        // Keep the in-memory choice.
      }
    },
  }), [locale]);

  useLayoutEffect(() => {
    document.documentElement.lang = locale;
    document.title = value.t('WorldMax · 一个世界，一部长片');
  }, [locale, value]);

  return <Language.Provider value={value}>{children}</Language.Provider>;
}

export function useI18n() {
  const value = useContext(Language);
  if (!value) throw new Error('Missing LanguageProvider');
  return value;
}

export function LanguageSelect() {
  const {locale, select, t} = useI18n();
  return (
    <label className="language-select" title={t('界面语言')}>
      <Languages size={15} aria-hidden="true" />
      <select aria-label={t('界面语言')} value={locale} onChange={(event) => select(event.target.value as Locale)}>
        <option value="zh-CN" lang="zh-CN">简体中文</option>
        <option value="en" lang="en">English</option>
      </select>
    </label>
  );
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
