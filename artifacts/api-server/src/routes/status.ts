import { Router, type IRouter } from "express";
import { GetStatusResponse } from "@workspace/api-zod";
import { logger } from "../lib/logger";

// The pipeline publishes status.json to the repo's public `data` branch. One source of truth for the address.
const DATA_URL =
  process.env.KESTREL_DATA_URL ??
  "https://raw.githubusercontent.com/markustruter01-sketch/DDG_Science/data/status.json";
const CACHE_MS = 60_000;

let cached: { at: number; body: unknown } | null = null;

async function readStatus(): Promise<unknown> {
  if (cached && Date.now() - cached.at < CACHE_MS) return cached.body;
  const res = await fetch(DATA_URL, { signal: AbortSignal.timeout(10_000) });
  if (res.status === 404) return null; // the pipeline has not published yet
  if (!res.ok) throw new Error(`data branch answered ${res.status}`);
  const body = await res.json();
  cached = { at: Date.now(), body };
  return body;
}

const router: IRouter = Router();

router.get("/status", async (_req, res) => {
  try {
    const s = (await readStatus()) as
      | { generated_at: string; code_commit: string; run_url: string | null; counters: Record<string, unknown> | null }
      | null;
    res.json(
      GetStatusResponse.parse({
        source: DATA_URL,
        pipeline: s ? { lastRunAt: s.generated_at, codeCommit: s.code_commit, runUrl: s.run_url } : null,
        counters: s?.counters ?? null,
      }),
    );
  } catch (err) {
    logger.warn({ err }, "could not read pipeline status");
    res.status(502).json({ error: "could not read the pipeline's published status" });
  }
});

export default router;
