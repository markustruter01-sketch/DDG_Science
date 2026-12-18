import { Router, type IRouter } from "express";
import { count, desc, eq } from "drizzle-orm";
import { db, ingestRecordsTable } from "@workspace/db";
import { GetStatusResponse } from "@workspace/api-zod";

const router: IRouter = Router();

router.get("/status", async (_req, res) => {
  const [{ records }] = await db.select({ records: count() }).from(ingestRecordsTable);
  const [last] = await db.select().from(ingestRecordsTable).orderBy(desc(ingestRecordsTable.id)).limit(1);
  const [counters] = await db
    .select()
    .from(ingestRecordsTable)
    .where(eq(ingestRecordsTable.type, "counters"))
    .orderBy(desc(ingestRecordsTable.id))
    .limit(1);
  const c = counters?.body as { counters?: Record<string, unknown> } | undefined;
  res.json(
    GetStatusResponse.parse({
      ingest: {
        configured: Boolean(process.env.INGEST_SIGNING_KEY),
        records,
        lastReceivedAt: last?.receivedAt.toISOString() ?? null,
        lastType: last?.type ?? null,
      },
      counters: c?.counters ? { ...c.counters, receivedAt: counters.receivedAt.toISOString() } : null,
    }),
  );
});

export default router;
