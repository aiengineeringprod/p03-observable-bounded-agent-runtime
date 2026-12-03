-- Runs once when the database volume is first created.
-- Tables and indexes are created by the API at startup (app/db.py), so this file only sets the database defaults.
SET timezone = 'UTC';
