import hashlib
import json
import re
from dataclasses import dataclass, field

from app_publishing.core import gradle
from app_publishing.play import facts as play_facts
from app_publishing.core.project import FlutterProject
from app_publishing.core import paths

TITLE_MAX = 30
SHORT_MAX = 80
FULL_MAX = 4000
SHORT_MIN = 20
FULL_MIN = 300

APP_CATEGORIES = (
    "Art & Design", "Auto & Vehicles", "Beauty", "Books & Reference", "Business", "Comics", "Communication",
    "Dating", "Education", "Entertainment", "Events", "Finance", "Food & Drink", "Health & Fitness",
    "House & Home", "Libraries & Demo", "Lifestyle", "Maps & Navigation", "Medical", "Music & Audio",
    "News & Magazines", "Parenting", "Personalization", "Photography", "Productivity", "Shopping", "Social",
    "Sports", "Tools", "Travel & Local", "Video Players & Editors", "Weather",
)
GAME_CATEGORIES = (
    "Action", "Adventure", "Arcade", "Board", "Card", "Casino", "Casual", "Educational", "Music", "Puzzle",
    "Racing", "Role Playing", "Simulation", "Sports", "Strategy", "Trivia", "Word",
)
CATEGORIES = {"app": APP_CATEGORIES, "game": GAME_CATEGORIES}

PROMO_PATTERN = re.compile(
    r"#\s?1\b|\bbest\b|\btop[- ]rated\b|\btop\s+\d+\b|\bnumber one\b|\baward[- ]winning\b|\bfree\b|\bsale\b|"
    r"\bdiscount\b|\bnew\b|\bupdate[d]?\b|\bdownload now\b|\binstall now\b|\bofficial\b|\bno\.?\s?1\b",
    re.IGNORECASE,
)
STORE_PATTERN = re.compile(r"google\s*play|play\s*store|app\s*store|\bandroid\b", re.IGNORECASE)
EMOJI_PATTERN = re.compile("[\U0001F300-\U0001FAFF☀-➿⬀-⯿\U0001F000-\U0001F2FF]")
HTML_PATTERN = re.compile(r"</?[a-zA-Z][^>]*>")
MARKDOWN_PATTERN = re.compile(r"^\s*(#{1,6}\s|\*\*|\* |\d+\.\s\*\*)", re.MULTILINE)
STOPWORDS = frozenset("that this with from your have will they them their more also into than then when what which "
                      "about each just like only over such very many most some other".split())
REPEAT_WARN = 8


@dataclass
class MetadataReport:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    ok: list = field(default_factory=list)

    @property
    def passed(self):
        return not self.errors


def metadata_path(project: FlutterProject, runs_dir=paths.RUNS_DIR):
    package = gradle.read_application_id(project.gradle_file.read_text())
    return runs_dir / package / "metadata.json"


def facts_path(project: FlutterProject, runs_dir=paths.RUNS_DIR):
    return metadata_path(project, runs_dir).with_name("facts.json")


