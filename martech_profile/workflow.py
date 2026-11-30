"""Local run lifecycle and publication of approved profiles."""

from contextlib import suppress

from .normalize import NORMALIZER_VERSION, index_by, normalize, stable_id
from .report import render_profile
from .review import build_review, require_ready, source_bindings, source_digests
from .storage import ProfileError, check_slug, digest, json_text, now, read_document, validate, write_file, write_yaml


def read_client(path, client_id):
    client = read_document(path, "client")
    if client["client_id"] != client_id:
        raise ProfileError(f"Client ID does not match the directory: {path}")
    return client


def import_run(client_dir, client_id, source, run_override=None):
    client = read_client(client_dir / "client.yaml", client_id)
    evidence = read_document(source, "evidence")
    run_id = check_slug(run_override or evidence["run_id"], "run ID")
    evidence = dict(evidence, run_id=run_id)
    inventory = normalize(client, evidence)
    provenance = validate("run-provenance", {
        "schema_version": evidence["schema_version"], "client_id": client_id, "run_id": run_id,
        "normalizer_version": NORMALIZER_VERSION,
        "source_digests": source_digests(client, inventory, evidence),
    })
    run_dir = client_dir / "runs" / run_id
    run_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        run_dir.mkdir()
    except FileExistsError as exc:
        raise ProfileError(f"Run already exists: {run_dir}", 6) from exc
    published = []
    try:
        config = run_dir / "client.yaml"
        write_yaml(config, client, exclusive=True)
        published.append(config)
        for name, artifact in (("evidence", evidence), ("inventory", inventory), ("provenance", provenance)):
            path = run_dir / f"{name}.json"
            write_file(path, json_text(artifact), exclusive=True)
            published.append(path)
    except (OSError, ProfileError):
        for path in reversed(published):
            path.unlink()
        with suppress(OSError):
            run_dir.rmdir()
        raise
    return {
        "run_id": run_id, "evidence": str(run_dir / "evidence.json"),
        "inventory": str(run_dir / "inventory.json"), "provenance": str(run_dir / "provenance.json"),
    }


def load_run(client_dir, client_id, run_id):
    run_dir = client_dir / "runs" / run_id
    client = read_client(run_dir / "client.yaml", client_id)
    inventory = read_document(run_dir / "inventory.json", "inventory")
    evidence = read_document(run_dir / "evidence.json", "evidence")
    for artifact in (inventory, evidence):
        if (artifact["client_id"], artifact["run_id"]) != (client_id, run_id):
            raise ProfileError("Run artifacts do not match the selected client and run IDs.")
    digests = source_digests(client, inventory, evidence)
    provenance_path = run_dir / "provenance.json"
    normalizer_version = "legacy-unknown"
    if provenance_path.exists():
        provenance = read_document(provenance_path, "run-provenance")
        if (provenance["client_id"], provenance["run_id"]) != (client_id, run_id):
            raise ProfileError("Run provenance does not match the selected client and run IDs.")
        changed = [name for name, value in digests.items() if provenance["source_digests"][name] != value]
        if changed:
            raise ProfileError(
                f"Run inputs are stale: {', '.join(changed)} changed since import. "
                "Restore the original inputs or import a new run and re-review.", 4
            )
        normalizer_version = provenance["normalizer_version"]
    verify_inventory_links(inventory, evidence)
    return run_dir, client, inventory, evidence, source_bindings(digests, normalizer_version)


def verify_inventory_links(inventory, evidence):
    domains = index_by(inventory["domains"], "domain_id").keys()
    technologies = index_by(inventory["technologies"], "technology_id")
    findings = index_by(inventory["findings"], "finding_id")
    subjects = domains | technologies.keys()
    evidence_ids = {
        item["evidence_id"] for observation in evidence["observations"] for item in observation["evidence"]
    }
    if index_by(inventory["coverage"], "domain_id").keys() != domains:
        raise ProfileError("Saved inventory coverage does not match its domains.")
    for item in technologies.values():
        if set(item["domain_ids"]) - domains or set(item["finding_ids"]) - findings.keys():
            raise ProfileError(f"Invalid saved inventory references for {item['technology_id']}.")
    for item in index_by(inventory["relationships"], "relationship_id").values():
        if {item["source_id"], item["target_id"]} - subjects or set(item["finding_ids"]) - findings.keys():
            raise ProfileError(f"Invalid saved inventory references for {item['relationship_id']}.")
    for item in findings.values():
        if item["subject_id"] not in subjects or set(item["evidence"]) - evidence_ids:
            raise ProfileError(f"Invalid saved inventory references for {item['finding_id']}.")


