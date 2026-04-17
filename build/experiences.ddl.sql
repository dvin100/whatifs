DROP TABLE IF EXISTS "experiences" CASCADE;
CREATE TABLE "experiences" (
    "experience_id" INTEGER PRIMARY KEY,
    "experience_name" TEXT,
    "description" TEXT,
    "timestamp" INTEGER
);
