import { Router, type IRouter } from "express";
import { readPublished } from "../lib/data-branch";
import { logger } from "../lib/logger";

// Published pipeline files the dashboard charts read, passed through with a one-minute cache.
// Only these names, so this is not a general proxy.
const ALLOWED = /^(radar\/opera_disp_s1\/(series|progress)\.json|radar\/opera_disp_sites\/progress\.json|results\/[a-z0-9-]+(\.stations|\.pairs|\.points|\.placebo|\.controls|\.sites)?\.(json|csv)|results\/phase3\/exploration\.json|results\/experiments\/(batch[0-9]+|gps_audit_v[0-9]+|detectability_v[0-9]+|observability_v[0-9]+|stacking_v[0-9]+|slow_speedups_v[0-9]+|detector_league_v[0-9]+|real_failures_v[0-9]+|fine_sight_v[0-9]+|alpha_v[0-9]+|crash_maths_v[0-9]+|own_sight_v[0-9]+|forecast_practice_v[0-9]+|delay_v[0-9]+)\.json|context\/usgs_slow_landslides\.csv|results\/observability\/(rating\.json|events\.csv|tests\/[a-z0-9-]+\.csv)|results\/places(-fine)?\/[a-z0-9-]+\.json|ledger\/summary\.json)$/;

const router: IRouter = Router();

router.get(/^\/data\/(.+)$/, async (req, res) => {
  const path = (req.params as Record<string, string>)[0] ?? "";
  if (!ALLOWED.test(path)) {
    res.status(404).json({ error: "not a published dashboard file" });
    return;
  }
  try {
    const f = await readPublished(path);
    if (f.status === 404) {
      res.status(404).json({ error: "not published yet" });
      return;
    }
    res.type(f.type).send(f.body);
  } catch (err) {
    logger.warn({ err, path }, "could not read a published file");
    res.status(502).json({ error: "could not read the pipeline's published file" });
  }
});

export default router;
