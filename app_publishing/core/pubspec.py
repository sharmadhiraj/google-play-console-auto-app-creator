import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Pubspec:
    name: str = ""
    description: str = ""
    version: str = ""
    dependencies: dict = field(default_factory=dict)


def strip_value(raw):
    value = re.sub(r"\s+#.*$", "", raw).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    return value


def parse_pubspec(text):
    lines = text.splitlines()
    scalars = {}
    dependencies = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        match = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        i += 1
        if not match:
            continue
        key, raw = match.group(1), match.group(2)
        if key == "dependencies":
            i, dependencies = read_dependencies(lines, i)
        elif raw[:1] in (">", "|"):
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i].startswith(" ")):
                block.append(lines[i].strip())
                i += 1
            scalars[key] = " ".join(part for part in block if part)
        elif raw and not raw.startswith("#"):
            scalars[key] = strip_value(raw)
    return Pubspec(
        name=scalars.get("name", ""),
        description=scalars.get("description", ""),
        version=scalars.get("version", ""),
        dependencies=dependencies,
    )


def read_dependencies(lines, i):
    dependencies = {}
    child_indent = None
    current = None
    while i < len(lines):
        line = lines[i]
        if line.strip() and not line.startswith((" ", "\t", "#")):
            break
        i += 1
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if child_indent is None:
            child_indent = indent
        if indent == child_indent:
            name, _, raw = line.strip().partition(":")
            current = name.strip()
            dependencies[current] = strip_value(raw) or "nested"
        elif current and dependencies[current] == "nested":
            dependencies[current] = line.strip().partition(":")[0].strip()
    return i, dependencies


def split_version(version):
    name, _, build = version.partition("+")
    return name, build
