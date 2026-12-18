import { Router, type IRouter } from "express";
import { GetStatusResponse } from "@workspace/api-zod";
import { DATA_BASE, readPublished } from "../lib/data-branch";
import { logger } from "../lib/logger";

const router: IRouter = Router();

router.get("/status", async (_req, res) => {
  try {
    const f = await readPublished("status.json");
    const s = f.status === 404 ? null : (JSON.parse(f.body) as
      { generated_at: string; code_commit: string; run_url: string | null; counters: Record<string, unknown> | null });
    res.json(
      GetStatusResponse.parse({
        source: DATA_BASE + "status.json",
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
