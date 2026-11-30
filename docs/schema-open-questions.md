# ADR 001: Initial normalized schemas

**Status:** Proposed. The draft schemas and fixtures implement the choices below
so that they can be reviewed before the adapter and approval workflow depend on
them.

`client-stack-profiler` is a standalone repository. The fixture workflow
starts with synthetic documents that conform to `evidence.schema.json`.
The evidence contract is the boundary for a future scanner adapter.
The stabilization decisions supersede earlier proposals on saved inventory
and client bindings ([ADR-0002](ADR-0002.md)) and durable annotations
([ADR-0003](ADR-0003.md)).

## Draft contract choices

| Open point in the specifications | Proposed representation in the schemas |
| --- | --- |
| Stable ID syntax and scope | Use lowercase slugs. Use type prefixes for domain, technology, finding, evidence, identifier, relationship, annotation, and task IDs. Snapshot IDs can use a client slug and date, such as `example-client-20261130`. Review and annotation subject references accept any entity slug to support client and business IDs. Resolve them in the client context and reject ambiguous collisions. |
| Coverage and provenance shapes | Record one coverage record per known domain, with inspected URLs and a limitation note unless scanned. Observations carry structured evidence entries with stable IDs, source domain and URL, signal, and a redaction flag. Inventory findings retain the normalized claim and evidence IDs. Use scalar claim values and explicit null for unknowns. Split compound signals into separately reviewable claims where possible. |
| Domain ownership and discovery | Use `client`, `third_party`, and `unknown` for ownership. Domain roles, finding kinds, identifier kinds, and rule IDs accept lower snake case tokens so the adapter can add new kinds without a schema change. Leave the discovery candidate artifact open. Require an explicit promotion step before adding a candidate as a known client-owned domain. |
| Relationship assertions | Add `basis` with `observed`, `inferred`, and `verified` to fulfill the specification's requirement to distinguish inference from confirmation. Use confidence independently of the verification state. |
| Task dispositions and sign-off | Treat tasks in `review.yaml` as mandatory. Pending tasks have null reviewer and timestamp. Every completed task requires a reviewer and timestamp. Issues and inability to verify require a note. Use `pending` and `approved` for approval status, with null sign-off fields while pending. Approved reviews reject any pending task. |
| Binding sources to an exact review | Review binds evidence, inventory and archived client configuration. Use lowercase `sha256:<hex>` digests. Hash the reviewed payload excluding its entire `approval` object to avoid a self-reference. Keep the bindings together in the snapshot's `source_digests`. |
| Snapshot identity and timing | Put the client and run identifiers in the snapshot envelope. Keep one sign-off in `review.approval`. Snapshot creation and review approval are independent timestamps. Coverage comes from the embedded inventory. Retain the reviewed client configuration revision and finalized evidence for business identity, scan timing, scanner and adapter versions, and detailed provenance. |
| Date syntax and validation | Use zoned RFC 3339 timestamps with seconds from 00 to 59. Use null when the evidence producer did not record a collection start or event time. |
| Durable notes | Keep one client-level `annotations.yaml` file. Reviews and snapshots preserve the effective notes used for that document. Run overrides are explicit. |

The required `relationship.basis` and standalone `review.evidence_digest`
address requirements elsewhere in the drafts. The compact snapshot shape
supersedes the earlier proposal within the unpublished `0.1.0` draft.
The schema IDs are versioned local registry keys. Validation can resolve all
schema references with the files in `schemas/`.

## MVP scope

The model tracks client notes, observed technology, and the review of a document.
The approved snapshot captures the inventory and review contents. Its embedded
review is the source for the snapshot's annotations and sign-off. The snapshot
envelope supplies their client and run context.

## Application checks and decisions before integration

- Define how IDs are assigned and matched across scans, including GTM container
  replacement, identifier ownership, task regeneration, and annotations whose
  subjects can no longer be matched. Validate entity ID uniqueness and resolve
  references against entities and evidence in the correct client and run.
- Keep future source-specific mappings outside the core evidence-to-inventory
  projection. Domain discovery and the representation of discovered candidates
  are deferred.
- Verify saved source digests and review bindings before approval. The compact,
  key-sorted UTF-8 JSON representation makes sample digests reproducible.
- Check that source artifacts belong to the same client and run, that all
  applicable review rules generated tasks, and that review dispositions still
  apply to the reviewed findings. An empty task list is structurally valid when
  there are no applicable tasks.
- Use a report fixture to confirm that the snapshot and retained sources can
  reproduce the approved report without rescanning.
- Enforce run and snapshot immutability in the file writer. Reject an existing
  destination and publish the latest pointer only after the approved files have
  been created successfully. JSON Schema validates structure at a point in time.
  Reference resolution, digest verification, workflow rules, and storage
  guarantees belong to application code.

## Fixture CLI decisions

- The CLI follows the repository's Python, `unittest`, and JSON Schema tooling.
  PyYAML reads and writes the editable contracts. The normalization module
  receives validated evidence and client configuration as plain data.
- For imported fixtures, an explicit `navigation` or `redirect` observation
  uses a domain subject and a target hostname or configured domain ID as its
  scalar value. The methods `direct_navigation` and `direct_redirect` mark
  the corresponding edges observed. Other methods mark edges inferred. An
  unconfigured target stays a finding without a diagram edge. The schema has
  no typed endpoint pair for general technology relationships.
- Observations of kind `ecommerce_platform`, `booking_platform`, or
  `consent_platform` use their string value as the platform name. A generic
  `platform` maps to category `other`. GTM container IDs and GA4 measurement
  IDs use the existing `container_id` and `measurement_id` observations.
  Other valid observations remain findings. Generated technology IDs use the
  domain and observed identity. Explicit technology subjects must be resolved
  by a supported observation, and imported finding IDs are preserved.
- Digests use sorted compact UTF-8 JSON of the parsed artifacts. The review
  digest excludes its approval block. The working review records dispositions,
  and the snapshot records sign-off. New runs retain and bind the archived
  client configuration with their validated inventory and evidence.
- The snapshot uses a stable client/run filename. Its dated metadata comes
  from the creation and sign-off timestamps. Exclusive publication prevents
  an existing snapshot or report from being overwritten. On a handled write
  failure, the command removes only the incomplete publication's files.
  Recovery after abrupt termination between file publications is manual.

## Validation

Install the local package and its dependencies with `python -m pip install -r requirements-test.txt`
and run `python -B -m unittest discover -s tests -v`. The JSON fixture bundles
represent the data model after parsing, including the client and review
documents that will be authored in YAML.
