"""As skills descrevem todas as opções do aneta.py e só citam opções que existem."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9_-]*")


def _options(script: Path) -> set[str]:
    tree = ast.parse(script.read_text(encoding="utf-8"))
    return {arg.value for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument"
            for arg in node.args if isinstance(arg, ast.Constant) and str(arg.value).startswith("--")}


def _mentions(text: str) -> set[str]:
    return set(FLAG.findall(text))


def test_aneta_runner_describes_every_aneta_option():
    catalog = (ROOT / ".agents/skills/aneta-runner/SKILL.md").read_text(encoding="utf-8")
    missing = sorted(_options(ROOT / "aneta.py") - _mentions(catalog))
    assert missing == [], f"add these aneta.py options to the aneta-runner catalog: {missing}"


def test_skills_and_agents_cite_only_existing_options():
    known = _options(ROOT / "aneta.py")
    for script in (ROOT / ".agents/skills").glob("*/scripts/*.py"):
        known |= _options(script)
    unknown = {}
    for doc in sorted([*(ROOT / ".agents").rglob("*.md"), ROOT / "AGENTS.md"]):
        flags = _mentions(doc.read_text(encoding="utf-8")) - known
        if flags:
            unknown[str(doc.relative_to(ROOT))] = sorted(flags)
    assert unknown == {}
