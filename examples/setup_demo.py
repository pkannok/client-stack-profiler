"""Copy the synthetic hospitality scenario into a new demo project."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    fixture = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "hospitality.json"
    scenario = json.loads(fixture.read_text(encoding="utf-8"))
    config = scenario["client"]
    try:
        args.directory.mkdir()
    except FileExistsError:
        parser.error("The demo directory already exists. Choose a new directory.")
    client_dir = args.directory / "clients" / config["client_id"]
    client_dir.mkdir(parents=True)
    documents = {
        client_dir / "client.yaml": config,
        client_dir / "annotations.yaml": {
            "schema_version": config["schema_version"], "client_id": config["client_id"],
            "annotations": scenario["review"]["annotations"],
        },
        args.directory / "evidence.json": scenario["evidence"],
    }
    for path, document in documents.items():
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
