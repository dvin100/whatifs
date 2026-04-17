DROP TABLE IF EXISTS "holdings" CASCADE;
CREATE TABLE "holdings" (
    "scenario_id" BIGINT PRIMARY KEY,
    "trade_date" DATE,
    "business_date" DATE,
    "gfs_id" INTEGER,
    "model_id" INTEGER,
    "model_name" TEXT,
    "corporate_action_adjustment_factor" DOUBLE PRECISION,
    "shares" DOUBLE PRECISION,
    "external_filled" INTEGER,
    "external_ongoing" INTEGER,
    "internal_filled" INTEGER,
    "internal_type" TEXT,
    "shares_settled" DOUBLE PRECISION,
    "projected_shares_settled" DOUBLE PRECISION,
    "arrival_time" TIMESTAMP,
    "is_overwritten" BOOLEAN,
    "universe_date" DATE,
    "positions_date" DATE,
    "holdings_date" DATE
);
