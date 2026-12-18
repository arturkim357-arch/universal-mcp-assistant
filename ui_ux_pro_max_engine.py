"""MCP adapter for the bundled UI/UX Pro Max local knowledge base."""
import importlib
import json
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent / "skills" / "ui-ux-pro-max"
SCRIPTS_DIR = SKILL_ROOT / "scripts"


def _load_modules():
    if not SCRIPTS_DIR.is_dir():
        raise RuntimeError("UI/UX Pro Max skill files are missing from the deployment.")
    scripts = str(SCRIPTS_DIR)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    core = importlib.import_module("core")
    design_system = importlib.import_module("design_system")
    return core, design_system


def register_ui_ux_pro_max_tools(mcp):
    @mcp.tool()
    def ui_ux_pro_max_search(
        query: str,
        domain: str = "",
        stack: str = "",
        max_results: int = 5,
    ) -> str:
        """Search the bundled UI/UX Pro Max catalog for styles, colors, UX, charts, typography, icons or stack guidance.

        Use this before making frontend design decisions. Set either domain or stack, not both.
        """
        query = (query or "").strip()
        if len(query) < 2:
            return "Введите поисковый запрос минимум из двух символов."
        domain = (domain or "").strip().lower()
        stack = (stack or "").strip().lower()
        if domain and stack:
            return "Укажите либо domain, либо stack, но не оба параметра."
        try:
            core, _ = _load_modules()
            limit = max(1, min(int(max_results), 10))
            if stack:
                result = core.search_stack(query, stack, max_results=limit)
            else:
                result = core.search(query, domain=domain or None, max_results=limit)
            return json.dumps(result, ensure_ascii=False, indent=2)
        except Exception as exc:
            return f"UI/UX Pro Max search failed: {type(exc).__name__}: {exc}"

    @mcp.tool()
    def ui_ux_pro_max_design_system(
        query: str,
        project_name: str = "",
        variance: int = 5,
        motion: int = 3,
        density: int = 5,
    ) -> str:
        """Generate a non-persisted design-system recommendation from the UI/UX Pro Max local catalog."""
        query = (query or "").strip()
        if len(query) < 2:
            return "Опишите продукт или интерфейс минимум двумя символами."
        if any(not 1 <= int(v) <= 10 for v in (variance, motion, density)):
            return "Параметры variance, motion и density должны быть в диапазоне 1–10."
        try:
            _, design_system = _load_modules()
            result = design_system.generate_design_system(
                query,
                project_name=(project_name or "").strip() or None,
                output_format="markdown",
                persist=False,
                preview=False,
                variance=int(variance),
                motion=int(motion),
                density=int(density),
            )
            return str(result.get("text") or json.dumps(result, ensure_ascii=False, indent=2))
        except Exception as exc:
            return f"UI/UX Pro Max design-system generation failed: {type(exc).__name__}: {exc}"

    @mcp.tool()
    def ui_ux_pro_max_guide() -> str:
        """Describe UI/UX Pro Max search domains, stack catalogs and integration limits."""
        try:
            core, _ = _load_modules()
            return (
                "UI/UX Pro Max uses a bundled, local BM25 knowledge base.\n"
                "Domains: " + ", ".join(core.CSV_CONFIG) + ".\n"
                "Stacks: " + ", ".join(core.AVAILABLE_STACKS) + ".\n"
                "Tools: ui_ux_pro_max_search, ui_ux_pro_max_design_system.\n"
                "Design-system output is generated in memory; no files are written. "
                "The catalog is a design reference, not a replacement for current framework documentation or accessibility testing."
            )
        except Exception as exc:
            return f"UI/UX Pro Max is not ready: {type(exc).__name__}: {exc}"
