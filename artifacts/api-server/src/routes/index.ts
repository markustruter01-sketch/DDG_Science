import { Router, type IRouter } from "express";
import healthRouter from "./health";
import ingestRouter from "./ingest";
import statusRouter from "./status";

const router: IRouter = Router();

router.use(healthRouter);
router.use(ingestRouter);
router.use(statusRouter);

export default router;
