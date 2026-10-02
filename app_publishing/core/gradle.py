import re
from dataclasses import dataclass

INDENT = "    "

TEMPLATE_COMMENT_MARKERS = (
    "signing config for the release build",
    "Signing with the debug keys",
)


@dataclass(frozen=True)
class Dialect:
    name: str
    loader: str
    signing_configs: str
    release_signing_line: str
    release_block: str
    build_types_block: str
    imports: tuple = ()


GROOVY = Dialect(
    name="groovy",
    loader=(
        "def keystoreProperties = new Properties()\n"
        'keystoreProperties.load(new FileInputStream(rootProject.file("keystore.properties")))\n'
    ),
    signing_configs=(
        "signingConfigs {\n"
        "    release {\n"
        "        storeFile file(keystoreProperties['RELEASE_STORE_FILE'])\n"
        "        storePassword keystoreProperties['RELEASE_STORE_PASSWORD']\n"
        "        keyAlias keystoreProperties['RELEASE_KEY_ALIAS']\n"
        "        keyPassword keystoreProperties['RELEASE_STORE_PASSWORD']\n"
        "    }\n"
        "}\n"
    ),
    release_signing_line="signingConfig signingConfigs.release",
    release_block="release {\n    signingConfig signingConfigs.release\n}\n",
    build_types_block="buildTypes {\n    release {\n        signingConfig signingConfigs.release\n    }\n}\n",
)

KOTLIN = Dialect(
    name="kotlin",
    loader=(
        "val keystoreProperties = Properties().apply {\n"
        '    load(FileInputStream(rootProject.file("keystore.properties")))\n'
        "}\n"
    ),
    signing_configs=(
        "signingConfigs {\n"
        '    create("release") {\n'
        '        storeFile = file(keystoreProperties["RELEASE_STORE_FILE"] as String)\n'
        '        storePassword = keystoreProperties["RELEASE_STORE_PASSWORD"] as String\n'
        '        keyAlias = keystoreProperties["RELEASE_KEY_ALIAS"] as String\n'
        '        keyPassword = keystoreProperties["RELEASE_STORE_PASSWORD"] as String\n'
        "    }\n"
        "}\n"
    ),
    release_signing_line='signingConfig = signingConfigs.getByName("release")',
    release_block='release {\n    signingConfig = signingConfigs.getByName("release")\n}\n',
    build_types_block=(
        "buildTypes {\n"
        "    release {\n"
        '        signingConfig = signingConfigs.getByName("release")\n'
        "    }\n"
        "}\n"
    ),
    imports=("import java.io.FileInputStream", "import java.util.Properties"),
)


class GradlePatchError(Exception):
    pass


