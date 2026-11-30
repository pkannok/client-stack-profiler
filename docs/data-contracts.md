# Data Contracts

**Status:** Draft  
**Schema version:** 0.1.0

This document defines the logical contracts for client configuration, evidence, analyst review, and approved snapshots.

Machine-readable JSON Schema definitions will implement these contracts in `schemas/`.

## 1. General conventions

- JSON Schema Draft 2020-12.
- Explicit `schema_version` on every top-level artifact.
- ISO 8601 timestamps with time zones.
- Stable entity IDs for clients, domains, technology instances, relationships, and findings.
- Hostnames normalized to lowercase, without schemes, paths, or trailing dots.
- URLs retained separately from hostnames.
- Unknown information represented explicitly, not fabricated.
- Evidence references stored as stable identifiers.

### Stable identity rules

An entity ID must remain stable when its underlying real-world identity remains the same.

For example, changes to a GTM container's accessibility must not create a new technology instance.

If a GTM container ID is replaced, the inventory must represent the replacement rather than silently reassigning the previous container's identity.

## 2. Client configuration

File: `client.yaml`

Required:

| Field            | Type        | Description                  |
| ---------------- | ----------- | ---------------------------- |
| schema_version   | string      | Contract version             |
| client_id        | string      | Stable client identifier     |
| name             | string      | Client display name          |
| parent_client_id | string/null | Optional parent organization |
| business_id      | string/null | Optional distinct business   |
| domains          | array       | Known domain inventory       |

Each domain contains:

- `domain_id`
- `hostname`
- `role`
- `representative_urls`
- `ownership`
- `scan_enabled`

Example:

```yaml
schema_version: "0.1.0"
client_id: example-client
name: Example Client
parent_client_id: null
business_id: null

domains:
  - domain_id: domain-main
    hostname: www.example.com
    role: marketing
    ownership: client
    scan_enabled: true
    representative_urls:
      - https://www.example.com/

  - domain_id: domain-shop
    hostname: shop.example.com
    role: ecommerce
    ownership: client
    scan_enabled: true
    representative_urls:
      - https://shop.example.com/
```

Discovery may propose additional domains, but automatically discovered candidates must not be silently promoted to confirmed client-owned domains.

## 3. Scan evidence

File: `evidence.json`

Required top-level fields:

- `schema_version`
- `run_id`
- `client_id`
- `scanner_version`
- `adapter_version`
- `started_at`
- `completed_at`
- `coverage`
- `observations`

Each observation contains:

| Field       | Description                           |
| ----------- | ------------------------------------- |
| finding_id  | Stable logical finding identifier     |
| subject_id  | Domain or technology entity reference |
| kind        | Finding classification                |
| value       | Observed value                        |
| confidence  | High, medium, low, or unknown         |
| method      | Detection technique                   |
| observed_at | Observation timestamp, null if unrecorded |
| evidence    | Supporting references                 |

Evidence references should identify the source domain, inspected URL, and relevant signal, with sensitive values redacted.

`scanner_version` and `adapter_version` are provenance fields. Synthetic
fixtures use synthetic source versions. `started_at` is null when no start
time was recorded. `completed_at` records completion of evidence collection.
Use a recorded event time for `observed_at` and leave untimed observations null.

Evidence is immutable once a run is finalized.

New runs also archive `client.yaml` and write `provenance.json`. The manifest
records the schema version, client and run IDs, normalizer version, and SHA-256
digests of the archived configuration, inventory, and evidence. The saved
inventory is authoritative. A run without a manifest is `legacy-unknown` and
must never be re-normalized in place. See [ADR-0002](ADR-0002.md).

## 4. Normalized inventory

File: `inventory.json`

The normalized inventory represents the client architecture independently of the evidence producer.

Required:

- `schema_version`
- `client_id`
- `run_id`
- `domains`
- `technologies`
- `relationships`
- `findings`
- `coverage`

Technology instances include:

- `technology_id`
- `name`
- `category`
- `domain_ids`
- `identifiers`
- `finding_ids`

Supported categories initially include:

- `tag_manager`
- `analytics`
- `cms`
- `ecommerce`
- `booking`
- `consent`
- `marketing`
- `other`

Relationship records contain:

- `relationship_id`
- `source_id`
- `target_id`
- `relationship_type`
- `confidence`
- `finding_ids`

Relationship types initially include:

- `navigates_to`
- `redirects_to`
- `integrates_with`
- `shares_measurement`
- `shares_consent_platform`
- `managed_by`

Relationship records must not infer confirmed technical integration merely from common vendor detection.

