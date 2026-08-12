from pathlib import Path

import pytest
import yaml


@pytest.fixture()
def repo_root() -> Path:
    return Path(__file__).parents[3]


@pytest.fixture()
def skill_frontmatter(repo_root: Path) -> dict:
    text = (repo_root / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, raw, _ = text.split("---", 2)
    return yaml.safe_load(raw)


def test_required_root_files_exist(repo_root: Path) -> None:
    required = {
        "SKILL.md",
        "README.md",
        "README.en.md",
        "AGENTS.md",
        "CLAUDE.md",
        "HERMES.md",
        "OPENCLAW.md",
        "skill.json",
        "LICENSE",
    }
    assert required <= {p.name for p in repo_root.iterdir()}


def test_skill_metadata_declares_community_identity(skill_frontmatter) -> None:
    assert skill_frontmatter["name"] == "skill-market-moving-average-width-scanning"
    assert skill_frontmatter["license"] == "GPL-3.0-only"
    assert skill_frontmatter["metadata"]["organization"] == "QuantSkills"
    assert skill_frontmatter["metadata"]["project_type"] == "skill"
