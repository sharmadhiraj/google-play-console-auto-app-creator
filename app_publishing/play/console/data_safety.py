import csv
import json
from pathlib import Path
from app_publishing.core import paths

PROFILES_PATH = paths.DEFAULTS_DIR / "data_safety_profiles.json"
QUESTION = "Question ID (machine readable)"
RESPONSE = "Response ID (machine readable)"
VALUE = "Response value"


class DataSafetyError(Exception):
    pass


def load_profile(name, path=PROFILES_PATH):
    profiles = json.loads(Path(path).read_text())
    if name not in profiles:
        raise DataSafetyError(f"Unknown data safety profile {name!r}")
    return [tuple(row) for row in profiles[name]["rows"]]


def read_template(path):
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def render_csv(template_path, profile_rows, out_path):
    fieldnames, rows = read_template(template_path)
    wanted = {(q, r): v for q, r, v in profile_rows}
    known = {(row[QUESTION], row[RESPONSE]) for row in rows}
    missing = sorted(set(wanted) - known)
    if missing:
        raise DataSafetyError(f"Template has no rows for: {missing[:3]}")
    for row in rows:
        row[VALUE] = wanted.get((row[QUESTION], row[RESPONSE]), "")
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return len(wanted)


def filled_rows(csv_path):
    _, rows = read_template(csv_path)
    return sorted((r[QUESTION], r[RESPONSE], r[VALUE]) for r in rows if r[VALUE].strip())


def matches_profile(csv_path, profile_rows):
    expected = sorted(tuple(r) for r in profile_rows)
    actual = filled_rows(csv_path)
    return expected == actual, expected, actual
