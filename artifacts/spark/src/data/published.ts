import { useQuery } from '@tanstack/react-query';

// Files the pipeline publishes on the repo's `data` branch, read through the API's /api/data route.
// null = not published yet. Nothing here is ever filled with a guess.
export function usePublished<T>(path: string | null) {
  return useQuery({
    queryKey: ['published', path],
    enabled: !!path,
    staleTime: 60_000,
    queryFn: async (): Promise<T | null> => {
      const res = await fetch(`/api/data/${path}`);
      if (res.status === 404) return null;
      if (!res.ok) throw new Error(`${path}: ${res.status}`);
      return (path!.endsWith('.csv') ? parseCsv(await res.text()) : await res.json()) as T;
    },
  });
}

/** Minimal CSV reader for the pipeline's own files (pandas quoting rules). */
export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  let row: string[] = [], cell = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') { row.push(cell); cell = ''; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); cell = '';
      if (row.length > 1 || row[0] !== '') rows.push(row);
      row = [];
    } else cell += ch;
  }
  if (cell !== '' || row.length) { row.push(cell); rows.push(row); }
  const [head = [], ...body] = rows;
  return body.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i] ?? ''])));
}

export const num = (s: string | undefined): number | null => (s == null || s === '' ? null : Number(s));
