// Shapes of the radar files the pipeline publishes (pipeline/watchtower/loaders/opera_disp_s1.py).
export type Geometry = { orbit_pass_direction: string; track_number: number } | null;

export type SeriesFile = {
  units: 'mm';
  kind: string;
  reference: string;
  source: string;
  frames: Record<string, {
    geometry: Geometry;
    dates: string[];
    stations: Record<string, { lon: number; lat: number; mm: (number | null)[] }>;
  }>;
};

export type ProgressFile = {
  frames: Record<string, {
    stations: [string, number, number][];
    products_listed?: number;
    products_read?: number;
    last_secondary?: string | null;
    holes?: number;
    geometry?: Geometry;
    footprint?: [number, number][];
  }>;
};

export const FRAMES_PATH = 'radar/opera_disp_s1/progress.json';
export const SERIES_PATH = 'radar/opera_disp_s1/series.json';

export function frameName(id: string, g: Geometry | undefined): string {
  return g ? `${g.orbit_pass_direction} · track ${g.track_number}` : `Frame ${id}`;
}

export const ascending = (g: Geometry | undefined) => g?.orbit_pass_direction?.toLowerCase().startsWith('asc') ?? false;

/** "20261119T135106Z" or "2026-11-19" -> "19 Nov 2026" */
export function day(s: string | null | undefined): string {
  if (!s) return '—';
  const iso = s.length >= 8 && !s.includes('-') ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s.slice(0, 10);
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-AU', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
}
