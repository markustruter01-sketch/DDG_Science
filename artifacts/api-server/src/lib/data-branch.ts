// The pipeline publishes its results to the repo's public `data` branch. One source of truth for the address.
export const DATA_BASE = (
  process.env.KESTREL_DATA_BASE ?? "https://raw.githubusercontent.com/markustruter01-sketch/DDG_Science/data/"
).replace(/\/?$/, "/");

const CACHE_MS = 60_000;
const cache = new Map<string, { at: number; status: number; body: string; type: string }>();

/** Read one published file, cached for a minute. status 404 = not published yet. */
export async function readPublished(path: string): Promise<{ status: number; body: string; type: string }> {
  const hit = cache.get(path);
  if (hit && Date.now() - hit.at < CACHE_MS) return hit;
  const res = await fetch(DATA_BASE + path, { signal: AbortSignal.timeout(15_000) });
  if (res.status !== 404 && !res.ok) throw new Error(`data branch answered ${res.status} for ${path}`);
  const out = {
    at: Date.now(),
    status: res.status === 404 ? 404 : 200,
    body: res.status === 404 ? "" : await res.text(),
    type: path.endsWith(".csv") ? "text/csv; charset=utf-8" : "application/json; charset=utf-8",
  };
  cache.set(path, out);
  return out;
}
