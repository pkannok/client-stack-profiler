"""Project schema-conforming evidence into a documentation inventory."""

from .storage import ProfileError, digest, validate


NORMALIZER_VERSION = "1"


PLATFORM_KINDS = {
    "platform": "other",
    "ecommerce_platform": "ecommerce",
    "booking_platform": "booking",
    "checkout_platform": "ecommerce",
    "consent_platform": "consent",
}
IDENTIFIERS = {
    "container_id": ("GTM-", "Google Tag Manager", "tag_manager"),
    "measurement_id": ("G-", "Google Analytics 4", "analytics"),
}
JOURNEYS = {
    "navigation": ("navigates_to", "direct_navigation"),
    "redirect": ("redirects_to", "direct_redirect"),
}
CONFIDENCE = ("unknown", "low", "medium", "high")


def stable_id(prefix, *identity):
    return f"{prefix}-{digest(identity).split(':', 1)[1][:24]}"


def index_by(records, key):
    indexed = {}
    for record in records:
        value = record[key]
        if value in indexed:
            raise ProfileError(f"Duplicate {key}: {value}")
        indexed[value] = record
    return indexed


def technology_details(observation):
    kind = observation["kind"]
    value = observation["value"]
    if not isinstance(value, str) or not value.strip():
        return None
    if kind in PLATFORM_KINDS:
        return value, PLATFORM_KINDS[kind], []
    if kind in IDENTIFIERS:
        prefix, name, category = IDENTIFIERS[kind]
        if value.startswith(prefix) and len(value) > len(prefix):
            identifier = {"identifier_id": stable_id("identifier", kind, value), "kind": kind, "value": value}
            return name, category, [identifier]
    return None


def normalize(client, evidence):
    if client["client_id"] != evidence["client_id"]:
        raise ProfileError("Evidence client_id does not match the client configuration.")
    domains = index_by(client["domains"], "domain_id")
    hostnames = index_by(client["domains"], "hostname")
    coverage = index_by(evidence["coverage"], "domain_id")
    unknown = set(coverage) - domains.keys()
    if unknown:
        raise ProfileError(f"Coverage references an unconfigured domain: {sorted(unknown)[0]}")
    observations = index_by(evidence["observations"], "finding_id")
    sources = {}
    technologies = {}
    relationships = {}
    findings = []
    for finding_id, observation in sorted(observations.items()):
        subject = observation["subject_id"]
        entries = index_by(observation["evidence"], "evidence_id")
        for evidence_id, entry in entries.items():
            if entry["domain_id"] not in domains:
                raise ProfileError(f"Evidence {evidence_id} references an unconfigured domain.")
            if sources.setdefault(evidence_id, entry) != entry:
                raise ProfileError(f"Conflicting provenance for {evidence_id}.")
        finding = dict(observation, evidence=sorted(entries))
        findings.append(finding)
        if subject not in domains and not subject.startswith("tech-"):
            raise ProfileError(f"Finding {finding_id} references an unconfigured domain: {subject}")

        details = technology_details(observation)
        if details:
            name, category, identifiers = details
            domain_ids = [subject] if subject in domains else sorted({entry["domain_id"] for entry in entries.values()})
            if not domain_ids:
                raise ProfileError(f"Finding {finding_id} has no source domain for {subject}.")
            identity = identifiers[0]["identifier_id"] if identifiers else name.casefold()
            tech_id = subject if subject.startswith("tech-") else stable_id("tech", subject, category, identity)
            technology = technologies.setdefault(tech_id, {
                "technology_id": tech_id, "name": name, "category": category,
                "domain_ids": [], "identifiers": [], "finding_ids": [],
            })
            if technology["name"].casefold() != name.casefold() or technology["category"] != category:
                raise ProfileError(f"Conflicting technology observations for {tech_id}.")
            technology["domain_ids"] = sorted(set(technology["domain_ids"]) | set(domain_ids))
            for identifier in identifiers:
                if identifier not in technology["identifiers"]:
                    technology["identifiers"].append(identifier)
            technology["finding_ids"].append(finding_id)

        if subject in domains and observation["kind"] in JOURNEYS and isinstance(observation["value"], str):
            target = domains.get(observation["value"]) or hostnames.get(observation["value"])
            if target and target["domain_id"] != subject:
                add_relationship(relationships, observation, target["domain_id"])

    for finding in findings:
        subject = finding["subject_id"]
        if subject.startswith("tech-") and subject not in technologies:
            raise ProfileError(
                f"Unknown technology subject {subject}. Include a supported technology observation for this ID."
            )
        if subject in technologies and finding["finding_id"] not in technologies[subject]["finding_ids"]:
            technologies[subject]["finding_ids"].append(finding["finding_id"])

    return validate("inventory", {
        "schema_version": evidence["schema_version"], "client_id": client["client_id"],
        "run_id": evidence["run_id"], "domains": [domains[key] for key in sorted(domains)],
        "technologies": [technologies[key] for key in sorted(technologies)],
        "relationships": [relationships[key] for key in sorted(relationships)],
        "findings": findings,
        "coverage": [
            coverage.get(key, {
                "domain_id": key, "status": "not_scanned", "scanned_urls": [],
                "notes": "This domain has no coverage record in the imported evidence.",
            })
            for key in sorted(domains)
        ],
    })


def add_relationship(relationships, observation, target):
    source = observation["subject_id"]
    relationship_type, direct_method = JOURNEYS[observation["kind"]]
    relationship_id = stable_id("relationship", relationship_type, source, target)
    basis = "observed" if observation["method"] == direct_method else "inferred"
    confidence = observation["confidence"]
    relationship = relationships.setdefault(relationship_id, {
        "relationship_id": relationship_id, "source_id": source, "target_id": target,
        "relationship_type": relationship_type, "basis": basis, "confidence": confidence,
        "finding_ids": [],
    })
    if (basis == "observed", CONFIDENCE.index(confidence)) > (
        relationship["basis"] == "observed", CONFIDENCE.index(relationship["confidence"])
    ):
        relationship.update(basis=basis, confidence=confidence)
    relationship["finding_ids"].append(observation["finding_id"])
