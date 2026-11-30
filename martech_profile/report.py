"""Deterministic Markdown and Mermaid for the reviewed documentation."""

from collections import defaultdict
from html import escape
from pathlib import Path
import re
from string import Template

from . import __version__


TEMPLATE = Template(Path(__file__).with_name("profile.md.tmpl").read_text(encoding="utf-8"))


def plain(value):
    line = " ".join(str(value).split())
    return re.sub(r"([\\`*_{}\[\]#!|~])", r"\\\1", escape(line, quote=False))


def label(value):
    return plain(value.replace("_", " "))


def mermaid(inventory):
    edges = sorted(inventory["relationships"], key=lambda item: item["relationship_id"])
    connected = {item[key] for item in edges for key in ("source_id", "target_id")}
    labels = {domain["domain_id"]: domain["hostname"] for domain in inventory["domains"]}
    labels.update({
        tech["technology_id"]: tech["name"] for tech in inventory["technologies"]
        if tech["technology_id"] in connected
    })
    nodes = {key: f"node{index}" for index, key in enumerate(sorted(labels), 1)}
    lines = ["```mermaid", "flowchart LR"]
    for key, node in nodes.items():
        # Restrict label punctuation so input cannot add Mermaid syntax.
        safe = re.sub(r"[^\w .:/()+-]", " ", labels[key])
        lines.append(f'    {node}["{safe}"]')
    for edge in edges:
        caption = f"{edge['relationship_type'].replace('_', ' ')} ({edge['basis']})"
        arrow = "-.->" if edge["basis"] == "inferred" else "-->"
        lines.append(f'    {nodes[edge["source_id"]]} {arrow}|"{caption}"| {nodes[edge["target_id"]]}')
    return "\n".join([*lines, "```"])


