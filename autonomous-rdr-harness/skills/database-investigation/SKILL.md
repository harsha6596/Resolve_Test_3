---
name: database-investigation
description: Inspect supplied RDR business data safely.
---
# Database Investigation

## Purpose

Inspect supplied RDR business data using safe, bounded, read-only queries.

## Procedure

Discover tables and columns before querying. Use parameter binding and incident-scoped identifiers. Return bounded rows, the redacted query, database path, and observation timestamp as evidence.

## Guardrails

Use a read-only SQLite connection. Reject writes, DDL, `ATTACH`, unsafe pragmas, multi-statement SQL, arbitrary file access, and unbounded queries. Never access the harness database through business-data tools.

## Agent operating rules

- Discover tables before querying unfamiliar data.
- Use VIN, dealer_id, submission_id, rdr_id, and status to scope investigations.
- Return factual observations and distinguish them from hypotheses.
- If the database lacks enough evidence, report that limitation.
- Never invent records, statuses, or root causes.
