"""Read-only catalog of project-installed agent skills for Alice."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLS_ROOT = ROOT / "skills"

SKILL_META = {
    "frontend-slides": {
        "title": "Frontend Slides",
        "description": "Create distinctive, animated HTML presentations; includes style, layout, animation and HTML references.",
        "source": "https://github.com/zarazhangrui/frontend-slides",
        "license": "MIT",
    },
    "ui-ux-pro-max": {
        "title": "UI/UX Pro Max",
        "description": "Searchable local design intelligence for styles, palettes, typography, UX, charts, icons and 23 frontend/mobile stacks.",
        "source": "https://github.com/nextlevelbuilder/ui-ux-pro-max-skill",
        "license": "MIT",
    },
    "impeccable": {
        "title": "Impeccable",
        "description": "Frontend design direction, critique, audit, polish, accessibility, responsive layout and design-system workflows.",
        "source": "https://github.com/pbakaus/impeccable",
        "license": "Apache-2.0",
    },
    "humanizer": {
        "title": "Humanizer",
        "description": "Rewrite AI-sounding prose while preserving meaning, author voice, quotations and factual content.",
        "source": "https://github.com/blader/humanizer",
        "license": "MIT",
    },
    "pptx": {
        "title": "PPTX",
        "description": "Original PowerPoint authoring, editing, evidence, speaker-notes and QA workflow wired to Alice's presentation engine.",
        "source": "Original Universal MCP Assistant workflow",
        "license": "Project-authored",
    },
}


def _skill_dir(name):
    key = (name or "").strip().lower().replace("_", "-").replace(" ", "-")
    aliases = {"frontend": "frontend-slides", "slides": "frontend-slides",
               "uiux": "ui-ux-pro-max", "ui-ux": "ui-ux-pro-max",
               "powerpoint": "pptx"}
    key = aliases.get(key, key)
    if key not in SKILL_META:
        raise ValueError("Неизвестный навык. Используйте list_installed_agent_skills.")
    folder = (SKILLS_ROOT / key).resolve()
    if not folder.is_relative_to(SKILLS_ROOT.resolve()):
        raise ValueError("Недопустимый путь.")
    return key, folder


def register_skill_catalog_tools(mcp):
    @mcp.tool()
    def list_installed_agent_skills() -> str:
        """List the skills installed in this Alice MCP project. Load the matching skill before relevant design, writing or PowerPoint work."""
        lines = ["Установленные навыки Alice (проектный каталог MCP):"]
        for key, meta in SKILL_META.items():
            entry = SKILLS_ROOT / key / "SKILL.md"
            status = "готов" if entry.is_file() else "файл отсутствует"
            lines.append(
                f"- {meta['title']} [{key}] — {status}. {meta['description']} "
                f"Источник: {meta['source']}. Лицензия: {meta['license']}."
            )
        lines.append(
            "Загружайте инструкции через read_installed_agent_skill. "
            "Для UI/UX Pro Max доступны отдельные инструменты поиска по локальной базе. "
            "Для Impeccable и PPTX используйте также соответствующие MCP-инструменты."
        )
        return "\n".join(lines)

    @mcp.tool()
    def read_installed_agent_skill(skill_name: str, reference_path: str = "") -> str:
        """Load a skill's SKILL.md or one of its bundled references. Use before performing the corresponding workflow."""
        try:
            key, folder = _skill_dir(skill_name)
            relative = (reference_path or "SKILL.md").strip().replace("\\", "/")
            if relative.startswith("/") or any(part in ("", ".", "..") for part in relative.split("/")):
                return "Недопустимый путь к файлу навыка."
            target = (folder / relative).resolve()
            if not target.is_relative_to(folder) or not target.is_file():
                return f"Файл навыка не найден: {key}/{relative}"
            if target.suffix.lower() not in {".md", ".css", ".json", ".csv", ".py"}:
                return "Этот тип файла не предоставляется через каталог навыков."
            if target.stat().st_size > 100_000:
                return "Файл слишком велик для загрузки целиком. Используйте специализированный поиск UI/UX Pro Max."
            content = target.read_text(encoding="utf-8")
            return f"# {SKILL_META[key]['title']} — {relative}\n\n{content}"
        except Exception as exc:
            return f"Не удалось загрузить навык: {type(exc).__name__}: {exc}"
