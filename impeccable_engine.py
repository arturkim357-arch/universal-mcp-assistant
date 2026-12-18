"""Impeccable-inspired design review tools for presentation and visual-system workflows.

This is an MCP-native adaptation of design-review principles from
https://github.com/pbakaus/impeccable (Apache-2.0), not a bundled copy of
the upstream installer or its complete skill runtime.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any

MAX_INPUT_CHARS = 300_000
LAYOUTS = {
    "section", "statement", "bullets", "cards", "grid", "split",
    "comparison", "process", "timeline", "roadmap", "diagram", "agenda",
    "quote", "stats", "big_number", "hero", "image_text", "callout",
    "chart", "table", "matrix", "references", "closing",
}
THEMES = {
    "clinical", "medical_dark", "academic", "tech", "editorial", "swiss",
    "midnight", "minimal", "vibrant", "dark", "neon", "luxury",
    "blueprint", "pastel", "organic", "sunset", "brutalist",
}


def _parse_slides(slides_json: str) -> list[dict[str, Any]]:
    if not isinstance(slides_json, str) or not slides_json.strip():
        raise ValueError("slides_json должен быть непустой JSON-строкой.")
    if len(slides_json) > MAX_INPUT_CHARS:
        raise ValueError(f"slides_json превышает лимит {MAX_INPUT_CHARS} символов.")
    try:
        slides = json.loads(slides_json)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Некорректный JSON: {exc.msg}; строка {exc.lineno}, столбец {exc.colno}."
        ) from exc
    if not isinstance(slides, list):
        raise ValueError("Корневой элемент slides_json должен быть массивом слайдов.")
    if len(slides) > 60:
        raise ValueError("Допускается не более 60 содержательных слайдов.")
    if any(not isinstance(slide, dict) for slide in slides):
        raise ValueError("Каждый элемент массива должен быть объектом слайда.")
    return slides


def audit_slides(slides: list[dict[str, Any]], design: str = "auto") -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    layouts = Counter(str(s.get("type", "bullets")).lower() for s in slides)
    if design not in THEMES and design != "auto":
        findings.append({"severity": "warning", "code": "unknown_theme",
                         "message": f"Тема '{design}' не входит в каталог генератора."})
    if len(slides) < 5:
        findings.append({"severity": "info", "code": "short_deck",
                         "message": "Короткая презентация: проверьте, достаточно ли раскрыта тема."})
    if len(slides) > 1 and len(layouts) <= 2:
        findings.append({"severity": "warning", "code": "low_layout_variety",
                         "message": "Используется не более двух типов композиций; добавьте визуальный ритм."})
    repeated = [name for name, count in layouts.items() if count >= 5]
    if repeated:
        findings.append({"severity": "warning", "code": "layout_repetition",
                         "message": "Часто повторяются композиции: " + ", ".join(repeated) + "."})
    for index, slide in enumerate(slides, 1):
        heading = str(slide.get("heading", "")).strip()
        if not heading:
            findings.append({"severity": "warning", "code": "missing_heading",
                             "message": f"Слайд {index}: отсутствует заголовок."})
        elif len(heading) > 90:
            findings.append({"severity": "info", "code": "long_heading",
                             "message": f"Слайд {index}: заголовок длинный ({len(heading)} символов)."})
        layout = str(slide.get("type", "bullets")).lower()
        if layout not in LAYOUTS:
            findings.append({"severity": "warning", "code": "unknown_layout",
                             "message": f"Слайд {index}: неизвестная композиция '{layout}'."})
        bullets = slide.get("bullets")
        if isinstance(bullets, list) and len(bullets) > 6:
            findings.append({"severity": "warning", "code": "dense_bullets",
                             "message": f"Слайд {index}: {len(bullets)} пунктов; сократите или разделите."})
        if isinstance(bullets, list) and any(len(str(x)) > 180 for x in bullets):
            findings.append({"severity": "warning", "code": "long_bullet",
                             "message": f"Слайд {index}: один или несколько пунктов слишком длинные."})
        if layout in {"cards", "grid"}:
            cells = slide.get("columns", [])
            if not cells:
                bullets_for_cards = slide.get("bullets", [])
                cells = bullets_for_cards
            if len(cells) > 6:
                findings.append({"severity": "error", "code": "too_many_cards",
                                 "message": f"Слайд {index}: {len(cells)} элементов в карточной композиции. Генератор поддерживает максимум 6; разделите материал без потери пунктов."})
            elif len(cells) in (4, 5, 6):
                findings.append({"severity": "info", "code": "adaptive_card_grid",
                                 "message": f"Слайд {index}: {len(cells)} карточек будут разложены в адаптивную сетку, а не в узкие колонки."})

        if layout in {"process", "timeline", "roadmap", "agenda", "diagram"}:
            steps = slide.get("steps", slide.get("bullets", []))
            if not isinstance(steps, list) or not steps:
                findings.append({"severity": "error", "code": "missing_process_steps",
                                 "message": f"Слайд {index}: для алгоритма нужен непустой список steps."})
            elif len(steps) > 8:
                findings.append({"severity": "error", "code": "too_many_process_steps",
                                 "message": f"Слайд {index}: {len(steps)} шагов. Разделите алгоритм на слайды, не сокращая смысл."})
            else:
                labels = [
                    (" ".join(str(step.get(k, "")) for k in ("title", "text")) if isinstance(step, dict) else str(step))
                    for step in steps
                ]
                requires_grid = (
                    len(steps) > 4
                    or any(len(word) > 17 for label in labels for word in label.split())
                    or any(len(label) > 38 for label in labels)
                )
                if requires_grid:
                    findings.append({"severity": "info", "code": "adaptive_process_grid",
                                     "message": f"Слайд {index}: длинный алгоритм будет автоматически перестроен в широкую двухколоночную схему."})

        if layout == "closing":
            visible_takeaways = (
                slide.get("takeaways") or slide.get("key_points") or
                slide.get("bullets") or slide.get("subtitle")
            )
            speaker_notes = str(slide.get("notes") or slide.get("speaker_notes") or "").strip()
            if not visible_takeaways and not speaker_notes:
                findings.append({"severity": "error", "code": "empty_closing",
                                 "message": f"Слайд {index}: заключение пустое. Добавьте takeaways/bullets или содержательные заметки, из которых можно извлечь итог."})

        if layout == "references":
            references = slide.get("references", slide.get("bullets", []))
            if not isinstance(references, list) or not references:
                findings.append({"severity": "error", "code": "empty_references",
                                 "message": f"Слайд {index}: список литературы пуст."})
            elif len(references) > 6:
                findings.append({"severity": "error", "code": "too_many_references",
                                 "message": f"Слайд {index}: {len(references)} ссылок; разделите их на страницы по 6, чтобы сохранить читаемость."})

        if layout == "chart":
            chart = slide.get("chart", slide.get("data", {}))
            if not isinstance(chart, dict) or not chart.get("categories") or not chart.get("series"):
                findings.append({"severity": "error", "code": "invalid_chart",
                                 "message": f"Слайд {index}: у графика отсутствуют категории или ряды данных."})
        if layout == "table":
            headers, rows = slide.get("headers"), slide.get("rows")
            if not isinstance(headers, list) or not headers or not isinstance(rows, list):
                findings.append({"severity": "error", "code": "invalid_table",
                                 "message": f"Слайд {index}: таблица должна содержать headers и rows."})
            elif any(not isinstance(row, list) or len(row) != len(headers) for row in rows):
                findings.append({"severity": "error", "code": "table_shape_mismatch",
                                 "message": f"Слайд {index}: число ячеек в строке не совпадает с числом заголовков."})
        if not slide.get("notes") and not slide.get("speaker_notes"):
            findings.append({"severity": "info", "code": "missing_speaker_notes",
                             "message": f"Слайд {index}: нет заметок докладчика."})
        if not slide.get("source") and not slide.get("sources") and layout not in {"cover", "section", "statement", "closing"}:
            findings.append({"severity": "info", "code": "missing_source",
                             "message": f"Слайд {index}: проверьте, требуется ли ссылка на источник."})
    errors = sum(x["severity"] == "error" for x in findings)
    warnings = sum(x["severity"] == "warning" for x in findings)
    return {
        "slide_count": len(slides),
        "layout_distribution": dict(layouts),
        "score": max(0, 100 - errors * 20 - warnings * 7 - sum(x["severity"] == "info" for x in findings) * 2),
        "summary": {"errors": errors, "warnings": warnings,
                    "suggestions": sum(x["severity"] == "info" for x in findings)},
        "findings": findings,
        "disclaimer": "Автоматическая эвристическая проверка композиции и структуры. Она не оценивает достоверность содержания и не заменяет визуальную проверку готового PPTX.",
    }


def register_impeccable_tools(mcp) -> None:
    @mcp.tool()
    def impeccable_design_system(target: str = "presentation", theme: str = "auto") -> str:
        """Возвращает практические правила дизайна для презентаций, интерфейсов или документов."""
        target_name = (target or "presentation").strip().lower()
        theme_name = (theme or "auto").strip().lower()
        if target_name not in {"presentation", "interface", "document"}:
            return "target должен быть presentation, interface или document."
        if theme_name not in THEMES and theme_name != "auto":
            return "Неизвестная тема. Доступные темы: " + ", ".join(sorted(THEMES))
        rules = [
            "Иерархия: один главный тезис на экран; заголовок сообщает вывод, а не только тему.",
            "Сетка: единые поля и интервалы; выравнивайте элементы по общей системе направляющих.",
            "Типографика: не более двух семейств шрифтов; ограниченная шкала размеров; читаемость важнее декоративности.",
            "Цвет: нейтральная основа, один основной акцент и один вспомогательный; проверяйте контраст.",
            "Пространство: оставляйте свободное место; не заполняйте каждый участок холста.",
            "Ритм: чередуйте текстовые, диаграммные, сравнительные и полноформатные композиции.",
            "Содержимое: заменяйте общие фразы конкретными выводами, доказательствами и подписями.",
            "Доступность: не передавайте смысл только цветом; сохраняйте достаточный размер текста и контраст.",
            "Финальная проверка: просмотрите экспортированные слайды в режиме показа; автоматический аудит не обнаруживает все визуальные дефекты.",
        ]
        return json.dumps({"target": target_name, "theme": theme_name,
                           "rules": rules,
                           "source": "Impeccable-inspired adaptation; upstream: https://github.com/pbakaus/impeccable"},
                          ensure_ascii=False, indent=2)

    @mcp.tool()
    def impeccable_design_audit(slides_json: str, design: str = "auto") -> str:
        """Проверяет JSON слайдов на структурные и композиционные проблемы до сборки PPTX."""
        try:
            slides = _parse_slides(slides_json)
            return json.dumps(audit_slides(slides, design), ensure_ascii=False, indent=2)
        except ValueError as exc:
            return json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False, indent=2)

    @mcp.tool()
    def impeccable_design_critique(slides_json: str, design: str = "auto") -> str:
        """Даёт приоритетный список улучшений композиции, плотности и разнообразия слайдов."""
        try:
            report = audit_slides(_parse_slides(slides_json), design)
        except ValueError as exc:
            return json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False, indent=2)
        priority = {"error": 0, "warning": 1, "info": 2}
        report["findings"].sort(key=lambda item: priority.get(item["severity"], 3))
        report["next_step"] = (
            "Сначала исправьте ошибки структуры, затем предупреждения плотности и повторов, "
            "после этого проверьте слайды визуально в PowerPoint."
        )
        return json.dumps(report, ensure_ascii=False, indent=2)

    @mcp.tool()
    def impeccable_design_polish(slides_json: str, design: str = "auto") -> str:
        """Формирует адресные рекомендации по полировке дизайна, не переписывая данные молча."""
        try:
            slides = _parse_slides(slides_json)
            report = audit_slides(slides, design)
        except ValueError as exc:
            return json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False, indent=2)
        actions = []
        for finding in report["findings"]:
            actions.append({
                "priority": "high" if finding["severity"] in {"error", "warning"} else "normal",
                "issue": finding["code"],
                "instruction": finding["message"],
            })
        return json.dumps({
            "slide_count": len(slides),
            "theme": design,
            "polish_actions": actions,
            "preserve": ["фактический смысл", "числа и единицы измерения", "источники", "клинические оговорки"],
            "note": "Инструмент выдаёт рекомендации и не изменяет исходный JSON. Применяйте правки с сохранением фактов и ссылок.",
        }, ensure_ascii=False, indent=2)