def sha256_of(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def text_fingerprint(metadata):
    keys = ("type", "category", "title", "short_description", "full_description")
    return sha256_of({key: metadata.get(key) for key in keys})


def facts_fingerprint(facts):
    keys = ("app", "signals", "screens", "screenshot_captions", "readme_excerpt")
    return sha256_of({key: facts.get(key) for key in keys})


def check_length(name, value, maximum, minimum, report):
    length = len(value)
    if length > maximum:
        report.errors.append(f"{name}: {length} characters, max {maximum}")
    elif length < minimum:
        report.errors.append(f"{name}: {length} characters, min {minimum}")
    else:
        report.ok.append(f"{name}: {length}/{maximum} characters")


def check_forbidden(name, value, report, allow_promo=False):
    if not allow_promo:
        found = sorted({m.group(0).lower() for m in PROMO_PATTERN.finditer(value)})
        if found:
            report.errors.append(f"{name}: promotional or unverifiable wording ({', '.join(found)})")
    stores = sorted({m.group(0).lower() for m in STORE_PATTERN.finditer(value)})
    if stores:
        report.errors.append(f"{name}: mentions store or platform names ({', '.join(stores)})")
    if EMOJI_PATTERN.search(value):
        report.errors.append(f"{name}: contains emoji")


def uppercase_words_of_app_name(facts):
    app = (facts or {}).get("app") or {}
    names = [app.get("name"), *(app.get("name_candidates") or {}).values()]
    return {w for name in names if name for w in re.findall(r"[^\W\d_]+", name) if len(w) > 2 and w.isupper()}


def check_metadata(metadata, facts=None):
    report = MetadataReport()
    for key in ("type", "category", "title", "short_description", "full_description"):
        if not isinstance(metadata.get(key), str) or not metadata[key].strip():
            report.errors.append(f"{key}: missing or empty")
    if report.errors:
        return report

    title, short, full = metadata["title"], metadata["short_description"], metadata["full_description"]
    categories = CATEGORIES.get(metadata["type"])
    if categories is None:
        report.errors.append(f"type: {metadata['type']!r} must be one of {sorted(CATEGORIES)}")
    elif metadata["category"] not in categories:
        report.errors.append(f"category: {metadata['category']!r} is not a valid Play {metadata['type']} category")
    else:
        report.ok.append(f"category: {metadata['type']} / {metadata['category']}")

    check_length("title", title, TITLE_MAX, 1, report)
    check_length("short_description", short, SHORT_MAX, SHORT_MIN, report)
    check_length("full_description", full, FULL_MAX, FULL_MIN, report)

    check_forbidden("title", title, report)
    check_forbidden("short_description", short, report)
    check_forbidden("full_description", full, report, allow_promo=True)

    allowed_caps = uppercase_words_of_app_name(facts)
    if any(len(w) > 2 and w.isupper() and w not in allowed_caps for w in re.findall(r"[^\W\d_]+", title)):
        report.errors.append("title: contains ALL CAPS words (allowed only when part of the app's own name)")
    if title != title.strip() or "  " in title:
        report.errors.append("title: has extra whitespace")
    if short.endswith("!") or "!!" in short:
        report.warnings.append("short_description: avoid exclamation marks")
    if HTML_PATTERN.search(full):
        report.errors.append("full_description: contains HTML tags, use plain text")
    if MARKDOWN_PATTERN.search(full):
        report.errors.append("full_description: contains Markdown syntax, use plain text")
    if len(EMOJI_PATTERN.findall(full)):
        report.warnings.append("full_description: contains emoji")

    counts = {}
    for word in re.findall(r"[a-z]{4,}", full.lower()):
        if word not in STOPWORDS:
            counts[word] = counts.get(word, 0) + 1
    stuffed = sorted(w for w, c in counts.items() if c > REPEAT_WARN)
    if stuffed:
        report.warnings.append(f"full_description: possible keyword stuffing ({', '.join(stuffed)})")

    if facts:
        app_name = facts["app"]["name"].lower()
        if app_name not in title.lower():
            report.warnings.append(f"title: does not contain the app name {facts['app']['name']!r}")
    return report


def load_json(path):
    if not path.is_file():
        raise FileNotFoundError(path)
    return json.loads(path.read_text())


def approval_state(metadata, facts):
    """Returns 'approved', 'draft', 'edited' (text changed after approval) or 'stale' (facts changed)."""
    if metadata.get("status") != "approved":
        return "draft"
    if metadata.get("text_sha256") != text_fingerprint(metadata):
        return "edited"
    if facts and metadata.get("facts_sha256") != facts_fingerprint(facts):
        return "stale"
    return "approved"


def approve(path, facts):
    metadata = load_json(path)
    report = check_metadata(metadata, facts)
    if not report.passed:
        return report, None
    metadata["status"] = "approved"
    metadata["text_sha256"] = text_fingerprint(metadata)
    metadata["facts_sha256"] = facts_fingerprint(facts)
    path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
    return report, metadata


def require_approved(project: FlutterProject, runs_dir=paths.RUNS_DIR):
    metadata = load_json(metadata_path(project, runs_dir))
    facts = load_json(facts_path(project, runs_dir))
    state = approval_state(metadata, facts)
    if state != "approved":
        raise ValueError(f"Metadata is not approved (state: {state}). Run /play-metadata again.")
    return metadata
