"""Schema validation, safe file parsing, and publishing primitives."""

from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
import yaml


class ProfileError(Exception):
    def __init__(self, message, code=3):
        super().__init__(message)
        self.code = code


FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def timestamp_valid(value):
    if not isinstance(value, str):
        return True
    return datetime.fromisoformat(value.upper().replace("Z", "+00:00")).tzinfo is not None


@FORMATS.checks("uri", raises=ValueError)
def url_valid(value):
    if not isinstance(value, str):
        return True
    parsed = urlsplit(value)
    port = parsed.port
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and port != 0


@lru_cache
def validators():
    folder = Path(__file__).with_name("contracts")
    if not folder.is_dir():
        folder = Path(__file__).resolve().parents[1] / "schemas"
    schemas = {
        path.name.split(".")[0]: json.loads(path.read_text(encoding="utf-8"))
        for path in folder.glob("*.schema.json")
    }
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return {
        name: Draft202012Validator(schema, registry=registry, format_checker=FORMATS)
        for name, schema in schemas.items()
    }


def validate(name, document):
    error = next(validators()[name].iter_errors(document), None)
    if error:
        location = ".".join(str(part) for part in error.absolute_path) or "root"
        raise ProfileError(f"{name}: invalid {location} ({error.validator})")
    return document


def check_slug(value, label):
    if len(value) > 128 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value):
        raise ProfileError(f"Invalid {label}: use a lowercase slug.", 2)
    if re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", value):
        raise ProfileError(f"Invalid {label}: reserved filename.", 2)
    return value


def unique_mapping(pairs):
    result = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise ValueError("expected unique string keys")
        result[key] = value
    return result


class DocumentLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return unique_mapping(self.construct_pairs(node, deep=deep))


# Keep ISO timestamps as strings, as required by the JSON Schemas.
DocumentLoader.yaml_implicit_resolvers = {
    char: [(tag, pattern) for tag, pattern in rules if tag != "tag:yaml.org,2002:timestamp"]
    for char, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def read_document(path, schema):
    try:
        source = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".json":
            data = json.loads(source, object_pairs_hook=unique_mapping)
        else:
            data = yaml.load(source, Loader=DocumentLoader)
        # Reject non-JSON data such as YAML sets, recursive aliases and non-finite numbers.
        json.dumps(data, allow_nan=False, sort_keys=True)
    except FileNotFoundError as exc:
        raise ProfileError(f"Required file missing: {path}", 5) from exc
    except (ValueError, TypeError, yaml.YAMLError, RecursionError) as exc:
        raise ProfileError(f"Could not read {schema} as a JSON-compatible document: {path}") from exc
    return validate(schema, data)


def digest(document):
    canonical = json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def json_text(document):
    return json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def write_yaml(path, document, *, exclusive=False):
    write_file(path, yaml.safe_dump(document, sort_keys=False, allow_unicode=True), exclusive=exclusive)


def write_file(path, content, *, exclusive=False):
    """Publish complete contents. Exclusive publication never replaces a target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8", newline="\n") as handle:
        temp = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            if exclusive:
                try:
                    os.link(temp, path)
                except FileExistsError as exc:
                    raise ProfileError(f"Output already exists: {path}", 6) from exc
            else:
                os.replace(temp, path)
        finally:
            handle.close()
            temp.unlink(missing_ok=True)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
