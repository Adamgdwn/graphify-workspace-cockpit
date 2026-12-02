-- Graphify Workspace Cockpit — Supabase schema (migration 003)
-- Apply after 001_initial.sql and 002_recommendation_action_plans.sql.
-- Safe to re-run (idempotent via IF NOT EXISTS). This artifact is not applied by the service.

ALTER TABLE decisions
  ADD COLUMN IF NOT EXISTS proof_receipts JSONB NOT NULL DEFAULT '[]'::JSONB;

COMMENT ON COLUMN decisions.proof_receipts IS
  'Append-ordered decision-proof-receipt/1.0 envelopes; application-level immutability only.';
