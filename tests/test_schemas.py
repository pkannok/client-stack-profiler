import copy
from datetime import datetime
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ("client", "evidence", "inventory", "review", "snapshot")
SCHEMAS = (*ARTIFACTS, "annotations", "run-provenance")
VALID_SCENARIOS = ("shopify", "hospitality", "uncertain")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fixture(name):
    return read_json(ROOT / "tests" / "fixtures" / f"{name}.json")


FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def check_timestamp(value):
    if not isinstance(value, str):
        return True
    # The schema checks the timestamp syntax. Check the actual calendar date.
    parsed = datetime.fromisoformat(value.upper())
    return parsed.tzinfo is not None


@FORMATS.checks("uri", raises=ValueError)
def check_url(value):
    if not isinstance(value, str):
        return True
    # The only URI format used by these schemas is an absolute HTTP(S) URL.
    parsed = urlsplit(value)
    port = parsed.port
    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.hostname)
        and (port is None or port > 0)
    )


class SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = {
            name: read_json(ROOT / "schemas" / f"{name}.schema.json")
            for name in SCHEMAS
        }
        registry = Registry().with_resources(
            (schema["$id"], Resource.from_contents(schema))
            for schema in cls.schemas.values()
        )
        cls.validators = {
            name: Draft202012Validator(schema, registry=registry, format_checker=FORMATS)
            for name, schema in cls.schemas.items()
        }
        cls.scenarios = {name: fixture(name) for name in VALID_SCENARIOS}

    def assert_rejected(self, artifact, document, path, keyword):
        errors = list(self.validators[artifact].iter_errors(document))
        for error in errors:
            errors.extend(error.context)
        self.assertTrue(
            any(tuple(error.absolute_path) == path and error.validator == keyword for error in errors),
            [(tuple(error.absolute_path), error.validator, error.message) for error in errors],
        )

    def test_schemas_follow_draft_2020_12(self):
        for name, schema in self.schemas.items():
            with self.subTest(artifact=name):
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
                Draft202012Validator.check_schema(schema)

    def test_valid_fixtures(self):
        for scenario, documents in self.scenarios.items():
            expected = ARTIFACTS[:-1] if scenario == "uncertain" else ARTIFACTS
            self.assertEqual(set(documents), set(expected))
            for artifact, document in documents.items():
                with self.subTest(scenario=scenario, artifact=artifact):
                    self.validators[artifact].validate(document)

    def test_client_annotations_outlive_an_unmatched_scan(self):
        scenario = self.scenarios["shopify"]
        note = scenario["review"]["annotations"][0]
        annotations = {
            "schema_version": scenario["client"]["schema_version"],
            "client_id": scenario["client"]["client_id"],
            "annotations": [note],
        }
        self.validators["annotations"].validate(annotations)
        self.assertEqual(scenario["snapshot"]["review"]["annotations"][0], note)

        later_inventory = dict(
            scenario["inventory"], run_id="run-2026-12-01", technologies=[], findings=[]
        )
        self.validators["inventory"].validate(later_inventory)
        self.validators["annotations"].validate(annotations)
        self.assertEqual(annotations["annotations"][0]["subject_id"], "identifier-gtm")
        self.assert_rejected(
            "annotations", dict(annotations, run_id=later_inventory["run_id"]),
            (), "additionalProperties",
        )

    def test_synthetic_evidence_allows_unrecorded_timestamps(self):
        document = self.scenarios["uncertain"]["evidence"]
        self.assertIsNone(document["started_at"])
        self.assertTrue(any(observation["observed_at"] is None for observation in document["observations"]))
        self.validators["evidence"].validate(document)

    def test_document_can_be_approved_with_disclosed_technical_limits(self):
        snapshot = copy.deepcopy(self.scenarios["hospitality"]["snapshot"])
        tasks = snapshot["review"]["tasks"]
        self.assertTrue(any(task["status"] == "unable_to_verify" for task in tasks))
        self.validators["snapshot"].validate(snapshot)
        # This checks the contract shape. An approval workflow must re-sign changed tasks.
        tasks[0].update(status="issue_found", notes="The expected tag was missing.")
        self.validators["snapshot"].validate(snapshot)

    def test_snapshot_records_creation_and_signoff_separately(self):
        original = self.scenarios["shopify"]["snapshot"]
        approval = original["review"]["approval"]
        self.assertNotEqual(original["created_at"], approval["approved_at"])
        self.validators["snapshot"].validate(original)
        for field in ("status", "reviewer", "approved_at"):
            with self.subTest(missing_signoff_field=field):
                snapshot = copy.deepcopy(original)
                del snapshot["review"]["approval"][field]
                self.assert_rejected("snapshot", snapshot, ("review", "approval"), "required")

    def test_snapshot_rejects_redundant_fields(self):
        original = self.scenarios["shopify"]["snapshot"]
        for path, field, value, keyword in (
            ((), "approved_at", original["review"]["approval"]["approved_at"], "additionalProperties"),
            ((), "approved_by", original["review"]["approval"]["reviewer"], "additionalProperties"),
            ((), "annotations", original["review"]["annotations"], "additionalProperties"),
            (("inventory",), "client_id", original["client_id"], "unevaluatedProperties"),
            (("review",), "run_id", original["run_id"], "additionalProperties"),
            (("review",), "evidence_digest", original["source_digests"]["evidence"], "additionalProperties"),
            (("review", "approval"), "review_digest", original["source_digests"]["review"], "unevaluatedProperties"),
        ):
            with self.subTest(path=path, field=field):
                snapshot = copy.deepcopy(original)
                container = snapshot
                for key in path:
                    container = container[key]
                container[field] = value
                self.assert_rejected("snapshot", snapshot, path, keyword)

    def test_snapshot_preserves_inventory_requirements_and_review_gate(self):
        original = self.scenarios["hospitality"]["snapshot"]
        snapshot = copy.deepcopy(original)
        del snapshot["inventory"]["findings"]
        self.assert_rejected("snapshot", snapshot, ("inventory",), "required")
        snapshot = copy.deepcopy(original)
        snapshot["review"]["tasks"] = [self.scenarios["uncertain"]["review"]["tasks"][0]]
        self.assert_rejected("snapshot", snapshot, ("review", "tasks", 0, "status"), "not")

    def test_invalid_fixtures(self):
        expectations = {
            "client": (("domains", 0, "hostname"), "pattern"),
            "evidence": (("observations", 0, "confidence"), "enum"),
            "inventory": (("technologies", 0, "domain_ids", 0), "pattern"),
            "review": (("tasks", 0, "status"), "enum"),
            "snapshot": (("review", "approval", "status"), "const"),
        }
        documents = fixture("invalid")
        self.assertEqual(set(documents), set(ARTIFACTS))
        for artifact, (path, keyword) in expectations.items():
            with self.subTest(artifact=artifact):
                self.assert_rejected(artifact, documents[artifact], path, keyword)

    def test_required_fields_and_version(self):
        for artifact, original in self.scenarios["shopify"].items():
            for field in self.schemas[artifact]["required"]:
                with self.subTest(artifact=artifact, field=field):
                    document = {key: value for key, value in original.items() if key != field}
                    self.assert_rejected(artifact, document, (), "required")
            with self.subTest(artifact=artifact, version="unsupported"):
                document = dict(original, schema_version="1.0.0")
                self.assert_rejected(artifact, document, ("schema_version",), "const")

    def test_invalid_timestamps(self):
        for timestamp, keyword in (
            ("2026-11-30T16:00:00", "pattern"),
            ("2026-02-30T16:00:00Z", "format"),
            ("2026-11-30T16:00:00+01:60", "pattern"),
        ):
            with self.subTest(timestamp=timestamp):
                document = dict(self.scenarios["shopify"]["evidence"], started_at=timestamp)
                self.assert_rejected("evidence", document, ("started_at",), keyword)
        original = self.scenarios["shopify"]["evidence"]
        self.validators["evidence"].validate(
            dict(original, started_at="2026-11-30T09:00:00.123-07:00")
        )

    def test_representative_urls_are_absolute_http_urls(self):
        original = self.scenarios["shopify"]["client"]
        for url in ("/products", "https://shop.alpine-goods.example/%zz"):
            with self.subTest(url=url):
                document = copy.deepcopy(original)
                document["domains"][0]["representative_urls"] = [url]
                path = ("domains", 0, "representative_urls", 0)
                self.assert_rejected("client", document, path, "pattern")

    def test_completed_tasks_need_reviewer_timestamp_and_limitation_notes(self):
        original = self.scenarios["hospitality"]["review"]
        for index, key in ((0, "reviewer"), (0, "reviewed_at"), (2, "notes")):
            with self.subTest(field=key):
                document = copy.deepcopy(original)
                document["tasks"][index][key] = None
                self.assert_rejected("review", document, ("tasks", index, key), "type")
        document = copy.deepcopy(original)
        document["tasks"][0]["status"] = "issue_found"
        document["tasks"][0]["notes"] = "  "
        self.assert_rejected("review", document, ("tasks", 0, "notes"), "pattern")

    def test_approval_requires_sign_off_and_dispositioned_tasks(self):
        original = self.scenarios["hospitality"]["review"]
        for key in ("reviewer", "approved_at", "inventory_digest", "review_digest"):
            with self.subTest(field=key):
                document = copy.deepcopy(original)
                del document["approval"][key]
                self.assert_rejected("review", document, ("approval",), "required")
        document = dict(original, tasks=self.scenarios["uncertain"]["review"]["tasks"])
        self.assert_rejected("review", document, ("tasks", 0, "status"), "not")

    def test_provenance_and_references_have_expected_shapes(self):
        evidence = copy.deepcopy(self.scenarios["shopify"]["evidence"])
        evidence["observations"][0]["evidence"] = []
        self.assert_rejected("evidence", evidence, ("observations", 0, "evidence"), "minItems")
        evidence = copy.deepcopy(self.scenarios["shopify"]["evidence"])
        del evidence["observations"][0]["evidence"][0]["signal"]
        self.assert_rejected("evidence", evidence, ("observations", 0, "evidence", 0), "required")

        inventory = copy.deepcopy(self.scenarios["shopify"]["inventory"])
        inventory["findings"][0]["evidence"] = ["domain-store"]
        self.assert_rejected("inventory", inventory, ("findings", 0, "evidence", 0), "pattern")
        inventory["findings"][0]["evidence"] = ["evidence-missing"]
        # Syntactically valid IDs can still point to missing records in another artifact.
        self.validators["inventory"].validate(inventory)

    def test_closed_objects_and_incomplete_coverage(self):
        evidence = copy.deepcopy(self.scenarios["uncertain"]["evidence"])
        evidence["coverage"][1]["raw_output"] = {}
        self.assert_rejected("evidence", evidence, ("coverage", 1), "additionalProperties")
        del evidence["coverage"][1]["notes"]
        self.assert_rejected("evidence", evidence, ("coverage", 1), "required")


if __name__ == "__main__":
    unittest.main()