## 5. Analyst annotations

The editable source is `clients/<client>/annotations.yaml`, validated by
`annotations.schema.json`. It contains `schema_version`, `client_id`, and
`annotations`. Review and snapshot records preserve copies of the notes used
for that document. A scan does not overwrite the client file.

Durable notes are authoritative by default. Use distinct IDs for run-only
notes. Use `annotation_state.override_ids` in the review to mark an intentional
override of a current durable note for the same subject. The generated
`durable_ids` and `durable_digest` track source changes and deletions.
See [ADR-0003](ADR-0003.md).

Required:

- `annotation_id`
- `subject_id`
- `annotation_type`
- `text`
- `author`
- `updated_at`

Initial annotation types:

- `access_limitation`
- `ownership`
- `implementation_note`
- `known_issue`
- `planned_migration`
- `other`

Annotations are linked to normalized entities and carried forward when the matching entity continues to exist.

If an entity is removed or cannot be confidently matched, keep its annotation
in the client file and historical records and flag it for reconciliation.
Reuse the subject ID when the same entity is seen again. Do not derive it from
the current run or from a display name. Replacing a GTM container requires a new
identifier ID. The previous container's notes do not transfer automatically.

## 6. Review contract

File: `review.yaml`

Required:

- `schema_version`
- `client_id`
- `run_id`
- `inventory_digest`
- `evidence_digest`
- `client_digest` (required for readiness)
- `normalizer_version` (required for readiness)
- `annotation_state` (required for readiness)
- `tasks`
- `annotations`
- `approval`

Each review task includes:

| Field        | Description                         |
| ------------ | ----------------------------------- |
| task_id      | Stable verification task identifier |
| subject_ids  | Entities requiring verification     |
| rule_id      | Rule that generated the task        |
| reason       | Why verification is required        |
| instructions | Specific checks                     |
| status       | Review disposition                  |
| reviewer     | Person completing the check         |
| reviewed_at  | Verification timestamp              |
| notes        | Findings or limitations             |

Supported statuses:

- `pending`
- `confirmed`
- `issue_found`
- `not_applicable`
- `unable_to_verify`

The source digests bind the review to the archived client configuration and
saved run artifacts. Digests use compact, key-sorted UTF-8 JSON of parsed
documents. Legacy reviews may omit the new fields at schema-validation time.
They must be regenerated and reverified before approval.

Approval metadata includes:

- `status`
- `reviewer`
- `approved_at`
- `inventory_digest`
- `review_digest`

An approval must be invalidated or require regeneration if material reviewed content changes after sign-off.

Approval means the reviewer signed off on how the document presents its
findings and limitations. Each task keeps its own verification outcome.
Approved documentation may contain `issue_found` and `unable_to_verify`
outcomes with explanatory notes. Approval does not certify the implementation
or regulatory compliance.

## 7. Approved snapshot

File: `snapshots/<snapshot-id>.json`

Required:

- `schema_version`
- `snapshot_id`
- `client_id`
- `run_id`
- `created_at`
- `inventory`
- `review`
- `source_digests`

The snapshot envelope identifies the client and run once. The embedded
inventory contains domains, technologies, relationships, findings, and
coverage. The embedded review contains tasks, annotations, and an approval
with `status: approved`, `reviewer`, and `approved_at`. Use `created_at`
for when the snapshot artifact was created and `review.approval.approved_at`
for when the reviewer signed off.

New snapshots store `source_digests.client`, `inventory`, `evidence`, and
`review`. These bind the archived configuration, saved inventory and
evidence, and reviewed payload before sign-off. Older snapshots may omit the
client digest. Embedded records omit the standalone artifacts' envelopes,
digests, and annotation merge metadata.

Approved snapshots are immutable. Retain the approved report, the reviewed
client configuration revision, and the finalized run artifacts for historical
context and report reproduction without rescanning.

## 8. Historical comparison

Diff processing compares approved snapshots.

Every difference includes:

- `entity_id`
- `change_type`
- `before`
- `after`
- `evidence_status`
- `review_required`

Change types:

- `added`
- `changed`
- `removed_confirmed`
- `not_observed`
- `unresolved`

A missing detection is not automatically a confirmed removal.

Changes in analyst annotations are tracked independently from technology changes.

## 9. Schema evolution

Schemas use explicit versions.

Backward-compatible additions may be introduced within the supported contract version.

Breaking changes require:

1. A schema version increment.
2. Migration logic or explicit compatibility handling.
3. Regression tests against archived fixtures.
4. An architecture decision record.

Approved historical snapshots must remain readable after future schema changes.
