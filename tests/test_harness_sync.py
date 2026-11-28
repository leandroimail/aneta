"""Paridade entre as fontes canônicas (.agents/, AGENTS.md) e as cópias de cada harness."""
import importlib.util
import shutil
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("sync_harnesses", ROOT / "scripts/sync_harnesses.py")
sync = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sync)


@pytest.fixture
def layout(tmp_path):
    """Cópia isolada das fontes canônicas, com as cópias de harness geradas."""
    shutil.copytree(ROOT / ".agents", tmp_path / ".agents",
                    ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    shutil.copy2(ROOT / "AGENTS.md", tmp_path / "AGENTS.md")
    assert sync.write_outputs(tmp_path) == []
    return tmp_path


def test_repository_copies_match_the_canonical_sources():
    # Falhou? Rode: python scripts/sync_harnesses.py
    assert sync.find_drift(ROOT) == []


def test_a_canonical_agent_change_marks_every_adapter_stale(layout):
    canonical = layout / ".agents/agents/slr-search.md"
    canonical.write_text(canonical.read_text(encoding="utf-8") + "\nNew rule.\n", encoding="utf-8")

    assert sync.find_drift(layout) == [
        "stale: .claude/agents/slr-search.md",
        "stale: .opencode/agents/slr-search.md",
        "stale: .codex/agents/slr-search.toml",
    ]


def test_missing_and_extra_skill_copies_are_reported(layout):
    shutil.rmtree(layout / ".claude/skills/slr-bibliometry")
    (layout / ".claude/skills/obsolete").mkdir()
    (layout / ".claude/skills/obsolete/SKILL.md").write_text("old", encoding="utf-8")
    (layout / "GEMINI.md").write_text("old rules", encoding="utf-8")

    drift = sync.find_drift(layout)

    assert "missing: .claude/skills/slr-bibliometry/SKILL.md" in drift
    assert "extra: .claude/skills/obsolete/SKILL.md" in drift
    assert "stale: GEMINI.md" in drift


def test_skill_copy_keeps_the_executable_bit(layout):
    script = Path(".claude/skills/aneta-runner/scripts/ensure_env.sh")
    (layout / script).chmod(0o644)

    assert sync.find_drift(layout) == [f"stale: {script}"]
    sync.write_outputs(layout)
    assert (layout / script).stat().st_mode & 0o111


def test_adapters_carry_the_canonical_metadata(layout):
    for canonical in sorted((layout / ".agents/agents").glob("*.md")):
        meta, _ = sync._read_agent(canonical)
        codex = tomllib.loads((layout / ".codex/agents" / f"{canonical.stem}.toml").read_text(encoding="utf-8"))
        opencode_text = (layout / ".opencode/agents" / canonical.name).read_text(encoding="utf-8")
        opencode = yaml.safe_load(opencode_text.split("---\n")[1])

        # Codex só aceita name, description e developer_instructions como campos obrigatórios.
        assert set(codex) == {"name", "description", "developer_instructions"}
        assert codex["name"] == canonical.stem
        assert opencode["mode"] == ("primary" if meta.get("agents") else "subagent")
        for skill in meta.get("skills", []):
            assert f"- {skill}\n" in codex["developer_instructions"]
            assert (layout / ".claude/skills" / skill / "SKILL.md").exists()


def test_adapters_escape_backslashes_and_quotes():
    meta = {"name": "demo", "description": 'Match \\d+ in "C:\\temp"'}

    codex = tomllib.loads(sync.codex_agent(meta, "\nUse C:\\path → done\n"))
    opencode = yaml.safe_load(sync.opencode_agent(meta, "\nBody\n").split("---\n")[1])

    assert codex["description"] == opencode["description"] == "Match \\d+ in 'C:\\temp'"
    assert codex["developer_instructions"] == "Use C:\\path -> done\n"


@pytest.mark.parametrize("body", ['Quote """ here', "Form feed \x0c here"])
def test_codex_rejects_instructions_that_toml_cannot_hold(body):
    with pytest.raises(ValueError, match="demo"):
        sync.codex_agent({"name": "demo", "description": "Demo"}, body)


@pytest.mark.parametrize("header, message", [
    ("name: slr-search\ndescription: Demo\nskills: slr-status\n", "list of names"),
    ("name: other\ndescription: Demo\n", "differs from the file name"),
])
def test_invalid_agent_frontmatter_is_rejected(tmp_path, header, message):
    path = tmp_path / "slr-search.md"
    path.write_text(f"---\n{header}---\nBody\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        sync._read_agent(path)


def test_frontmatter_without_body_or_final_newline_is_read(tmp_path):
    path = tmp_path / "slr-search.md"
    path.write_text("---\nname: slr-search\ndescription: Demo\n---", encoding="utf-8")
    assert sync._read_agent(path) == ({"name": "slr-search", "description": "Demo"}, "")


def test_editor_files_are_not_copied(layout):
    (layout / ".agents/skills/slr-status/.SKILL.md.swp").write_text("swap", encoding="utf-8")
    (layout / ".agents/skills/slr-status/SKILL.md~").write_text("backup", encoding="utf-8")
    assert sync.find_drift(layout) == []


def test_skill_folder_must_match_its_name(layout):
    (layout / ".agents/skills/slr-status").rename(layout / ".agents/skills/SLR-Status")
    with pytest.raises(ValueError, match="lowercase"):
        sync.find_drift(layout)


def test_linked_skill_folder_is_rejected(layout, tmp_path_factory):
    shared = tmp_path_factory.mktemp("shared") / "shared-skill"
    shutil.copytree(layout / ".agents/skills/slr-status", shared)
    skill = shared / "SKILL.md"
    skill.write_text(skill.read_text(encoding="utf-8").replace("name: slr-status", "name: shared-skill", 1),
                     encoding="utf-8")
    (layout / ".agents/skills/shared-skill").symlink_to(shared, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic links"):
        sync.find_drift(layout)
