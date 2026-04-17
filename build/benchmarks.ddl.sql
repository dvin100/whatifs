DROP TABLE IF EXISTS "benchmarks" CASCADE;
CREATE TABLE "benchmarks" (
    "scenario_id" BIGINT PRIMARY KEY,
    "trade_date" DATE,
    "business_date" DATE,
    "gfs_id" INTEGER,
    "entity_id" DOUBLE PRECISION,
    "index_id" INTEGER,
    "benchmark_weight_security" DOUBLE PRECISION,
    "next_benchmark_weight" DOUBLE PRECISION,
    "future_benchmark_weight_security" DOUBLE PRECISION,
    "future_business_date" TEXT,
    "share_rank" TEXT,
    "arrival_time" TIMESTAMP,
    "index_weight_date" TEXT,
    "security_reference_date" DATE,
    "share_rank_date" DATE,
    "benchmark_weight_entity" DOUBLE PRECISION,
    "future_benchmark_weight_entity" DOUBLE PRECISION,
    "emn_benchmark_placeholder" DOUBLE PRECISION
);
