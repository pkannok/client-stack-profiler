from contextlib import redirect_stderr, redirect_stdout
import copy
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml

from martech_profile.cli import main
from martech_profile.report import mermaid
from martech_profile.storage import digest, validate
from martech_profile.workflow import write_file


FIXTURES = Path(__file__).with_name("fixtures")
TASK_TIME = "2026-11-30T17:00:00Z"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def setup_scenario(self, name):
        bundle = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
        self.client_id = bundle["client"]["client_id"]
        self.run_id = bundle["evidence"]["run_id"]
        self.client_dir = self.root / "clients" / self.client_id
        self.client_dir.mkdir(parents=True)
        self.run_dir = self.client_dir / "runs" / self.run_id
        self.input = self.root / "evidence-input.json"
        self.save_json(self.input, bundle["evidence"])
        self.save_yaml(self.client_dir / "client.yaml", bundle["client"])
        return bundle

    @staticmethod
    def save_json(path, document):
        path.write_text(json.dumps(document), encoding="utf-8")

    @staticmethod
    def save_yaml(path, document):
        path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    def cli(self, command, *args, code=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = main(["--project-root", str(self.root), "--json", command, self.client_id, *args])
        self.assertEqual(result, code, output.getvalue())
        return json.loads(output.getvalue())

    def scan(self):
        return self.cli("scan", "--input", self.input.name)

    def review(self, *options, code=0):
        return self.cli("review", "--run-id", self.run_id, *options, code=code)

    def approve(self, code=0):
        return self.cli("approve", "--run-id", self.run_id, "--reviewer", "Casey Rivera", code=code)

    def inventory(self):
        return json.loads((self.run_dir / "inventory.json").read_text(encoding="utf-8"))

    def read_review(self):
        return yaml.safe_load((self.run_dir / "review.yaml").read_text(encoding="utf-8"))

    def finish_tasks(self):
        review = self.read_review()
        for task in review["tasks"]:
            status = "unable_to_verify" if task["rule_id"] == "cross_domain_measurement" else "confirmed"
            task.update(
                status=status, reviewer="Casey Rivera", reviewed_at=TASK_TIME,
                notes="The booking vendor did not provide analytics access." if status == "unable_to_verify" else None,
            )
        self.save_yaml(self.run_dir / "review.yaml", review)
        return review

    def durable_notes(self, notes):
        self.save_yaml(self.client_dir / "annotations.yaml", {
            "schema_version": "0.1.0", "client_id": self.client_id, "annotations": notes,
        })

    def assert_not_ready(self, message):
        self.assertIn(message, self.review("--check", code=4)["error"])
        self.assertIn(message, self.approve(code=4)["error"])

    def test_valid_import_preserves_identifiers_priors_and_stable_ids(self):
        self.setup_scenario("shopify")
        source = self.scan()
        self.assertEqual(json.loads(Path(source["evidence"]).read_text(encoding="utf-8"))["run_id"], self.run_id)
        original = self.inventory()
        identifiers = {item["value"] for tech in original["technologies"] for item in tech["identifiers"]}
        self.assertEqual(identifiers, {"GTM-EXAMP1", "G-EXAMPL123"})
        self.cli("scan", "--input", self.input.name, code=6)
        self.cli("scan", "--input", self.input.name, "--run-id", "run-second")
        second = json.loads((self.run_dir.parent / "run-second" / "inventory.json").read_text(encoding="utf-8"))
        self.assertEqual(dict(second, run_id=self.run_id), original)
        self.assertEqual(self.inventory(), original)

    def test_invalid_evidence_and_missing_client_leave_no_run(self):
        bundle = self.setup_scenario("shopify")
        invalid = dict(bundle["evidence"], schema_version="unknown")
        self.save_json(self.input, invalid)
        self.cli("scan", "--input", self.input.name, code=3)
        self.assertFalse(self.run_dir.exists())
        (self.client_dir / "client.yaml").unlink()
        result = self.cli("scan", "--input", self.input.name, code=5)
        self.assertIn("client.yaml", result["error"])
        self.assertFalse(self.run_dir.exists())

    def test_relationship_uses_explicit_observation_and_source(self):
        bundle = self.setup_scenario("hospitality")
        self.scan()
        inventory = self.inventory()
        edges = {(edge["source_id"], edge["target_id"]): edge for edge in inventory["relationships"]}
        direct = edges[("domain-main", "domain-booking")]
        self.assertEqual(direct["basis"], "observed")
        self.assertEqual(direct["finding_ids"], ["finding-booking-link"])
        finding = next(item for item in inventory["findings"] if item["finding_id"] == direct["finding_ids"][0])
        raw = next(item for item in bundle["evidence"]["observations"] if item["finding_id"] == finding["finding_id"])
        self.assertEqual(finding["evidence"], [raw["evidence"][0]["evidence_id"]])
        self.assertEqual(edges[("domain-offers", "domain-main")]["basis"], "inferred")
        self.assertEqual({item["relationship_type"] for item in edges.values()}, {"navigates_to"})
        self.review()
        rules = {item["rule_id"] for item in self.read_review()["tasks"]}
        self.assertTrue({"confidence_review", "cross_domain_measurement", "incomplete_coverage"} <= rules)

    def test_unknown_and_low_confidence_and_consent_trigger_review(self):
        self.setup_scenario("uncertain")
        self.scan()
        self.review()
        findings = self.inventory()["findings"]
        self.assertEqual({item["confidence"] for item in findings}, {"unknown", "low"})
        self.assertIsNone(next(item for item in findings if item["kind"] == "consent_mode")["observed_at"])
        tasks = self.read_review()["tasks"]
        self.assertEqual(sum(task["rule_id"] == "confidence_review" for task in tasks), 2)
        self.assertEqual({item["rule_id"] for item in tasks}, {"confidence_review", "consent_management", "incomplete_coverage"})
        self.review("--check", code=4)

    def test_platform_category_comes_from_observation_kind(self):
        bundle = self.setup_scenario("hospitality")
        finding = next(item for item in bundle["evidence"]["observations"] if item["kind"] == "booking_platform")
        finding["value"] = "New Synthetic Booking Product"
        self.save_json(self.input, bundle["evidence"])
        self.scan()
        self.assertEqual(
            [(item["name"], item["category"]) for item in self.inventory()["technologies"]],
            [("New Synthetic Booking Product", "booking")],
        )

    def test_unchanged_review_preserves_edits_and_stable_annotations(self):
        bundle = self.setup_scenario("hospitality")
        annotations = {
            "schema_version": "0.1.0", "client_id": self.client_id,
            "annotations": bundle["review"]["annotations"],
        }
        annotations_path = self.client_dir / "annotations.yaml"
        self.save_yaml(annotations_path, annotations)
        source = annotations_path.read_bytes()
        self.scan()
        self.review()
        review = self.finish_tasks()
        review["annotation_state"]["override_ids"] = [review["annotations"][0]["annotation_id"]]
        review["annotations"][0]["text"] = "Analyst clarified the booking notes."
        self.save_yaml(self.run_dir / "review.yaml", review)
        self.review()
        self.review("--check")
        self.assertEqual(self.read_review(), review)
        self.assertEqual(annotations_path.read_bytes(), source)
        review["tasks"][0]["status"] = "invalid"
        self.save_yaml(self.run_dir / "review.yaml", review)
        self.review(code=3)

    def test_draft_includes_inline_notes_and_unverified_findings_deterministically(self):
        bundle = self.setup_scenario("hospitality")
        self.scan()
        self.review()
        review = self.read_review()
        review["annotations"] = bundle["review"]["annotations"]
        self.save_yaml(self.run_dir / "review.yaml", review)
        result = self.cli("generate", "--run-id", self.run_id)
        path = Path(result["draft"])
        first = path.read_text(encoding="utf-8")
        self.assertIn("**Draft profile — unapproved**", first)
        self.assertIn("**Unverified (medium confidence):**", first)
        self.assertIn("**Outstanding:**", first)
        self.assertRegex(first, r"(?s)### reserve\.tidebook\.example.*?\*\*Ownership:\*\*")
        self.assertIn("flowchart LR", first)
        self.assertIn('-.->|"navigates to (inferred)"|', first)
        self.cli("generate", "--run-id", self.run_id)
        self.assertEqual(path.read_text(encoding="utf-8"), first)

    def test_mermaid_only_emits_supported_explicit_edges(self):
        bundle = self.setup_scenario("shopify")
        inventory = bundle["inventory"]
        source = inventory["domains"][0]["domain_id"]
        target = inventory["technologies"][0]["technology_id"]
        supported = ("navigates_to", "redirects_to", "integrates_with", "shares_measurement", "shares_consent_platform", "managed_by")
        self.assertNotIn("-->", mermaid(inventory))
        for relationship_type in supported:
            with self.subTest(relationship_type=relationship_type):
                sample = dict(inventory, relationships=[{
                    "relationship_id": "relationship-test", "source_id": source, "target_id": target,
                    "relationship_type": relationship_type, "confidence": "high", "basis": "observed",
                    "finding_ids": ["finding-shopify"],
                }])
                validate("inventory", sample)
                diagram = mermaid(sample)
                edges = [line for line in diagram.splitlines() if "-->" in line]
                self.assertEqual(len(edges), 1)
                name = re.escape(relationship_type.replace("_", " "))
                self.assertRegex(edges[0], rf'^    node\d+ -->\|"{name} \(observed\)"\| node\d+$')

    @unittest.skipUnless(os.environ.get("MARTECH_MERMAID_DIR"), "optional Mermaid parser is not configured")
    def test_generated_hospitality_diagram_parses(self):
        self.setup_scenario("hospitality")
        self.scan()
        result = self.cli("generate", "--run-id", self.run_id)
        markdown = Path(result["draft"]).read_text(encoding="utf-8")
        diagram = markdown.split("```mermaid\n", 1)[1].split("```", 1)[0]
        script = """
import { JSDOM } from "jsdom";
import { readFileSync } from "node:fs";
const { window } = new JSDOM("");
globalThis.window = window;
globalThis.document = window.document;
const { default: mermaid } = await import("mermaid");
const parsed = await mermaid.parse(readFileSync(0, "utf8"));
if (!parsed.diagramType.startsWith("flowchart")) process.exitCode = 1;
"""
        parsed = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=os.environ["MARTECH_MERMAID_DIR"], input=diagram, capture_output=True,
            encoding="utf-8", timeout=20,
        )
        self.assertEqual(parsed.returncode, 0, parsed.stderr)

    def test_stale_evidence_and_material_inventory_block_approval(self):
        self.setup_scenario("hospitality")
        self.scan()
        self.review()
        self.finish_tasks()
        latest = self.client_dir / "latest.md"
        latest.write_text("Previous approval", encoding="utf-8")
        for name, field in (("inventory", "name"), ("evidence", "scanner_version")):
            with self.subTest(name=name):
                path = self.run_dir / f"{name}.json"
                original = path.read_bytes()
                modified = json.loads(original)
                if name == "inventory":
                    modified["technologies"][0][field] = "Different product"
                else:
                    modified[field] = "different-version"
                self.save_json(path, modified)
                self.assertIn("stale", self.approve(code=4)["error"])
                self.assertEqual(latest.read_text(encoding="utf-8"), "Previous approval")
                self.assertFalse((self.client_dir / "snapshots").exists())
                path.write_bytes(original)

    def test_changed_archived_client_config_cannot_be_rebound(self):
        self.setup_scenario("hospitality")
        self.scan()
        self.review()
        self.finish_tasks()
        config = self.run_dir / "client.yaml"
        original = config.read_bytes()
        review = (self.run_dir / "review.yaml").read_bytes()
        latest = self.client_dir / "latest.md"
        latest.write_text("Previous approval", encoding="utf-8")
        for field in ("name", "domain role"):
            with self.subTest(field=field):
                changed = yaml.safe_load(original)
                if field == "name":
                    changed["name"] = "Changed after review"
                else:
                    changed["domains"][0]["role"] = "checkout"
                self.save_yaml(config, changed)
                self.assert_not_ready("client changed")
                self.assertIn("client changed", self.review(code=4)["error"])
                self.assertEqual((self.run_dir / "review.yaml").read_bytes(), review)
                self.assertEqual(latest.read_text(encoding="utf-8"), "Previous approval")
                config.write_bytes(original)
        self.review("--check")
        self.approve()

    def test_durable_annotation_updates_and_deletions_require_reconciliation(self):
        bundle = self.setup_scenario("hospitality")
        original = bundle["review"]["annotations"][0]
        self.durable_notes([original])
        self.scan()
        self.review()
        review = self.finish_tasks()
        run_note = dict(original, annotation_id="annotation-run-only", text="Run context")
        review["annotations"].append(run_note)
        self.save_yaml(self.run_dir / "review.yaml", review)
        changed = dict(original, text="Updated ownership")
        self.durable_notes([changed])
        self.assert_not_ready("annotations are stale")
        self.review()
        self.assertEqual({item["text"] for item in self.read_review()["annotations"]}, {"Updated ownership", "Run context"})
        self.review("--check")
        before = (self.run_dir / "review.yaml").read_bytes()
        self.review()
        self.assertEqual((self.run_dir / "review.yaml").read_bytes(), before)

        self.cli("scan", "--input", self.input.name, "--run-id", "run-second")
        result = self.cli("review", "--run-id", "run-second")
        self.assertEqual(yaml.safe_load(Path(result["review"]).read_bytes())["annotations"], [changed])
        self.durable_notes([])
        self.assert_not_ready("annotations are stale")
        self.review()
        self.assertEqual(self.read_review()["annotations"], [run_note])
        self.review("--check")

    def test_explicit_override_stays_local_and_requires_a_current_target(self):
        bundle = self.setup_scenario("hospitality")
        original = bundle["review"]["annotations"][0]
        self.durable_notes([original])
        self.scan()
        self.review()
        review = self.finish_tasks()
        local = dict(original, text="Specific to this run")
        review["annotations"] = [local]
        review["annotation_state"]["override_ids"] = [local["annotation_id"]]
        self.save_yaml(self.run_dir / "review.yaml", review)
        self.review("--check")
        self.durable_notes([dict(original, text="New client default")])
        self.assert_not_ready("annotations are stale")
        self.review()
        self.assertEqual(self.read_review()["annotations"], [local])
        self.review("--check")
        self.durable_notes([])
        self.assert_not_ready("requires a current durable note")

    def test_readiness_rejects_conflicting_annotations_and_missing_tasks_consistently(self):
        bundle = self.setup_scenario("hospitality")
        self.scan()
        self.review()
        review = self.finish_tasks()
        note = bundle["review"]["annotations"][0]
        collision = dict(review, annotations=[dict(note, text="A run-only note with the same ID")])
        self.durable_notes([note])
        self.save_yaml(self.run_dir / "review.yaml", collision)
        self.assert_not_ready("Annotation conflict")
        self.durable_notes([])
        self.save_yaml(self.run_dir / "review.yaml", dict(review, tasks=review["tasks"][:-1]))
        self.assert_not_ready("checklist does not match")

    def test_external_booking_requires_review_without_a_navigation_edge(self):
        self.setup_scenario("hospitality")
        self.input.write_bytes((FIXTURES / "external-booking-evidence.json").read_bytes())
        self.scan()
        self.review()
        self.assertEqual(self.inventory()["relationships"], [])
        self.assertEqual([task["rule_id"] for task in self.read_review()["tasks"]], ["external_journey_tracking"])
        self.assert_not_ready("review is incomplete")

    def test_saved_inventory_remains_authoritative_after_normalizer_changes(self):
        self.setup_scenario("hospitality")
        self.scan()
        inventory = self.run_dir / "inventory.json"
        original = inventory.read_bytes()
        manifest = validate("run-provenance", json.loads((self.run_dir / "provenance.json").read_bytes()))
        with patch("martech_profile.workflow.normalize", return_value={}) as new_normalizer:
            self.review()
            self.finish_tasks()
            self.review("--check")
            self.cli("generate", "--run-id", self.run_id)
            snapshot = json.loads(Path(self.approve()["snapshot"]).read_bytes())
            new_normalizer.assert_not_called()
        self.assertEqual(inventory.read_bytes(), original)
        self.assertEqual(self.read_review()["normalizer_version"], manifest["normalizer_version"])
        self.assertEqual(snapshot["source_digests"]["client"], manifest["source_digests"]["client"])

    def test_legacy_review_needs_explicit_refresh_and_reverification(self):
        self.setup_scenario("hospitality")
        self.scan()
        self.review()
        review = self.finish_tasks()
        (self.run_dir / "provenance.json").unlink()
        for key in ("client_digest", "normalizer_version", "annotation_state"):
            del review[key]
        self.save_yaml(self.run_dir / "review.yaml", review)
        self.assert_not_ready("Legacy review")
        result = self.review()
        self.assertIn("Reverify", result["notice"])
        self.assertEqual(result["pending_tasks"], len(review["tasks"]))
        self.assertEqual(self.read_review()["normalizer_version"], "legacy-unknown")

    def test_invalid_legacy_inventory_references_fail_cleanly(self):
        self.setup_scenario("hospitality")
        self.scan()
        (self.run_dir / "provenance.json").unlink()
        inventory = self.inventory()
        inventory["relationships"][0]["target_id"] = "domain-missing"
        self.save_json(self.run_dir / "inventory.json", inventory)
        self.assertIn("Invalid saved inventory references", self.review(code=3)["error"])

    def test_approval_checks_tasks_and_publishes_one_immutable_snapshot(self):
        self.setup_scenario("hospitality")
        self.scan()
        self.review()
        latest = self.client_dir / "latest.md"
        latest.write_text("Previous approval", encoding="utf-8")
        self.approve(code=4)
        self.assertEqual(latest.read_text(encoding="utf-8"), "Previous approval")
        review = self.finish_tasks()
        missing = dict(review, tasks=review["tasks"][:-1])
        self.save_yaml(self.run_dir / "review.yaml", missing)
        self.approve(code=4)
        bad_notes = copy.deepcopy(review)
        next(task for task in bad_notes["tasks"] if task["status"] == "unable_to_verify")["notes"] = None
        self.save_yaml(self.run_dir / "review.yaml", bad_notes)
        self.approve(code=3)
        self.assertEqual(latest.read_text(encoding="utf-8"), "Previous approval")
        self.save_yaml(self.run_dir / "review.yaml", review)
        result = self.approve()
        snapshot_path = Path(result["snapshot"])
        saved = snapshot_path.read_bytes()
        snapshot = validate("snapshot", json.loads(saved))
        self.assertEqual(set(snapshot["review"]), {"approval", "annotations", "tasks"})
        self.assertEqual(snapshot["review"]["tasks"], review["tasks"])
        self.assertEqual(snapshot["review"]["approval"]["reviewer"], "Casey Rivera")
        self.assertTrue({"annotations", "approved_at", "approved_by"}.isdisjoint(snapshot))
        self.assertEqual(snapshot["source_digests"]["review"], digest({key: value for key, value in review.items() if key != "approval"}))
        report = Path(result["report"]).read_bytes()
        self.assertEqual(latest.read_bytes(), report)
        self.assertIn(b"Unable to verify", report)
        self.assertIn(b"External tracking configuration", report)
        self.assertEqual(report.count(b"Tidebook"), 1)
        self.assertNotIn(b"Coverage for reserve.tidebook.example is partial", report)
        self.approve(code=6)
        self.assertEqual(snapshot_path.read_bytes(), saved)
        self.assertEqual(latest.read_bytes(), report)

    def test_publication_error_keeps_latest_and_allows_retry(self):
        self.setup_scenario("shopify")
        self.scan()
        self.review()
        latest = self.client_dir / "latest.md"
        latest.write_text("Previous approval", encoding="utf-8")

        def fail_latest(path, content, **kwargs):
            if path == latest:
                raise OSError("simulated publication error")
            write_file(path, content, **kwargs)

        with patch("martech_profile.workflow.write_file", side_effect=fail_latest):
            self.approve(code=1)
        self.assertEqual(latest.read_text(encoding="utf-8"), "Previous approval")
        self.assertEqual(list((self.client_dir / "snapshots").glob("*.json")), [])
        self.assertEqual(list((self.client_dir / "reports").glob("*.md")), [])
        self.approve()
