"""Offline replay evidence: rebuild a Bronze fixture from its control manifest.

The fixture is synthetic. Its Bronze part is canonical JSON Lines, not Parquet, so
the hash does not depend on a Parquet writer; the live writer is not exercised here.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "replay" / "bronze-v1"
MANIFEST_KEY = "control/manifests/source=example-sensor/batch_id=batch-0001.json"
# Column list documented in docs/CONTRACT-SURFACE.md; every value is a string.
BRONZE_COLUMNS = (
    "event_id", "source", "source_record_id", "domain", "dataset", "schema_version",
    "received_at", "event_time", "content_type", "raw_object_key", "raw_sha256",
    "payload_json", "metadata_json", "ingest_run_id", "privacy_class", "retention_class",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_manifest(root: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((root / MANIFEST_KEY).read_text(encoding="utf-8"))
    return manifest


def rebuild_bronze(root: Path, manifest: dict[str, Any]) -> bytes:
    """Rebuild the Bronze part from the manifest and the landing bytes it names, nothing else."""
    landing = manifest["landing"]
    raw = (root / landing["object_key"]).read_bytes()
    if sha256_bytes(raw) != landing["sha256"]:
        raise ValueError("landing bytes do not match the manifest sha256")
    lines = []
    for line in raw.splitlines():  # bytes: splits on CR/LF only, never on U+2028 inside a string
        record = json.loads(line)
        record_id = record[manifest["record_id_field"]]
        row = {
            **manifest["envelope"],
            "event_id": sha256_bytes(f"{manifest['envelope']['source']}:{record_id}".encode()),
            "source_record_id": record_id,
            "event_time": record[manifest["event_time_field"]],
            "raw_object_key": landing["object_key"],
            "raw_sha256": landing["sha256"],
            "payload_json": canonical_json(record),
        }
        lines.append(canonical_json(row) + "\n")
    return "".join(lines).encode("utf-8")


class BronzeReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = load_manifest(FIXTURE)
        self.bronze = self.manifest["bronze"]

    def test_replay_rebuilds_identical_content_hash(self) -> None:
        stored = (FIXTURE / self.bronze["object_key"]).read_bytes()
        rebuilt = rebuild_bronze(FIXTURE, self.manifest)
        self.assertEqual(sha256_bytes(stored), self.bronze["sha256"])
        self.assertEqual(sha256_bytes(rebuilt), self.bronze["sha256"])
        self.assertEqual(rebuilt, stored)

    def test_replay_needs_only_manifest_and_landing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for key in (MANIFEST_KEY, self.manifest["landing"]["object_key"]):
                (root / key).parent.mkdir(parents=True)
                shutil.copyfile(FIXTURE / key, root / key)
            rebuilt = rebuild_bronze(root, load_manifest(root))
        self.assertEqual(sha256_bytes(rebuilt), self.bronze["sha256"])

    def test_replay_rows_keep_the_documented_envelope(self) -> None:
        rows = [json.loads(line) for line in rebuild_bronze(FIXTURE, self.manifest).splitlines()]
        self.assertEqual(len(rows), self.bronze["row_count"])
        self.assertEqual(len({row["event_id"] for row in rows}), len(rows))
        for row in rows:
            self.assertEqual(set(row), set(BRONZE_COLUMNS))
            self.assertTrue(all(isinstance(value, str) for value in row.values()))

    def test_replay_rejects_changed_landing_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            landing = root / self.manifest["landing"]["object_key"]
            landing.parent.mkdir(parents=True)
            original = (FIXTURE / self.manifest["landing"]["object_key"]).read_bytes()
            landing.write_bytes(original.replace(b"21.5", b"21.6"))
            with self.assertRaisesRegex(ValueError, "landing bytes"):
                rebuild_bronze(root, self.manifest)

    def test_replay_hash_changes_when_the_envelope_changes(self) -> None:
        self.manifest["envelope"]["schema_version"] = "2"
        rebuilt = rebuild_bronze(FIXTURE, self.manifest)
        self.assertNotEqual(sha256_bytes(rebuilt), self.bronze["sha256"])


if __name__ == "__main__":
    unittest.main()