def mask_non_code(text):
    """Return text with comments and string contents blanked, same length, newlines kept."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
        elif c == "/" and nxt == "*":
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            for j in (i, i + 1):
                if j < n:
                    out[j] = " "
            i += 2
        elif c in ("'", '"'):
            quote = c
            i += 1
            while i < n and text[i] != quote:
                if text[i] == "\\" and i + 1 < n:
                    out[i] = " "
                    i += 1
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            i += 1
        else:
            i += 1
    return "".join(out)


def match_brace(code, open_idx):
    depth = 0
    for i in range(open_idx, len(code)):
        if code[i] == "{":
            depth += 1
        elif code[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    raise GradlePatchError("Unbalanced braces in Gradle file")


def find_block(code, name_pattern, lo, hi):
    """Find a direct child block `name {` within [lo, hi). Returns (open_idx, close_idx) or None."""
    regex = re.compile(r"(?<![\w.])(?:%s)\s*\{" % name_pattern)
    pos = lo
    while True:
        m = regex.search(code, pos, hi)
        if not m:
            return None
        depth = code.count("{", lo, m.start()) - code.count("}", lo, m.start())
        if depth == 0:
            open_idx = m.end() - 1
            return open_idx, match_brace(code, open_idx)
        pos = m.end()


def line_start(text, idx):
    return text.rfind("\n", 0, idx) + 1


def line_end(text, idx):
    end = text.find("\n", idx)
    return len(text) if end == -1 else end + 1


def indent_of(text, idx):
    start = line_start(text, idx)
    m = re.match(r"[ \t]*", text[start:])
    return m.group(0)


def indent_block(block, indent):
    return "".join(indent + line if line.strip() else line for line in block.splitlines(True))


def remove_range(text, start, end):
    return text[:start] + text[end:]


def strip_top_level_keystore_statements(text):
    while True:
        code = mask_non_code(text)
        depth = 0
        pos = 0
        removed = False
        for line in code.splitlines(True):
            if depth == 0 and re.search(r"keystoreProperties", line):
                start = pos
                end = pos + len(line)
                if line.count("{") > line.count("}"):
                    brace = pos + line.index("{")
                    end = line_end(text, match_brace(code, brace))
                text = remove_range(text, start, end)
                removed = True
                break
            depth += line.count("{") - line.count("}")
            pos += len(line)
        if not removed:
            return text


def strip_release_signing(body_text):
    kept = []
    for line in body_text.splitlines(True):
        stripped = line.strip()
        if re.match(r"signingConfig\b", stripped):
            continue
        if stripped.startswith("//") and any(mark in stripped for mark in TEMPLATE_COMMENT_MARKERS):
            continue
        kept.append(line)
    return "".join(kept)


def detect_dialect(filename):
    return KOTLIN if filename.endswith(".kts") else GROOVY


def patch_signing(text, dialect):
    text = strip_top_level_keystore_statements(text)

    code = mask_non_code(text)
    android = find_block(code, r"android", 0, len(code))
    if not android:
        raise GradlePatchError("No top-level `android { }` block found")

    a_open, a_close = android
    sc = find_block(code, r"signingConfigs", a_open + 1, a_close)
    if sc:
        text = remove_range(text, line_start(text, sc[0]), line_end(text, sc[1]))
        code = mask_non_code(text)
        a_open, a_close = find_block(code, r"android", 0, len(code))

    release_pattern = r'release|getByName\(\s*"release"\s*\)|named\(\s*"release"\s*\)'
    build_types = find_block(code, r"buildTypes", a_open + 1, a_close)
    header_indent = indent_of(text, a_open)
    inner = header_indent + INDENT

    if not build_types:
        insertion = indent_block(dialect.build_types_block, inner)
        insert_at = line_start(text, a_close)
        text = text[:insert_at] + "\n" + insertion + text[insert_at:]
    else:
        b_open, b_close = build_types
        release = find_block(code, release_pattern, b_open + 1, b_close)
        bt_indent = indent_of(text, b_open) + INDENT
        if not release:
            insertion = indent_block(dialect.release_block, bt_indent)
            insert_at = line_start(text, b_close)
            text = text[:insert_at] + insertion + text[insert_at:]
        else:
            r_open, r_close = release
            body_start = line_end(text, r_open)
            body_end = line_start(text, r_close)
            body = strip_release_signing(text[body_start:body_end])
            rel_indent = indent_of(text, r_open) + INDENT
            body = rel_indent + dialect.release_signing_line + "\n" + body
            text = text[:body_start] + body + text[body_end:]

    code = mask_non_code(text)
    a_open, a_close = find_block(code, r"android", 0, len(code))
    sc_text = indent_block(dialect.signing_configs, inner) + "\n"
    insert_at = line_end(text, a_open)
    text = text[:insert_at] + sc_text + text[insert_at:]

    code = mask_non_code(text)
    a_open, _ = find_block(code, r"android", 0, len(code))
    loader_at = line_start(text, a_open)
    text = text[:loader_at] + dialect.loader + "\n" + text[loader_at:]

    text = ensure_imports(text, dialect.imports)
    return re.sub(r"\n{3,}", "\n\n", text)


def ensure_imports(text, imports):
    missing = [line for line in imports if not re.search(r"^%s\s*$" % re.escape(line), text, re.M)]
    if not missing:
        return text
    block = "\n".join(missing) + "\n"
    existing = list(re.finditer(r"^import .*\n", text, re.M))
    if existing:
        at = existing[-1].end()
        return text[:at] + block + text[at:]
    return block + "\n" + text


def read_application_id(text):
    m = re.search(r"applicationId\s*=?\s*[\"']([^\"']+)[\"']", text)
    if not m:
        raise GradlePatchError("Could not find applicationId in Gradle file")
    return m.group(1)
