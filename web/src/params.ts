import type {Catalog, Genre, Params, Style} from './types';

const STORAGE = 'worldmax-new-project';

export function loadDraft(videoBackend: Params['video_backend'], catalog: Catalog): Params {
  const defaults = {...catalog.workflow.defaults, video_backend: videoBackend};
  try {
    const raw = window.localStorage.getItem(STORAGE);
    if (raw) return {...defaults, ...JSON.parse(raw), shot_seconds: defaults.shot_seconds, video_backend: videoBackend};
  } catch {
    // ignore
  }
  return defaults;
}

export function saveDraft(params: Params) {
  try {
    window.localStorage.setItem(STORAGE, JSON.stringify(params));
  } catch {
    // ignore
  }
}

export function formatDuration(seconds: number): string {
  const rounded = Math.round(seconds);
  return Math.floor(rounded / 60) + ':' + String(rounded % 60).padStart(2, '0');
}

export function genreLabel(catalog: Catalog | undefined, key: string): string {
  return catalog?.genres.find((genre: Genre) => genre.key === key)?.label || key;
}

export function styleLabel(catalog: Catalog | undefined, key: string): string {
  return catalog?.styles.find((style: Style) => style.key === key)?.label || key;
}
