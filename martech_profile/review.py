"""Build deterministic verification checklists from explicit inventory records."""

from .normalize import index_by, stable_id
from .storage import ProfileError, digest, validate


EDITABLE_FIELDS = ("status", "reviewer", "reviewed_at", "notes")
JOURNEY_ROLES = {"booking", "checkout", "ecommerce"}


def task(rule, identity, subjects, reason, *instructions):
    return {
        "task_id": stable_id("task", rule, identity),
        "subject_ids": list(dict.fromkeys(subjects)), "rule_id": rule,
        "reason": reason, "instructions": list(instructions),
        "status": "pending", "reviewer": None, "reviewed_at": None, "notes": None,
    }


def required_tasks(inventory):
    tasks = []
    domains = index_by(inventory["domains"], "domain_id")
    technologies = index_by(inventory["technologies"], "technology_id")
    findings = index_by(inventory["findings"], "finding_id")
    analytics_domains = {
        domain_id for tech in technologies.values()
        if tech["category"] in {"analytics", "tag_manager"} for domain_id in tech["domain_ids"]
    }
    consent = {}
    for tech in technologies.values():
        if tech["category"] == "consent":
            for domain_id in tech["domain_ids"]:
                consent.setdefault(domain_id, []).append(tech["technology_id"])
        booking_or_checkout = tech["category"] == "booking" or any(
            findings[key]["kind"] == "checkout_platform" for key in tech["finding_ids"]
        )
        external = [
            domain_id for domain_id in tech["domain_ids"]
            if domains[domain_id]["ownership"] == "third_party"
            and (booking_or_checkout or (
                tech["category"] == "ecommerce" and domains[domain_id]["role"] in {"booking", "checkout"}
            ))
        ]
        if external:
            tech_id = tech["technology_id"]
            tasks.append(task(
                "external_journey_tracking", tech_id, [tech_id, *sorted(external)],
                "An external booking or checkout platform was detected. Its tracking configuration requires verification.",
                "Confirm who operates the platform and who can inspect or manage its measurement tags.",
                "Verify whether an analytics integration exists and record tracking limitations or follow-up.",
            ))
    for finding in findings.values():
        subject = finding["subject_id"]
        if finding["confidence"] != "high":
            label = finding["kind"].replace("_", " ")
            tasks.append(task(
                "confidence_review", finding["finding_id"], [finding["finding_id"], subject],
                f"The {label} finding has {finding['confidence']} confidence.",
                "Check the underlying evidence and confirm or document what could not be verified.",
            ))
        if finding["kind"] in {"consent_platform", "consent_mode", "consent_mode_v2"}:
            attached = [subject] if subject in domains else technologies[subject]["domain_ids"]
            for domain_id in attached:
                consent.setdefault(domain_id, []).append(finding["finding_id"])

    for relationship in inventory["relationships"]:
        involved = [relationship["source_id"], relationship["target_id"]]
        if relationship["relationship_type"] not in {"navigates_to", "redirects_to", "shares_measurement"}:
            continue
        if involved[0] == involved[1] or any(key not in domains for key in involved):
            continue
        explicit_measurement = relationship["relationship_type"] == "shares_measurement"
        journey_roles = {domains[key]["role"] for key in involved}
        if not (explicit_measurement or analytics_domains.intersection(involved) or journey_roles & JOURNEY_ROLES):
            continue
        instructions = [
            "Check Google tag or GTM cross-domain settings, GA4 stream settings and unwanted referrals where applicable.",
            "Check session and identifier continuity during an authorized test journey.",
        ]
        relation_id = relationship["relationship_id"]
        tasks.append(task(
            "cross_domain_measurement", relation_id, [relation_id, *involved],
            "This relationship may be part of a cross-domain analytics journey.",
            *instructions,
        ))

    for domain_id, subjects in sorted(consent.items()):
        tasks.append(task(
            "consent_management", domain_id, [domain_id, *sorted(subjects)],
            "The evidence includes a consent platform or Consent Mode finding.",
            "Confirm CMP identity and scope and whether Google Consent Mode applies.",
            "Verify default and updated consent before and after interaction, regional differences and tag blocking.",
        ))
    for item in inventory["coverage"]:
        domain_id = item["domain_id"]
        if item["status"] != "scanned":
            tasks.append(task(
                "incomplete_coverage", domain_id, [domain_id],
                f"Coverage for {domains[domain_id]['hostname']} is {item['status'].replace('_', ' ')}.",
                "Identify which journeys remain inaccessible and record the impact on verification.",
            ))
    return sorted(tasks, key=lambda item: (item["rule_id"], item["task_id"]))


