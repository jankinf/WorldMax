import {useState} from 'react';
import type {Catalog, Genre, Params, Style} from './types';

const STORAGE = 'worldmax-new-project';

export const DEFAULT_PARAMS: Params = {
  plots: 8,
  shots: 16,
  shots_limit: null,
  shot_seconds: 10,
  genre: 'modern_urban',
  style: 'cinematic_realism',
  keywords: [],
  protagonist: '',
  extra: '',
  video_backend: 'api',
};

export function loadDraft(videoBackend: Params['video_backend']): Params {
  const defaults = {...DEFAULT_PARAMS, video_backend: videoBackend};
  try {
    const raw = window.localStorage.getItem(STORAGE);
    if (raw) return {...defaults, ...JSON.parse(raw)};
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

export function estimatedSeconds(params: Params): number {
  const per = params.shot_seconds === 5 ? 5.0417 : params.shot_seconds === 15 ? 15.125 : 10.0833;
  return Math.round(params.shots * per);
}

/** Rough wall clock: world build plus a few minutes per 10-second shot. */
export function estimatedMinutes(params: Params): number {
  const shots = params.shots_limit || params.shots;
  const factor = params.shot_seconds === 5 ? 0.6 : params.shot_seconds === 15 ? 1.4 : 1;
  return Math.round(12 + shots * factor * (3 + (params.video_backend === 'local' ? 4 : 1)));
}

export function genreLabel(catalog: Catalog | undefined, key: string): string {
  return catalog?.genres.find((genre: Genre) => genre.key === key)?.label || key;
}

export function styleLabel(catalog: Catalog | undefined, key: string): string {
  return catalog?.styles.find((style: Style) => style.key === key)?.label || key;
}

export function useSlug(initial = ''): [string, (value: string) => void] {
  const [value, setValue] = useState(initial);
  return [value, setValue];
}
