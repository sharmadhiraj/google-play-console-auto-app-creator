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
    reuse_of: str = ""


def collect_slots(project: FlutterProject):
    root = project.root
    locations = play_preflight.resolve_assets(project)
    phone = tuple(play_preflight.sorted_screenshots(root / locations.phone_dir))
    tablet = tuple(play_preflight.sorted_screenshots(root / locations.tablet_dir))
    slots = [
        Slot("icon", "app icon", True, (root / locations.icon,)),
        Slot("feature_graphic", "feature graphic", True, (root / locations.feature_graphic,)),
        Slot("phone", "phone screenshots", True, phone),
    ]
    if tablet:
        slots.append(Slot("tablet_7", "7-inch tablet", True, tablet))
        slots.append(Slot("tablet_10", "10-inch tablet", True, tablet, reuse_of="tablet_7"))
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


SLOT_BUTTON = re.compile(r"^(Add assets|Open asset library)$")

SLOT_SCAN_JS = r"""() => {
    const isLabel = t => /^(App icon|Feature graphic|[A-Za-z0-9\- ]+ screenshots)$/i.test(t);
    const labels = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
        const text = walker.currentNode.textContent.trim().replace(/\s*\*$/, '');
        if (text && isLabel(text)) labels.push({ label: text, node: walker.currentNode });
    }
    const counters = [];
    for (const el of document.body.querySelectorAll('*')) {
        const match = el.textContent.replace(/\s+/g, '').match(/^(\d+)(?:[\/∕⁄／]|of)\d+(?:assets)?$/);
        if (match && ![...el.children].some(c => /^\d+(?:[\/∕⁄／]|of)\d+(?:assets)?$/.test(c.textContent.replace(/\s+/g, '')))) {
            counters.push({ count: Number(match[1]), node: el });
        }
    }
    const buttons = [...document.querySelectorAll('button')].filter(b => /^(Add assets|Open asset library)$/.test(b.innerText.trim()));
    return buttons.map((b, slotIndex) => {
        let owner = '';
        let ownerNode = null;
        let nextNode = null;
        for (const item of labels) {
            const afterButton = b.compareDocumentPosition(item.node) & Node.DOCUMENT_POSITION_FOLLOWING;
            if (!afterButton) {
                owner = item.label;
                ownerNode = item.node;
            } else if (!nextNode) {
                nextNode = item.node;
            }
        }
        const imageNodes = owner
            ? [...document.querySelectorAll('img')].filter(i => i.alt
                && i.getBoundingClientRect().width > 20
                && (ownerNode.compareDocumentPosition(i) & Node.DOCUMENT_POSITION_FOLLOWING)
                && (!nextNode || (nextNode.compareDocumentPosition(i) & Node.DOCUMENT_POSITION_PRECEDING)))
            : [];
        imageNodes.forEach(i => i.setAttribute('data-ap-slot', String(slotIndex)));
        const images = imageNodes.length;
        let counted = 0;
        if (ownerNode) {
            for (const item of counters) {
                if ((ownerNode.compareDocumentPosition(item.node) & Node.DOCUMENT_POSITION_FOLLOWING)
                    && (item.node.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)) counted = item.count;
            }
        }
        return { text: owner, images: Math.max(images, counted), alts: imageNodes.map(i => i.alt) };
    });
}"""


def scan_slots(page):
    return page.evaluate(SLOT_SCAN_JS)


def add_assets_descriptions(page):
    return [slot["text"] for slot in scan_slots(page)]


def thumbnail_counts(page, descriptions=None):
    return [slot["images"] for slot in scan_slots(page)]


ADD_BUTTON = re.compile(r"(^|\s)Add$|^Attach to listing$")


SELECTED_ROWS_JS = r"""() => [...document.querySelectorAll('asset-list-row')]
    .filter((r => /\bSelected asset/.test(r.innerText) || !!r.querySelector('.list-row-container.highlighted'))).length"""


def selected_rows(page):
    return page.evaluate(SELECTED_ROWS_JS)


