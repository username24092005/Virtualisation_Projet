-- Proposed migration for the agreed HTML-only To-Do backend.
-- Run ONCE on one Galera manager after team confirmation; Galera replicates DDL.
-- Purpose: persist complete/incomplete state for POST /tasks/<id>/done.
-- The provided app.notes schema has is_pinned but no completion column.

ALTER TABLE app.notes
  ADD COLUMN is_done TINYINT(1) NOT NULL DEFAULT 0 AFTER is_pinned;

-- Verification:
-- SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT
-- FROM information_schema.COLUMNS
-- WHERE TABLE_SCHEMA='app' AND TABLE_NAME='notes' AND COLUMN_NAME='is_done';
