-- Completion column for the agreed HTML-only To-Do backend.
-- Live column name confirmed by user on manager-c: done (not is_done).
-- Status: already applied by the user on 2026-12-04; kept as the recorded migration.
-- MariaDB/Galera supports IF NOT EXISTS, so this is safe to re-run if needed.
-- Run at most once as a deliberate migration; Galera replicates DDL.

ALTER TABLE app.notes
  ADD COLUMN IF NOT EXISTS done TINYINT(1) NOT NULL DEFAULT 0 AFTER updated_at;

-- Verification:
-- DESCRIBE app.notes;
-- SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT
-- FROM information_schema.COLUMNS
-- WHERE TABLE_SCHEMA='app' AND TABLE_NAME='notes' AND COLUMN_NAME='done';
