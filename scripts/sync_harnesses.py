#!/usr/bin/env python3
"""Generate the per-harness copies of the canonical agents, skills, and rules.

Edit only the canonical sources. This script writes every copy from them:

  AGENTS.md        -> GEMINI.md                 (byte copy)
  .agents/skills/  -> .claude/skills/           (byte copy; Claude Code reads only .claude/skills)
  .agents/agents/  -> .claude/agents/*.md       (byte copy)
                   -> .opencode/agents/*.md     (OpenCode frontmatter)
                   -> .codex/agents/*.toml      (Codex custom-agent TOML)

Antigravity, Codex, OpenCode, and Gemini CLI read .agents/skills directly, and
Antigravity reads .agents/agents directly.

Usage:  python scripts/sync_harnesses.py           # write the stale or missing copies
        python scripts/sync_harnesses.py --check   # report drift only
Exit:   0 in sync | 1 drift found (with --check) or extra files to remove by hand
"""
import argparse
import re
import shutil
import sys
import tomllib
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
IGNORED_NAMES = {"__pycache__", ".DS_Store"}
IGNORED_SUFFIXES = (".pyc", ".swp", ".swo", "~")  # bytecode and editor files
FRONTMATTER = re.compile(r"---\n(.*?\n)---(?:\n|\Z)(.*)", re.DOTALL)
# Agent Skills spec: lowercase letters, digits and hyphens, equal to the folder name.
SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Codex instructions keep the historical ASCII forms of these symbols.
CODEX_SYMBOLS = {"→": "->", "—": "--", "✅": "[x]", "🔄": "[~]", "⏳": "[ ]", "─": "-"}
ADAPTER_DIRS = {".claude/agents": "*.md", ".opencode/agents": "*.md", ".codex/agents": "*.toml"}


def _read_frontmatter(path: Path) -> tuple[dict, str]:
    match = FRONTMATTER.fullmatch(path.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"{path}: the file must start with a YAML frontmatter between '---' lines")
    meta = yaml.safe_load(match.group(1)) or {}
    if not isinstance(meta, dict):
        raise ValueError(f"{path}: the frontmatter must be a mapping")
    return meta, match.group(2)


def _read_agent(path: Path) -> tuple[dict, str]:
    meta, body = _read_frontmatter(path)
    for key in ("name", "description"):
        if not meta.get(key):
            raise ValueError(f"{path}: frontmatter needs '{key}'")
    if meta["name"] != path.stem:
        raise ValueError(f"{path}: name '{meta['name']}' differs from the file name")
    for key in ("skills", "agents"):
        items = meta.get(key, [])
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            raise ValueError(f"{path}: '{key}' must be a list of names")
    return meta, body


def _check_skill(folder: Path) -> None:
    if not SKILL_NAME.fullmatch(folder.name):
        raise ValueError(f"{folder}: skill folder names use lowercase letters, digits and hyphens")
    meta, _ = _read_frontmatter(folder / "SKILL.md")
    if meta.get("name") != folder.name:
        raise ValueError(f"{folder}/SKILL.md: name '{meta.get('name')}' differs from the folder name")


def _one_line(text: str) -> str:
    # Both adapters store the description in a double-quoted string, where '\' escapes.
    return " ".join(str(text).split()).replace("\\", "\\\\").replace('"', "'")


def _appendix(meta: dict) -> str:
    # OpenCode and Codex have no frontmatter field for these lists.
    sections = [("Skills used", meta.get("skills")), ("Agents dispatched", meta.get("agents"))]
    return "".join(f"\n## {title}\n" + "".join(f"- {item}\n" for item in items)
                   for title, items in sections if items)


def opencode_agent(meta: dict, body: str) -> str:
    mode = "primary" if meta.get("agents") else "subagent"
    header = (f'description: "{_one_line(meta["description"])}"\nmode: {mode}\n'
              "permission:\n  edit: allow\n  bash: allow\n")
    try:
        yaml.safe_load(header)
    except yaml.YAMLError as error:
        raise ValueError(f"agent {meta['name']}: invalid OpenCode frontmatter: {error}") from error
    return f"---\n{header}---\n{body}{_appendix(meta)}"