def read_review(run_dir, inventory, *, optional=False):
    path = run_dir / "review.yaml"
    if optional and not path.exists():
        return None
    review = read_document(path, "review")
    if (review["client_id"], review["run_id"]) != (inventory["client_id"], inventory["run_id"]):
        raise ProfileError("Review does not match the selected client and run IDs.")
    return review


def client_notes(client_dir, client_id):
    path = client_dir / "annotations.yaml"
    if not path.exists():
        return []
    document = read_document(path, "annotations")
    if document["client_id"] != client_id:
        raise ProfileError("Annotations do not match the selected client ID.")
    return document["annotations"]


def prepare_review(client_dir, client_id, run_id, *, check=False):
    run_dir, _, inventory, _, bindings = load_run(client_dir, client_id, run_id)
    previous = read_review(run_dir, inventory, optional=not check)
    notes = client_notes(client_dir, client_id)
    if check:
        require_ready(previous, inventory, bindings, notes)
        review = previous
    else:
        review = build_review(inventory, bindings, notes, previous)
    path = run_dir / "review.yaml"
    if not check and review != previous:
        write_yaml(path, review)
    result = {"review": str(path), "pending_tasks": sum(task["status"] == "pending" for task in review["tasks"])}
    if previous and not bindings.keys() <= previous.keys():
        result["notice"] = "Legacy review bound to saved inputs. Reverify the generated checklist."
    return result


def generate_draft(client_dir, client_id, run_id):
    run_dir, client, inventory, evidence, bindings = load_run(client_dir, client_id, run_id)
    previous = read_review(run_dir, inventory, optional=True)
    review = build_review(inventory, bindings, client_notes(client_dir, client_id), previous)
    output = run_dir / "profile.draft.md"
    write_file(output, render_profile(client, inventory, evidence, review))
    return {"draft": str(output)}


def approve(client_dir, client_id, run_id, reviewer):
    if not reviewer.strip():
        raise ProfileError("Reviewer must include a name.", 2)
    snapshot_id = f"{client_id}-{run_id}"
    if len(snapshot_id) > 128:
        snapshot_id = stable_id("snapshot", client_id, run_id)
    snapshot_file = client_dir / "snapshots" / f"{snapshot_id}.json"
    report_file = client_dir / "reports" / f"{snapshot_id}.md"
    if snapshot_file.exists() or report_file.exists():
        raise ProfileError(f"Approved output already exists for {snapshot_id}.", 6)

    run_dir, client, inventory, evidence, bindings = load_run(client_dir, client_id, run_id)
    review = read_review(run_dir, inventory)
    require_ready(review, inventory, bindings, client_notes(client_dir, client_id))

    signoff = {"status": "approved", "reviewer": reviewer.strip(), "approved_at": now()}
    reviewed_payload = {key: value for key, value in review.items() if key != "approval"}
    snapshot = validate("snapshot", {
        **{key: inventory[key] for key in ("schema_version", "client_id", "run_id")},
        "snapshot_id": snapshot_id, "created_at": now(),
        "inventory": {key: inventory[key] for key in ("domains", "technologies", "relationships", "findings", "coverage")},
        "review": {"tasks": review["tasks"], "annotations": review["annotations"], "approval": signoff},
        "source_digests": {
            "client": review["client_digest"], "inventory": review["inventory_digest"],
            "evidence": review["evidence_digest"],
            "review": digest(reviewed_payload),
        },
    })
    markdown = render_profile(client, inventory, evidence, snapshot["review"], snapshot)
    latest = client_dir / "latest.md"
    published = []
    try:
        write_file(report_file, markdown, exclusive=True)
        published.append(report_file)
        write_file(snapshot_file, json_text(snapshot), exclusive=True)
        published.append(snapshot_file)
        write_file(latest, markdown)
    except (OSError, ProfileError):
        for path in reversed(published):
            path.unlink()
        raise
    return {"snapshot": str(snapshot_file), "report": str(report_file), "latest": str(latest)}
