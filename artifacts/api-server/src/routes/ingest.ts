import { Router, type IRouter } from "express";
import { db, ingestRecordsTable } from "@workspace/db";
import { verifySignature } from "../lib/signature";

const router: IRouter = Router();

// Machine-only. Accepts signed records from the pipeline and nothing else.
router.post("/ingest", async (req, res) => {
  const key = process.env.INGEST_SIGNING_KEY;
  if (!key) {
    res.status(503).json({ error: "ingest is not configured" });
    return;
  }
  const timestamp = req.get("x-watchtower-timestamp") ?? "";
  const signature = req.get("x-watchtower-signature") ?? "";
  const raw = (req as typeof req & { rawBody?: Buffer }).rawBody;
  if (!raw || !verifySignature(raw, timestamp, signature, key)) {
    res.status(401).json({ error: "bad or expired signature" });
    return;
  }
  const body = req.body as { type?: unknown; provenance?: unknown };
  if (typeof body?.type !== "string" || !body.type || typeof body.provenance !== "object" || !body.provenance) {
    res.status(400).json({ error: "record needs a type and a provenance stamp" });
    return;
  }
  const inserted = await db
    .insert(ingestRecordsTable)
    .values({ type: body.type, body, signature })
    .onConflictDoNothing()
    .returning({ id: ingestRecordsTable.id });
  if (!inserted.length) {
    res.status(409).json({ error: "already received" });
    return;
  }
  res.status(201).json({ id: inserted[0].id });
});

export default router;
