# CLI Contracts

**Status:** Draft  
**CLI name:** `martech-profile`

These contracts describe the standalone profiler's intended interface.

The implemented fixture milestone exposes `scan --input` (normalized evidence
only), `review` with `--check`, `generate` with Markdown output, and
`approve`. Browser options, custom output paths, `init`, and `diff` are
future work. See the [CLI quickstart](../README.md) for a runnable example.

## Global behavior

Every command supports:

- `--help`
- `--version`
- `--project-root PATH`
- `--json` for machine-readable command results, where supported

Commands run locally without a web service or database.

All relative paths resolve against the project root.

### Exit codes

| Code | Meaning                               |
| ---- | ------------------------------------- |
| 0    | Completed successfully                |
| 1    | Operational failure                   |
| 2    | Invalid arguments or input            |
| 3    | Schema or validation failure          |
| 4    | Required review incomplete            |
| 5    | Requested resource missing            |
| 6    | Existing or immutable output conflict |

## `init`

Create a client configuration.

```bash
martech-profile init example-client \
  --name "Example Client" \
  --domain www.example.com
```

Optional:

- `--parent-client ID`
- `--business ID`
- `--force` (may replace only unapproved working configuration, after validation)

Outputs:

- `clients/example-client/client.yaml`

Requirements:

- Validate client slug.
- Reject existing client configurations unless explicitly permitted.
- Generate stable initial entity identifiers.
- Do not initiate scanning.

## `scan`

Import a JSON document that conforms to `evidence.schema.json`:

```bash
martech-profile scan example-client \
  --input ./evidence.json
```

Options:

- `--input PATH` (required for fixture import)
- `--run-id ID` (optional run ID override)

Live collection, including domain selection and custom scan output paths,
is deferred to a later milestone.

Behavior:

- Load client configuration.
- Validate the supplied evidence document and normalize its observations into inventory.
- Record scan coverage and limitations.
- Preserve existing reviews and annotations independently.
- Write a new scan artifact.
- Do not automatically approve findings.

Outputs:

- `clients/<client>/runs/<run-id>/evidence.json`
- `clients/<client>/runs/<run-id>/inventory.json`
- `clients/<client>/runs/<run-id>/client.yaml` (archived configuration)
- `clients/<client>/runs/<run-id>/provenance.json` (normalizer version and input digests)

Scanning must not overwrite previous run artifacts. The inventory is
normalized once and loaded as saved by subsequent commands.

## `generate`

Generate an unapproved profile from a normalized scan.

```bash
martech-profile generate example-client \
  --run-id <run-id>
```

Options:

- `--run-id ID`
- `--output PATH`
- `--format markdown`

Behavior:

- Read normalized inventory.
- Read applicable annotations from `clients/<client>/annotations.yaml`.
- Render the domain relationship diagram.
- Include outstanding review flags.
- Produce deterministic Markdown from the same inputs.

Output:

- `clients/<client>/runs/<run-id>/profile.draft.md`

The report must clearly indicate that it is unapproved.

## `review`

Create or validate a structured review file.

```bash
martech-profile review example-client \
  --run-id <run-id>
```

Options:

- `--run-id ID`
- `--check`
- `--output PATH`

Behavior:

- Generate required review tasks from detection confidence and configuration rules.
- Include applicable notes from `clients/<client>/annotations.yaml` in the review.
- Do not automatically carry forward verification outcomes when material findings or underlying evidence have changed.
- Preserve analyst-entered review decisions when regenerating tasks for the same unchanged run.
- Report missing dispositions.

Outputs:

- `clients/<client>/runs/<run-id>/review.yaml`

With `--check`, validate the existing review without modifying it. The same
readiness checks gate approval, including source bindings, annotation freshness
and conflicts, and completion of the mandatory checklist.

## `approve`

Validate and publish a reviewed snapshot.

```bash
martech-profile approve example-client \
  --run-id <run-id> \
  --reviewer "Analyst Name"
```

Required:

- `--run-id`
- `--reviewer`

Behavior:

- Validate schemas.
- Confirm mandatory review tasks have dispositions.
- Require notes for identified issues or unresolved verification limitations.
- Bind sign-off to the exact reviewed client configuration, inventory, evidence,
  and effective annotations.
- Generate the approved report.
- Store immutable snapshot artifacts.
- Update `latest.md` only after approval succeeds.

Outputs:

- `clients/<client>/snapshots/<snapshot-id>.json`
- `clients/<client>/reports/<snapshot-id>.md`
- `clients/<client>/latest.md`

Approval must fail if source files have materially changed after review without corresponding revalidation.

Existing snapshot IDs cannot be overwritten.

## `diff`

Compare two approved snapshots.

```bash
martech-profile diff example-client \
  --from <snapshot-id> \
  --to <snapshot-id>
```

Shortcut:

```bash
martech-profile diff example-client --latest
```

Behavior:

- Compare normalized entities using stable identifiers.
- Compare technologies, identifiers, relationships, and material annotations.
- Distinguish removal from failure to observe.
- Report changes in review or verification status.
- Do not infer an exact migration date from scan timestamps.

Output:

- Markdown summary by default.
- Structured JSON with `--json`.

## CLI guarantees

1. No command silently modifies an approved snapshot.
2. All write operations are validated before publication.
3. Collection failures and gaps reported by the evidence producer are reflected in coverage.
4. Generated output is reproducible from its source data and tool version.
5. Review and approval are separate operations.
6. Any AI-generated descriptive content remains subject to the same evidence and review requirements.