def render_profile(client, inventory, evidence, review, snapshot=None):
    annotations = defaultdict(list)
    for note in sorted(review["annotations"], key=lambda item: item["annotation_id"]):
        annotations[note["subject_id"]].append(note)

    def notes(subject, indent=""):
        return [
            f"{indent}- **{label(item['annotation_type']).capitalize()}:** {plain(item['text'])}"
            for item in annotations.pop(subject, [])
        ]

    tasks = review["tasks"]
    confidence_tasks = {
        subject: item
        for item in tasks if item["rule_id"] == "confidence_review"
        for subject in item["subject_ids"] if subject.startswith("finding-")
    }
    coverage_tasks = {
        item["subject_ids"][0]: item for item in tasks if item["rule_id"] == "incomplete_coverage"
    }
    external_tasks = {
        item["subject_ids"][0]: item for item in tasks if item["rule_id"] == "external_journey_tracking"
    }
    task_labels = {
        "pending": "Outstanding", "confirmed": "Verified", "issue_found": "Issue found",
        "not_applicable": "Not applicable", "unable_to_verify": "Unable to verify",
    }
    findings = {finding["finding_id"]: finding for finding in inventory["findings"]}
    represented = set()
    inline_tasks = set()

    def task_lines(item, description, indent=""):
        inline_tasks.add(item["task_id"])
        status = task_labels[item["status"]]
        detail = f" — {plain(item['notes'])}" if item["notes"] else ""
        return [f"{indent}- **{status}:** {description}{detail}", *notes(item["task_id"], indent + "  ")]

    def finding_line(finding, indent="", summarize=False):
        key = finding["finding_id"]
        represented.add(key)
        task = confidence_tasks.get(key)
        confidence = finding["confidence"]
        if confidence == "high":
            return [] if summarize else [f"{indent}- {finding_text(finding)} — observed", *notes(key, indent + "  ")]
        outcome = task_labels[task["status"]] if task and task["status"] != "pending" else "Unverified"
        description = label(finding["kind"]) if summarize else finding_text(finding)
        detail = ""
        attached = []
        if task:
            inline_tasks.add(task["task_id"])
            if task["notes"]:
                detail = f" — {plain(task['notes'])}"
            elif task["status"] == "pending":
                detail = " — review pending"
            attached = notes(task["task_id"], indent + "  ")
        return [
            f"{indent}- **{outcome} ({confidence} confidence):** {description}{detail}",
            *attached, *notes(key, indent + "  "),
        ]

    approval = review["approval"]
    if snapshot:
        metadata = (
            f"**Approved profile** · {plain(approval['reviewer'])} · {plain(approval['approved_at'])}\n\n"
            f"Snapshot: {plain(snapshot['snapshot_id'])} · Created: {plain(snapshot['created_at'])} · Profiler {__version__}"
        )
    else:
        metadata = "**Draft profile — unapproved**"
    metadata += f"\n\nRun: {plain(inventory['run_id'])} · Scan completed: {plain(evidence['completed_at'])}"

    domains = inventory["domains"]
    technologies = inventory["technologies"]
    external = sum(item["ownership"] == "third_party" for item in domains)
    architecture = (
        f"**Architecture:** {count(len(domains), 'domain')}, "
        f"{count(len(technologies), 'technology instance')}."
    )
    if external:
        architecture += f" {count(external, 'domain')} operated by third parties."
    client_notes = [
        *notes(client["client_id"]),
        *notes(client["business_id"]),
        *notes(client["parent_client_id"]),
    ]
    if client_notes:
        architecture += "\n\n" + "\n".join(client_notes)

    sections = ["## Architecture diagram\n\n" + mermaid(inventory)]
    relationship_notes = []
    hostnames = {domain["domain_id"]: domain["hostname"] for domain in domains}
    names = hostnames | {tech["technology_id"]: tech["name"] for tech in technologies}
    for relationship in inventory["relationships"]:
        relation_notes = notes(relationship["relationship_id"], "  ")
        if relation_notes:
            endpoints = " → ".join(plain(names[relationship[key]]) for key in ("source_id", "target_id"))
            relationship_notes.extend([f"- **{endpoints}**", *relation_notes])
        if relationship["confidence"] == "high":
            for finding_id in relationship["finding_ids"]:
                if findings[finding_id]["confidence"] == "high" and finding_id not in annotations:
                    represented.add(finding_id)
    if relationship_notes:
        sections[0] += "\n\n" + "\n".join(relationship_notes)

    by_subject = defaultdict(list)
    for finding in inventory["findings"]:
        by_subject[finding["subject_id"]].append(finding)
    coverage = {item["domain_id"]: item for item in inventory["coverage"]}
    domain_section = ["## Domains and technologies"]
    for domain in domains:
        key = domain["domain_id"]
        heading = f"### {plain(domain['hostname'])} · {label(domain['role'])}"
        lines = notes(key)
        item = coverage[key]
        if item["status"] != "scanned":
            lines.append(f"- **Coverage {label(item['status'])}:** {plain(item['notes'])}")
            if key in coverage_tasks:
                lines.extend(task_lines(coverage_tasks[key], "Coverage verification", "  "))
        for tech in technologies:
            if key not in tech["domain_ids"]:
                continue
            identifiers = ", ".join(plain(identifier["value"]) for identifier in tech["identifiers"])
            suffix = f" ({identifiers})" if identifiers else ""
            lines.append(f"- **{plain(tech['name'])}**{suffix}")
            lines.extend(notes(tech["technology_id"], "  "))
            for identifier in tech["identifiers"]:
                lines.extend(notes(identifier["identifier_id"], "  "))
            tracking = external_tasks.get(tech["technology_id"])
            if tracking and tracking["task_id"] not in inline_tasks:
                lines.extend(task_lines(tracking, "External tracking configuration", "  "))
            for finding_id in tech["finding_ids"]:
                if finding_id in represented:
                    continue
                finding = findings[finding_id]
                shown = [tech["name"], *(identifier["value"] for identifier in tech["identifiers"])]
                lines.extend(finding_line(
                    finding, "  ", summarize=finding["value"] in shown and finding_id not in annotations
                ))
        for finding in by_subject[key]:
            if finding["finding_id"] not in represented:
                lines.extend(finding_line(finding))
        if not lines:
            lines.append("- No technologies documented in this run.")
        domain_section.append(heading + "\n\n" + "\n".join(lines))
    sections.append("\n\n".join(domain_section))

    remaining_tasks = [item for item in tasks if item["task_id"] not in inline_tasks]
    if remaining_tasks:
        lines = []
        for item in remaining_tasks:
            subjects = list(dict.fromkeys(names[key] for key in item["subject_ids"] if key in names))
            context = f" ({', '.join(plain(name) for name in subjects)})" if subjects else ""
            lines.extend(task_lines(item, plain(item["reason"]) + context))
        sections.append("## Review and limitations\n\n" + "\n".join(lines))

    if annotations:
        lines = []
        for subject in sorted(annotations):
            lines.extend([f"- **{plain(subject)}**", *notes(subject, "  ")])
        sections.append("## Notes awaiting entity reconciliation\n\n" + "\n".join(lines))
    return TEMPLATE.substitute(
        title=plain(client["name"]), metadata=metadata,
        architecture=architecture, sections="\n\n".join(sections),
    )


def count(number, singular):
    ending = "" if number == 1 else "s"
    return f"{number} {singular}{ending}"


def finding_text(finding):
    value = finding["value"]
    if value is None:
        value = "unknown"
    elif isinstance(value, bool):
        value = str(value).lower()
    return f"{label(finding['kind'])}: {plain(value)}"