def source_digests(client, inventory, evidence):
    return {"client": digest(client), "inventory": digest(inventory), "evidence": digest(evidence)}


def source_bindings(digests, normalizer_version):
    return {
        **{f"{name}_digest": value for name, value in digests.items()},
        "normalizer_version": normalizer_version,
    }


def verify_source_bindings(review, bindings, *, allow_legacy=False):
    missing = bindings.keys() - review.keys()
    changed = [
        key.removesuffix("_digest") for key, value in bindings.items()
        if key in review and review[key] != value
    ]
    if changed:
        raise ProfileError(
            f"Review is stale: {', '.join(changed)} changed. Restore the original run inputs or import a new run and re-review.", 4
        )
    if missing and not allow_legacy:
        raise ProfileError("Legacy review lacks source bindings. Run review and reverify the checklist before approval.", 4)
    return not missing


def task_definition(item):
    return {key: value for key, value in item.items() if key not in EDITABLE_FIELDS}


def resolve_annotations(client_notes, previous):
    shared = index_by(client_notes, "annotation_id")
    local = index_by(previous.get("annotations", []), "annotation_id")
    prior_state = previous.get("annotation_state")
    previous_durable = set(prior_state["durable_ids"]) if prior_state else set(shared)
    overrides = set(prior_state["override_ids"]) if prior_state else set()
    for key in sorted(overrides):
        if key not in shared or key not in local or local[key]["subject_id"] != shared[key]["subject_id"]:
            raise ProfileError(f"Annotation override {key} requires a current durable note and a run note for the same subject.", 4)
    for key in sorted((shared.keys() & local.keys()) - overrides):
        if key not in previous_durable or (prior_state is None and shared[key] != local[key]):
            raise ProfileError(f"Annotation conflict for {key}. Keep the durable note, rename the run note, or explicitly mark an override.", 4)
    effective = dict(shared)
    effective.update({
        key: note for key, note in local.items() if key not in previous_durable or key in overrides
    })
    return [effective[key] for key in sorted(effective)], {
        "durable_ids": sorted(shared),
        "durable_digest": digest([shared[key] for key in sorted(shared)]),
        "override_ids": sorted(overrides),
    }


def build_review(inventory, bindings, client_notes, previous=None):
    tasks = required_tasks(inventory)
    if previous and verify_source_bindings(previous, bindings, allow_legacy=True):
        prior_tasks = index_by(previous["tasks"], "task_id")
        for required in tasks:
            old = prior_tasks.get(required["task_id"])
            if old and task_definition(required) == task_definition(old):
                required.update({key: old[key] for key in EDITABLE_FIELDS})
    annotations, annotation_state = resolve_annotations(client_notes, previous or {})
    return validate("review", {
        **{key: inventory[key] for key in ("schema_version", "client_id", "run_id")},
        **bindings, "tasks": tasks, "annotations": annotations, "annotation_state": annotation_state,
        "approval": {
            "status": "pending", "reviewer": None, "approved_at": None,
            "inventory_digest": None, "review_digest": None,
        },
    })


def require_ready(review, inventory, bindings, client_notes):
    verify_source_bindings(review, bindings)
    annotations, state = resolve_annotations(client_notes, review)
    if state != review.get("annotation_state") or annotations != sorted(
        review["annotations"], key=lambda note: note["annotation_id"]
    ):
        raise ProfileError("Review annotations are stale. Run review to reconcile durable notes before approval.", 4)
    actual = index_by(review["tasks"], "task_id")
    expected = required_tasks(inventory)
    if {item["task_id"] for item in expected} != actual.keys() or any(
        task_definition(item) != task_definition(actual[item["task_id"]]) for item in expected
    ):
        raise ProfileError("Review checklist does not match required tasks. Regenerate the review.", 4)
    if any(item["status"] == "pending" for item in actual.values()):
        raise ProfileError("Required review is incomplete: disposition all pending tasks.", 4)
