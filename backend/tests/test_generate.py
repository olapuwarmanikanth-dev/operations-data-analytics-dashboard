"""The generator is deterministic and every defect it injects is caught by validation."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from opsdash.generate import generate
from opsdash.validate import read_source, validate


def digest(files: list[Path]) -> list[str]:
    return [hashlib.sha256(p.read_bytes()).hexdigest() for p in files]


def test_same_seed_same_bytes_different_seed_different_bytes(tmp_path: Path) -> None:
    a = generate(tmp_path / "a", seed=7, start=date(2026, 1, 1), days=20, orders_per_day=30)
    b = generate(tmp_path / "b", seed=7, start=date(2026, 1, 1), days=20, orders_per_day=30)
    c = generate(tmp_path / "c", seed=8, start=date(2026, 1, 1), days=20, orders_per_day=30)
    assert digest(a.files) == digest(b.files)
    assert digest(a.files) != digest(c.files)


def test_every_injected_defect_is_caught_and_nothing_else_is_flagged(tmp_path: Path) -> None:
    result = generate(tmp_path, seed=3, start=date(2026, 1, 20), days=25, orders_per_day=60)
    manifest = json.loads((tmp_path / "_injected_defects.json").read_text())
    assert manifest["rows"] == result.rows and len(manifest["files"]) == 2  # spans January and February
    for path in result.files:
        found: dict[int, set[str]] = {}
        for issue in validate(read_source(path)).issues:
            found.setdefault(issue.source_row, set()).add(issue.rule)
        expected = {d["source_row"]: d["rule"] for d in manifest["injected"] if d["file"] == path.name}
        assert expected, "each file gets injected defects"
        for row, rule in expected.items():
            assert rule in found.get(row, set()), f"{path.name}:{row} expected {rule}, got {found.get(row)}"
        assert set(found) == set(expected), "no issues on rows without injected defects"


def test_generated_data_is_fictional(tmp_path: Path) -> None:
    result = generate(tmp_path, seed=1, start=date(2026, 1, 1), days=3, orders_per_day=20)
    text = result.files[0].read_text()
    assert "@" not in text.replace("@reception desk", "")  # no e-mail addresses
    header = text.splitlines()[0]
    assert "name" not in header and "email" not in header and "phone" not in header
