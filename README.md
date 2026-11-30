# Martech Stack Profiler

`client-stack-profiler` is a standalone project. The CLI builds an approved
client profile from local, synthetic evidence using Python 3.10 or newer.
The profiler accepts the evidence contract as its input boundary. A future
scanner adapter can produce that document independently.

```sh
python -m pip install .
python examples/setup_demo.py demo
martech-profile --project-root demo scan harbor-inns --input evidence.json
martech-profile --project-root demo review harbor-inns --run-id run-2026-11-30
martech-profile --project-root demo generate harbor-inns --run-id run-2026-11-30
```

The setup script creates a new project with a sample client, durable annotations,
and a normalized evidence JSON file. For another fixture, put `client.yaml` at
`clients/<client>/client.yaml` and pass that client's normalized
`evidence.schema.json` document to `scan --input`. Use redacted inputs.
Paths are relative to `--project-root`, which defaults to the current
directory. The import writes
`evidence.json`, `inventory.json`, the archived `client.yaml`, and
`provenance.json` under the new run directory. Use `scan --run-id` to import
under a different run ID. Corrected configuration or evidence belongs in a new
run.

Open `demo/clients/harbor-inns/runs/run-2026-11-30/review.yaml`. Read each
task's instructions, then edit its `status`, `reviewer`, `reviewed_at` and
`notes`. Use a timestamp with a time zone. The available dispositions are
`confirmed`, `issue_found`, `not_applicable`, and `unable_to_verify`.
Include explanatory notes for issues or verification limits. Leave the
generated task definition, digests, and approval block intact.

Add run-specific notes to the review's `annotations` list. Use the client-level
`annotations.yaml` for notes that should carry forward across runs. Re-running
`review` copies in those notes and preserves edits for the same unchanged run.
Use a distinct ID for a run-only note. To override a durable note for one run,
edit its copy and list its ID in `annotation_state.override_ids`. Re-run
`review` to refresh changed or deleted durable notes. A note whose subject is
absent is listed for reconciliation. Keep the underlying `subject_id` stable.

```sh
martech-profile --project-root demo review harbor-inns --run-id run-2026-11-30 --check
martech-profile --project-root demo generate harbor-inns --run-id run-2026-11-30
martech-profile --project-root demo approve harbor-inns --run-id run-2026-11-30 --reviewer "Analyst Name"
```

The draft is `profile.draft.md` in the run directory. Approval publishes the
snapshot under `snapshots/` and the profile under `reports/`, then updates
`latest.md`. Fix stale or missing dispositions before signing off. Corrected
evidence belongs in a new run. Published paths cannot be reused. Approval
signs off on the documentation and keeps unresolved technical limitations
visible. See the [sample approved profile](examples/approved-profile.md).

Run the suite with `python -B -m unittest discover -s tests -v`.
For optional parser validation, set `MARTECH_MERMAID_DIR` to an absolute
directory with Node.js-resolvable `mermaid` (v11) and `jsdom` packages, then run
the same suite. The parser check is skipped when that variable is unset.

Browser scanning and raw scanner export import, domain discovery, `init`,
`diff`, and custom output paths remain deferred. Use a local filesystem that
supports hard links for exclusive publication. Runtime tests use temporary
projects and synthetic data.
