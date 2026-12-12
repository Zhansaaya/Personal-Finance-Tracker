-- Runs once, when the Postgres volume is first initialised.
-- A separate, disposable database for automated tests (never use the main one).
CREATE DATABASE finance_test;
