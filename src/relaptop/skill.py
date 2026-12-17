"""`relaptop skill`: a Claude Code skill in the work directory, so an AI assistant knows relaptop's commands and rules.

- .claude/skills/relaptop/SKILL.md: the commands, the safe order, what needs the user's consent. Always rewritten,
  so `relaptop skill` after an upgrade brings it up to date.
- .claude/settings.json: deny rules so the assistant's file tools cannot read or edit the passwords and the SSH key.
  Merged into an existing file; nothing else in it changes.
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

from .config import ConfigError, Workdir

SKILL_PATH = Path(".claude/skills/relaptop/SKILL.md")
SETTINGS_PATH = Path(".claude/settings.json")
PRIVATE = ("**/secrets.env", "**/keys/**", "**/build/installer/**")
DENY = tuple(f"{tool}({p})" for p in PRIVATE for tool in ("Read", "Edit"))


def skill_text() -> str:
    return (resources.files("relaptop") / "data" / "SKILL.md").read_text()


def merged_settings(existing: str | None) -> str:
    data = json.loads(existing) if existing and existing.strip() else {}
    if not isinstance(data, dict):
        raise ConfigError(f"{SETTINGS_PATH} is not a JSON object")
    perms = data.setdefault("permissions", {})
    deny = perms.setdefault("deny", [])
    for rule in DENY:
        if rule not in deny:
            deny.append(rule)
    return json.dumps(data, indent=2) + "\n"


def write(wd: Workdir) -> list[Path]:
    skill = wd.path / SKILL_PATH
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(skill_text())
    settings = wd.path / SETTINGS_PATH
    try:
        text = merged_settings(settings.read_text() if settings.is_file() else None)
    except json.JSONDecodeError as e:
        raise ConfigError(f"{settings} is not valid JSON ({e}); fix or delete it, then run relaptop skill") from e
    settings.write_text(text)
    return [skill, settings]
