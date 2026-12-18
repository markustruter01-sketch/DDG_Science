import { index, jsonb, pgTable, serial, text, timestamp } from "drizzle-orm/pg-core";

// Every signed record the pipeline sends. Append-only: rows are never edited.
export const ingestRecordsTable = pgTable(
  "ingest_records",
  {
    id: serial("id").primaryKey(),
    type: text("type").notNull(),
    body: jsonb("body").notNull(),
    signature: text("signature").notNull().unique(), // a replayed request cannot be stored twice
    receivedAt: timestamp("received_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (t) => [index("ingest_records_type_idx").on(t.type, t.id)],
);

export type IngestRecord = typeof ingestRecordsTable.$inferSelect;
