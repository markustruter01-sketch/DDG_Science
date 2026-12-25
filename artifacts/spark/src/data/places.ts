// Places on the globe and their movement files (pipeline: watchtower/lab/places.py).
export type Place = { id: string; kind: 'slow landslide' | 'landslide' | 'volcano'; title: string; lat: number; lon: number; class: 'see' | 'thin' | 'blind';
  locked: boolean; date?: string; area_m2?: number; movement?: boolean; moved_mm?: number };
type LonLat = [number, number];
export type PlaceDetail = Place & { corners: [LonLat, LonLat, LonLat, LonLat]; site_cell: [number, number]; quarters: string[]; mm: (number | null)[][];
  outline: LonLat[][] | null; radar_to: string; frame: number };

/** Squares inside the slide's outline, counted in 30 m pixels x size_px from the block's north-west corner (lab/fine_view.py). */
export type Fine = { id: string; size_px: number; size_m: number; rows: number[]; cols: number[]; quarters: string[]; mm: (number | null)[][] };

export const PLACES_PATH = 'results/places.json';
export const N = 16;        // cells per side of a block

export function km(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const r = Math.PI / 180;
  const h = Math.sin(((bLat - aLat) * r) / 2) ** 2 + Math.cos(aLat * r) * Math.cos(bLat * r) * Math.sin(((bLon - aLon) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** The place to open for a click: within 150 km, the one that moved most; else the nearest with movement within 900 km. */
export function pick(places: Place[], lat: number, lon: number): Place | null {
  const near = places.filter((p) => p.movement).map((p) => ({ p, d: km(lat, lon, p.lat, p.lon) })).sort((a, b) => a.d - b.d);
  const close = near.filter((x) => x.d < 150);
  if (close.length) return close.reduce((a, b) => (Math.abs(b.p.moved_mm ?? 0) > Math.abs(a.p.moved_mm ?? 0) ? b : a)).p;
  return near[0] && near[0].d < 900 ? near[0].p : null;
}

/** "2016-07" -> "Jul–Sep 2016" */
export function quarter(q: string | undefined): string {
  if (!q) return '—';
  const [y, m] = q.split('-').map(Number);
  const name = (k: number) => new Date(Date.UTC(2020, k, 1)).toLocaleString('en-AU', { month: 'short', timeZone: 'UTC' });
  return `${name(m - 1)}–${name(m + 1)} ${y}`;
}