def upload_slot(page, slot, index, shots, log):
    count = len(slot.files)
    page.get_by_role("button", name=SLOT_BUTTON).nth(index).click()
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
                .filter((r => /\bSelected asset/.test(r.innerText) || !!r.querySelector('.list-row-container.highlighted'))).length >= n""",
            arg=count,
            timeout=UPLOAD_TIMEOUT_MS,
        )
    except Exception as error:
        rows = page.evaluate(
            "() => [...document.querySelectorAll('asset-list-row')].slice(0, 6).map(r => r.innerText.replace(/\\s+/g, ' ').slice(0, 60))"
        )
        library = page.evaluate("() => [...document.querySelectorAll('asset-list-row')].map(r => r.innerText)")
        if not all(any(p.name in text for text in library) for p in slot.files):
            raise session.ConsoleError(
                f"{slot.key}: uploaded files never showed as selected in the library. First rows: {rows}"
            ) from error
        log(f"{slot.key}: already in the library (deduplicated), adding it from the asset detail view")
        add_from_detail(page, slot, index)
        return
    if selected_rows(page) != count:
        raise session.ConsoleError(
            f"{slot.key}: {selected_rows(page)} assets are selected in the library, expected {count}. "
            "Deselect the extra ones in Console and re-run."
        )
    if count > 1:
        select_in_order(page, slot)
    shots.take(page, f"library_{slot.key}")
    add = page.get_by_role("button", name=ADD_BUTTON)
    add.wait_for(state="visible", timeout=CHOOSER_TIMEOUT_MS)
    add.click(timeout=15000)


def png_size(path):
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")


def library_row(page, path):
    """The library can hold same-named files at different sizes (phone and tablet shots), so match the size too."""
    rows = page.locator("asset-list-row").filter(has_text=path.name)
    size = png_size(path)
    if size:
        rows = rows.filter(has_text=re.compile(rf"{size[0]}x{size[1]}(px)?\b"))
    return rows.first


RADIO_SELECTOR ="[role=radio], [role=checkbox], input[type=radio], input[type=checkbox], mat-radio-button, mat-checkbox"


def toggle_row(page, row):
    """A row toggles from the radio that appears on hover, or from its trailing arrow button. Clicking the
    row body alone can do nothing (seen with an already uploaded, deduplicated asset)."""
    row.hover(timeout=5000)
    before = selected_rows(page)
    attempts = [row.locator("[debug-id=tile-container]").first, row.locator(RADIO_SELECTOR).first, row]
    for target in attempts:
        try:
            target.click(timeout=3000)
        except Exception:
            continue
        page.wait_for_timeout(700)
        if selected_rows(page) != before:
            return
        row.hover(timeout=5000)


def add_from_detail(page, slot, index):
    """A deduplicated asset is not auto selected and its row may not toggle. The row's trailing arrow opens a
    detail view whose bottom bar has an Add button. Console may also fill the slot by itself while the library
    rows stay unselected (seen with 8 phone screenshots), so a full slot counts as done."""
    if thumbnail_counts(page)[index] >= len(slot.files):
        return
    if len(slot.files) != 1:
        select_in_order(page, slot)
        page.get_by_role("button", name=ADD_BUTTON).wait_for(state="visible", timeout=CHOOSER_TIMEOUT_MS)
        page.get_by_role("button", name=ADD_BUTTON).click(timeout=15000)
        return
    row = library_row(page, slot.files[0])
    try:
        row.hover(timeout=5000)
        row.locator("button").last.click(timeout=5000)
        page.get_by_role("button", name=re.compile(r"(^|\s)Add$")).last.click(timeout=CHOOSER_TIMEOUT_MS)
    except Exception as error:
        raise session.ConsoleError(f"{slot.key}: could not add the existing library asset: {error}") from error


def select_in_order(page, slot):
    """Selection order sets the slot order, so deselect everything and click the files in project order."""
    for row in page.locator("asset-list-row").filter(has=page.locator(".list-row-container.highlighted")).all():
        toggle_row(page, row)
    for path in slot.files:
        row = library_row(page, path)
        try:
            toggle_row(page, row)
        except Exception as error:
            raise session.ConsoleError(f"{slot.key}: {path.name} not found in the asset library: {error}") from error
    try:
        page.wait_for_function(
            r"""n => [...document.querySelectorAll('asset-list-row')]
                .filter((r => /\bSelected asset/.test(r.innerText) || !!r.querySelector('.list-row-container.highlighted'))).length === n""",
            arg=len(slot.files),
            timeout=5000,
        )
    except Exception:
        pass
    if selected_rows(page) != len(slot.files):
        raise session.ConsoleError(f"{slot.key}: {selected_rows(page)} library assets selected, expected {len(slot.files)}")


def pick_from_library(page, slot, index, shots, log):
    """Reuse files already in the asset library instead of uploading them again."""
    opener = page.get_by_role("button", name=SLOT_BUTTON).nth(index)
    if opener.is_enabled():
        opener.click()
    page.get_by_role("button", name="Upload", exact=True).wait_for(state="visible", timeout=CHOOSER_TIMEOUT_MS)
    select_in_order(page, slot)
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


def slot_present(descriptions, slot):
    return any(slot.description_hint.lower() in text.lower() for text in descriptions)


def expand_for_slot(page, slot):
    """Console collapses the tablet group by default. Its toggle is a button labelled "Show content: Tablet assets"
    (clicking the heading text does nothing)."""
    if not slot.key.startswith("tablet"):
        return
    if slot_present(add_assets_descriptions(page), slot):
        return
    page.get_by_role("button", name="Show content: Tablet assets").click()
    page.wait_for_timeout(2500)


def upload_assets(page, project, state, shots, log):
    report = play_preflight.run_preflight(project)
    if not report.passed:
        raise session.ConsoleError("Asset preflight failed:\n  " + "\n  ".join(report.errors))
    uploaded = dict(state.get("listing_assets") or {})
    for slot in collect_slots(project):
        expand_for_slot(page, slot)
        descriptions = add_assets_descriptions(page)
        index = slot_index(descriptions, slot.description_hint)
        fingerprint = slot_fingerprint(slot.files)
        present = thumbnail_counts(page, descriptions)[index]
        recorded = uploaded.get(slot.key)
        if present == len(slot.files) and recorded in (None, fingerprint):
            log(f"{slot.key}: already uploaded")
            fix_order(page, slot, shots, log)
            uploaded[slot.key] = fingerprint
            continue
        if present > 0:
            raise session.ConsoleError(
                f"{slot.key}: Console has {present} image(s) that do not match the {len(slot.files)} project file(s). "
                "Remove them in Console, then re-run."
            )
        if slot.reuse_of and slot.reuse_of in uploaded:
            log(f"{slot.key}: reusing {slot.reuse_of} files from the asset library")
            pick_from_library(page, slot, index, shots, log)
        else:
            upload_slot(page, slot, index, shots, log)
        wait_for_thumbnails(page, index, len(slot.files))
        fix_order(page, slot, shots, log)
        shots.take(page, f"uploaded_{slot.key}")
        uploaded[slot.key] = fingerprint
    return uploaded


def first_misplaced(current, wanted):
    """Index of the first position whose file differs from the wanted order, or None when already in order."""
    for position, name in enumerate(wanted):
        if position >= len(current) or current[position] != name:
            return position
    return None


def slot_alts(page, slot):
    scan = scan_slots(page)
    return scan[slot_index([item["text"] for item in scan], slot.description_hint)]["alts"]


CLEAR_THUMBNAIL_JS = r"""index => {
    const img = document.querySelector(`img[data-ap-slot="${index}"]`);
    if (!img) return false;
    let node = img.parentElement;
    while (node && ![...node.querySelectorAll('button')].some(b => b.innerText.trim() === 'close')) node = node.parentElement;
    if (!node) return false;
    [...node.querySelectorAll('button')].find(b => b.innerText.trim() === 'close').click();
    return true;
}"""


def clear_slot(page, slot, index):
    for _ in range(len(slot.files) + 4):
        scan_slots(page)
        if not page.evaluate(CLEAR_THUMBNAIL_JS, index):
            break
        page.wait_for_timeout(500)
    if thumbnail_counts(page)[index]:
        raise session.ConsoleError(f"{slot.key}: could not empty the slot to re-add its files in order")


def fix_order(page, slot, shots, log):
    """Console keeps uploads in its own order and thumbnails cannot be dragged reliably. Selection order in the
    asset library sets the slot order, so empty the slot and attach the files again in project order."""
    wanted = [path.name for path in slot.files]
    if len(wanted) < 2:
        return
    if first_misplaced(slot_alts(page, slot), wanted) is None:
        log(f"{slot.key}: screenshot order matches the project files")
        return
    scan = scan_slots(page)
    index = slot_index([item["text"] for item in scan], slot.description_hint)
    log(f"{slot.key}: order differs, re-adding the files from the library in order")
    clear_slot(page, slot, index)
    pick_from_library(page, slot, index, shots, log)
    wait_for_thumbnails(page, index, len(wanted))
    if first_misplaced(slot_alts(page, slot), wanted) is not None:
        shots.take(page, f"order_{slot.key}")
        raise session.ConsoleError(f"{slot.key}: could not restore the screenshot order (now: {slot_alts(page, slot)})")


def verify_uploaded(page, project):
    slots = collect_slots(project)
    for slot in slots:
        expand_for_slot(page, slot)
    descriptions = add_assets_descriptions(page)
    counts = thumbnail_counts(page, descriptions)
    for slot in slots:
        present = counts[slot_index(descriptions, slot.description_hint)]
        if present < len(slot.files):
            raise session.ConsoleError(
                f"{slot.key}: {present} image(s) saved in Console, expected {len(slot.files)}"
            )
        wanted = [path.name for path in slot.files]
        if len(wanted) > 1 and first_misplaced(slot_alts(page, slot), wanted) is not None:
            raise session.ConsoleError(f"{slot.key}: saved screenshot order differs from the project files ({slot_alts(page, slot)})")
