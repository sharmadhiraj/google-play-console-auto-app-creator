import hashlib
import re
from dataclasses import dataclass

from app_publishing.play import preflight as play_preflight
from app_publishing.core.project import FlutterProject
from app_publishing.play.console import session

CHOOSER_TIMEOUT_MS = 10000
UPLOAD_TIMEOUT_MS = 90000


@dataclass(frozen=True)
class Slot:
    key: str
    description_hint: str
    required: bool
    files: tuple


def collect_slots(project: FlutterProject):
    root = project.root
    locations = play_preflight.resolve_assets(project)
    phone = tuple(sorted((root / locations.phone_dir).glob("*.png")))
    tablet = tuple(sorted((root / locations.tablet_dir).glob("*.png")))
    slots = [
        Slot("icon", "app icon", True, (root / locations.icon,)),
        Slot("feature_graphic", "feature graphic", True, (root / locations.feature_graphic,)),
        Slot("phone", "phone screenshots", True, phone),
    ]
    if tablet:
        slots.append(Slot("tablet_10", "10-inch tablet", False, tablet))
    return slots


def slot_index(descriptions, hint):
    matches = [i for i, text in enumerate(descriptions) if hint.lower() in text.lower()]
    if len(matches) != 1:
        raise session.ConsoleError(
            f"Expected exactly one upload slot matching {hint!r}, found {len(matches)} (Console layout changed?)"
        )
    return matches[0]


def slot_fingerprint(files):
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


SLOT_SCAN_JS = r"""() => {
    const isLabel = t => /^(App icon|Feature graphic|[A-Za-z0-9\- ]+ screenshots)$/.test(t);
    const labels = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
        const text = walker.currentNode.textContent.trim().replace(/\s*\*$/, '');
        if (text && isLabel(text)) labels.push({ label: text, node: walker.currentNode });
    }
    const buttons = [...document.querySelectorAll('button')].filter(b => b.innerText.trim() === 'Add assets');
    return buttons.map(b => {
        let owner = '';
        let ownerNode = null;
        for (const item of labels) {
            if (item.node.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) {
                owner = item.label;
                ownerNode = item.node;
            }
        }
        const images = owner
            ? [...document.querySelectorAll('img')].filter(i => i.alt
                && i.getBoundingClientRect().width > 20
                && (ownerNode.compareDocumentPosition(i) & Node.DOCUMENT_POSITION_FOLLOWING)
                && (i.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)).length
            : 0;
        return { text: owner, images };
    });
}"""


def scan_slots(page):
    return page.evaluate(SLOT_SCAN_JS)


def add_assets_descriptions(page):
    return [slot["text"] for slot in scan_slots(page)]


def thumbnail_counts(page, descriptions=None):
    return [slot["images"] for slot in scan_slots(page)]


ADD_BUTTON = re.compile(r"(^|\s)Add$")


SELECTED_ROWS_JS = r"""() => [...document.querySelectorAll('asset-list-row')]
    .filter(r => /\bSelected asset/.test(r.innerText)).length"""


def selected_rows(page):
    return page.evaluate(SELECTED_ROWS_JS)


def upload_slot(page, slot, index, shots, log):
    count = len(slot.files)
    page.get_by_role("button", name="Add assets").nth(index).click()
    upload = page.get_by_role("button", name="Upload", exact=True)
    upload.wait_for(state="visible", timeout=CHOOSER_TIMEOUT_MS)
    try:
        with page.expect_file_chooser(timeout=CHOOSER_TIMEOUT_MS) as chooser:
            upload.click(timeout=15000)
        chooser.value.set_files([str(p) for p in slot.files])
    except Exception as error:
        raise session.ConsoleError(f"Upload of {slot.key} failed: {error}") from error
    log(f"Uploading {slot.key}: {count} file(s)")

    try:
        page.wait_for_function(
            r"""n => [...document.querySelectorAll('asset-list-row')]
                .filter(r => /\bSelected asset/.test(r.innerText)).length >= n""",
            arg=count,
            timeout=UPLOAD_TIMEOUT_MS,
        )
    except Exception as error:
        rows = page.evaluate(
            "() => [...document.querySelectorAll('asset-list-row')].slice(0, 6).map(r => r.innerText.replace(/\\s+/g, ' ').slice(0, 60))"
        )
        raise session.ConsoleError(
            f"{slot.key}: uploaded files never showed as selected in the library. First rows: {rows}"
        ) from error
    if selected_rows(page) != count:
        raise session.ConsoleError(
            f"{slot.key}: {selected_rows(page)} assets are selected in the library, expected {count}. "
            "Deselect the extra ones in Console and re-run."
        )
    shots.take(page, f"library_{slot.key}")
    add = page.get_by_role("button", name=ADD_BUTTON)
    add.wait_for(state="visible", timeout=CHOOSER_TIMEOUT_MS)
    add.click(timeout=15000)


def wait_for_thumbnails(page, index, expected, timeout_ms=UPLOAD_TIMEOUT_MS):
    try:
        page.wait_for_function(SLOT_WAIT_JS, arg=[index, expected], timeout=timeout_ms)
    except Exception as error:
        alts = page.evaluate(
            "() => [...document.querySelectorAll('img')].filter(i => i.getBoundingClientRect().width > 20)"
            ".map(i => i.alt).slice(0, 12)"
        )
        raise session.ConsoleError(
            f"Slot {index} never showed {expected} thumbnail(s). Slot scan: {scan_slots(page)}. Visible img alts: {alts}"
        ) from error


SLOT_WAIT_JS = r"""([index, expected]) => {
    const scan = (%s)();
    return scan[index] && scan[index].images >= expected;
}""" % SLOT_SCAN_JS.strip()


def upload_assets(page, project, state, shots, log):
    report = play_preflight.run_preflight(project)
    if not report.passed:
        raise session.ConsoleError("Asset preflight failed:\n  " + "\n  ".join(report.errors))
    uploaded = dict(state.get("listing_assets") or {})
    for slot in collect_slots(project):
        descriptions = add_assets_descriptions(page)
        index = slot_index(descriptions, slot.description_hint)
        fingerprint = slot_fingerprint(slot.files)
        present = thumbnail_counts(page, descriptions)[index]
        recorded = uploaded.get(slot.key)
        if present == len(slot.files) and recorded in (None, fingerprint):
            log(f"{slot.key}: already uploaded")
            uploaded[slot.key] = fingerprint
            continue
        if present > 0:
            raise session.ConsoleError(
                f"{slot.key}: Console has {present} image(s) that do not match the {len(slot.files)} project file(s). "
                "Remove them in Console, then re-run."
            )
        upload_slot(page, slot, index, shots, log)
        wait_for_thumbnails(page, index, len(slot.files))
        shots.take(page, f"uploaded_{slot.key}")
        uploaded[slot.key] = fingerprint
    return uploaded


def verify_uploaded(page, project):
    slots = collect_slots(project)
    descriptions = add_assets_descriptions(page)
    counts = thumbnail_counts(page, descriptions)
    for slot in slots:
        present = counts[slot_index(descriptions, slot.description_hint)]
        if present < len(slot.files):
            raise session.ConsoleError(
                f"{slot.key}: {present} image(s) saved in Console, expected {len(slot.files)}"
            )
