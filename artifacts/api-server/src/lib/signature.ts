import { createHmac, timingSafeEqual } from "node:crypto";

// Must match pipeline/watchtower/push.py: HMAC-SHA256 over "<timestamp>.<raw body>".
export const MAX_SKEW_SECONDS = 300;

export function verifySignature(rawBody: Buffer, timestamp: string, signature: string, key: string, nowMs = Date.now()): boolean {
  const ts = Number(timestamp);
  if (!Number.isFinite(ts) || Math.abs(nowMs / 1000 - ts) > MAX_SKEW_SECONDS) return false;
  const expected = createHmac("sha256", key).update(`${timestamp}.`).update(rawBody).digest();
  const given = Buffer.from(signature, "hex");
  return given.length === expected.length && timingSafeEqual(given, expected);
}