def codex_agent(meta: dict, body: str) -> str:
    instructions = body.lstrip("\n") + _appendix(meta)
    for symbol, ascii_form in CODEX_SYMBOLS.items():
        instructions = instructions.replace(symbol, ascii_form)
    if '"""' in instructions:
        raise ValueError(f"agent {meta['name']}: instructions cannot contain '\"\"\"'")
    escaped = instructions.replace("\\", "\\\\")
    text = (f'name = "{meta["name"]}"\ndescription = "{_one_line(meta["description"])}"\n\n'
            f'developer_instructions = """\n{escaped}"""\n')
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"agent {meta['name']}: invalid Codex TOML: {error}") from error
    return text


def _is_ignored(path: Path) -> bool:
    return any(part in IGNORED_NAMES or part.endswith(IGNORED_SUFFIXES) for part in path.parts)


def expected_outputs(root: Path) -> dict[Path, tuple[bytes, Path | None]]:
    """Map each generated path to its content and, for byte copies, its source file."""
    outputs: dict[Path, tuple[bytes, Path | None]] = {}
    rules = root / "AGENTS.md"
    outputs[root / "GEMINI.md"] = (rules.read_bytes(), rules)

    skills = root / ".agents/skills"
    for folder in sorted(path for path in skills.iterdir()
                         if path.is_dir() and not _is_ignored(path.relative_to(skills))):
        _check_skill(folder)
    for source in sorted(skills.rglob("*")):
        if _is_ignored(source.relative_to(skills)):
            continue
        if source.is_symlink():
            # rglob does not enter linked folders, so their files would be lost.
            raise ValueError(f"{source}: symbolic links are not supported; copy the files")
        if source.is_file():
            outputs[root / ".claude/skills" / source.relative_to(skills)] = (source.read_bytes(), source)

    for source in sorted((root / ".agents/agents").glob("*.md")):
        meta, body = _read_agent(source)
        outputs[root / ".claude/agents" / source.name] = (source.read_bytes(), source)
        outputs[root / ".opencode/agents" / source.name] = (opencode_agent(meta, body).encode("utf-8"), None)
        outputs[root / ".codex/agents" / f"{source.stem}.toml"] = (codex_agent(meta, body).encode("utf-8"), None)
    return outputs


def _extra_files(root: Path, expected: dict) -> list[Path]:
    candidates = [path for path in (root / ".claude/skills").rglob("*")
                  if path.is_file() and not _is_ignored(path.relative_to(root))]
    for folder, pattern in ADAPTER_DIRS.items():
        candidates += (root / folder).glob(pattern)
    return sorted(path for path in candidates if path not in expected)


def _is_current(path: Path, content: bytes, source: Path | None) -> bool:
    if not path.exists() or path.read_bytes() != content:
        return False
    # A byte copy also keeps the executable bit of its source (e.g. ensure_env.sh).
    return source is None or (path.stat().st_mode & 0o111) == (source.stat().st_mode & 0o111)


def find_drift(root: Path = REPO_ROOT) -> list[str]:
    """Return one 'missing:', 'stale:', or 'extra:' line per copy out of sync."""
    expected = expected_outputs(root)
    drift = []
    for path, (content, source) in expected.items():
        if not path.exists():
            drift.append(f"missing: {path.relative_to(root)}")
        elif not _is_current(path, content, source):
            drift.append(f"stale: {path.relative_to(root)}")
    drift += [f"extra: {path.relative_to(root)}" for path in _extra_files(root, expected)]
    return drift


def write_outputs(root: Path = REPO_ROOT) -> list[str]:
    """Write the missing or stale copies and return the drift that remains."""
    for path, (content, source) in expected_outputs(root).items():
        if _is_current(path, content, source):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if source is not None:
            shutil.copymode(source, path)
        print(f"updated: {path.relative_to(root)}")
    return find_drift(root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    args = parser.parse_args()
    drift = find_drift() if args.check else write_outputs()
    for line in drift:
        print(line)
    if drift and not args.check:
        print("Remove the extra files by hand, or add their sources under .agents/.", file=sys.stderr)
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
