"""Read only the short, bundled Markdown cards registered by the application."""

import sys
from functools import lru_cache
from pathlib import Path


# Only these application handlers choose a scope, destination and execution mode.
# A Markdown instruction cannot grant a new tool or change its permissions.
_HANDLERS = {
    "product.help": ("global", "local"),
    "product.status": ("global", "local"),
    "library.search": ("library", "local"),
    "note.qa": ("source", "configured_model_or_extract"),
    "note.summary": ("source", "configured_model_or_extract"),
    "note.outline": ("source", "local"),
    "study.quiz": ("source", "configured_model_or_extract"),
    "general.chat": ("conversation", "configured_model"),
}


@lru_cache(maxsize=len(_HANDLERS))
def skill_card(skill_id: str) -> dict:
    """Read LN's fixed subset of SKILL.md with two single-line YAML fields."""
    scope, execution = _HANDLERS[skill_id]
    slug = skill_id.replace(".", "-")
    # PyInstaller can load Python from the PYZ while both desktop specs put
    # the application data tree under _internal/backend/app.
    bundle = getattr(sys, "_MEIPASS", None)
    root = Path(bundle) / "backend/app" if bundle else Path(__file__).parent
    path = root / "skills" / slug / "SKILL.md"
    text = path.read_text(encoding="utf-8").strip()
    front, title, example, guide = text.split("\n\n", 3)
    lines = front.splitlines()
    if (
        len(lines) != 4
        or lines[0] != "---"
        or lines[-1] != "---"
        or lines[1] != f"name: {slug}"
        or not lines[2].startswith("description: ")
        or not title.startswith("# ")
        or not example.startswith("> ")
    ):
        raise ValueError(f"Invalid bundled skill card: {slug}")
    return {
        "id": skill_id, "name": title[2:].strip(), "description": lines[2].removeprefix("description: ").strip(),
        "scope": scope, "execution": execution, "requires_source": scope == "source",
        "slug": slug, "example": example[2:].strip(), "guide": guide.strip(),
    }


def registered_skills() -> list[dict]:
    # Keep prompts out of history and the route response.
    return [
        {key: value for key, value in skill_card(skill_id).items() if key not in {"example", "guide", "slug"}}
        for skill_id in _HANDLERS
    ]
