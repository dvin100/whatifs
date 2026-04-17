DROP TABLE IF EXISTS "tcosts" CASCADE;
CREATE TABLE "tcosts" (
    "scenario_id" BIGINT PRIMARY KEY,
    "trade_date" DATE,
    "business_date" DATE,
    "gfs_id" INTEGER,
    "strategy" TEXT,
    "model_version" INTEGER,
    "size" DOUBLE PRECISION,
    "slope" DOUBLE PRECISION,
    "arrival_time" TIMESTAMP
);
