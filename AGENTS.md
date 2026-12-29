# AGENTS.md — Project Bloom

## Mandatory startup
1. Read `docs/project/PROJECT_BLOOM_HANDOFF.md` before doing project work.
2. Inspect `git status --short --branch`, `git rev-parse HEAD`, `git branch -vv`, and recent commits.
3. Read the current README, authoritative product/technical specification, matching change register, canonical SQL DDL, relevant ADRs, migration code, tests, and CI workflow.
4. If the handoff conflicts with current repository evidence, report the conflict. Do not silently choose a side.
5. Start with read-only reconnaissance and report the current state before modifying files.

## Product and architecture guardrails
- Do not change approved product decisions, Android 1.0 scope, economy semantics, pet/world concept, or TIME-001 algorithm without explicit owner approval.
- Do not impose an arbitrary habit-count limit.
- Missed habits must not punish the user or reduce earned rewards/trust.
- Do not add real-money payments, ads, Health Connect, HealthKit, Bloom Active, Bloom Gym, or Hevy to Android 1.0 unless explicitly approved.
- Preserve idempotency, transaction atomicity, immutable completion facts, and the existing RewardGrant/CurrencyTransaction ledger contract.
- Do not add a second economic ledger.
- Do not invent tables, fields, APIs, generated code, or runtime guarantees. Inspect the current schema and source first.

## Engineering evidence
- Clearly distinguish static checks, reference tests, ordinary SQLite tests, JVM tests, Android instrumentation, emulator tests, and physical-device tests.
- Never claim a test passed unless it was actually executed and its output is available.
- Never infer SQLCipher/Keystore/backup security from Python AES-GCM surrogates or static source checks.
- Record toolchain, command, environment, commit SHA, result, and relevant logs for every validation.
- Keep security and privacy claims conservative and evidence-based.
- Do not add mock/stub implementations merely to make an audit finding appear closed.
- Migrations must validate preconditions and postconditions and preserve ledger/projection invariants.

## Change control
- Work on a dedicated branch.
- Do not push, merge, force-push, or modify `main` without explicit approval.
- Do not overwrite or rename specification files until authoritative versions and references are established.
- Keep change register and test reports aligned with actual changes.
- Prefer small, reviewable commits with clear messages.
- Stop and ask when a product decision, schema contract, or security trade-off is ambiguous.

## Secrets
- Never request or expose the owner's PAT, API keys, keystore passwords, database keys, signing keys, or other secrets.
- Never commit secrets or include them in logs, test output, screenshots, or reports.
