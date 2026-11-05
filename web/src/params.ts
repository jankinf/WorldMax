import {useState} from 'react';
import type {Catalog, Genre, Params, Style} from './types';

const STORAGE = 'worldmax-new-project';

export const DEFAULT_PARAMS: Params = {
  plots: 8,
  shots: 16,
  shots_limit: null,
  genre: 'modern_urban',
  style: 'cinematic_realism',
  keywords: [],
  protagonist: '',
  extra: '',
  video_backend: 'local',
};

export function loadDraft(): Params {
  try {
    const raw = window.localStorage.getItem(STORAGE);
    if (raw) return {...DEFAULT_PARAMS, ...JSON.parse(raw)};
  } catch {
    // ignore
  }
  return {...DEFAULT_PARAMS};
}

export function saveDraft(params: Params) {
  try {
    window.localStorage.setItem(STORAGE, JSON.stringify(params));
  } catch {
    // ignore
  }
}

export function estimatedSeconds(params: Params): number {
  return Math.round(params.shots * 10.0833);
}

/** Rough wall clock: world build plus a few minutes per 10-second shot. */
export function estimatedMinutes(params: Params): number {
  const shots = params.shots_limit || params.shots;
  return Math.round(12 + shots * (3 + (params.video_backend === 'local' ? 4 : 1)));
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
