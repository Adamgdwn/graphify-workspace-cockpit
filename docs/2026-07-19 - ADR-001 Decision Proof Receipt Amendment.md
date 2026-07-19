# ADR-001 Decision Proof Receipt Amendment

Last Updated: 2026-07-19T14:39:19-06:00
Status: Accepted for the bounded WP-0115 local contract only

This reopens ADR-001 only for this amendment. It does not alter Cockpit's sole
decision authority, authorize a Meridian integration, or reopen any other ADR-001 decision.

## Contract

`POST /decisions/{decision_id}/proof-receipts` accepts one external
`orientation_payload_digest` matching `sha256:[0-9a-f]{64}`. It returns
`decision-proof-receipt/1.0`: a `decision_receipt` and a
`decision_receipt_digest`. The inner receipt contains contract version,
decision, revision, and immutable-receipt identities; local recorded actor
label/time; choice, rationale, classification, status; orientation payload
digest; and nullable immediate-prior receipt identity/digest. The external
digest covers only the inner receipt, never itself, an envelope, or derived
current decision state.

Receipts are append-ordered in `decisions.proof_receipts`. A payload digest may
appear only once per decision. Later receipts refer to the immediately previous
stored receipt. Decision PATCHes do not alter stored receipt snapshots.

## Boundaries and limits

The route derives the actor label only from Cockpit request state. Existing
local service behavior supplies `local`; this is not an authentication claim.
The digest uses a private, dependency-free bounded RFC-8785-compatible JSON
serializer: string/null values, string keys sorted by UTF-16BE, UTF-8 output
without whitespace, and rejected controls/lone surrogates.

Migration 003 adds the JSONB array field to the existing table only and remains
unapplied. Immutability is application-level: direct database mutation or a
future code defect can still change stored data. Roll back the eventual Cockpit
commit with `git revert`; do not apply or reverse a migration under this packet.
