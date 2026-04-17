DROP TABLE IF EXISTS "scenarios" CASCADE;
CREATE TABLE "scenarios" (
    "scenario_id" BIGINT PRIMARY KEY,
    "experience_id" INTEGER,
    "timestamp" INTEGER,
    "description" TEXT
);
