"""Professional, editable PowerPoint generation for the Universal MCP Assistant.

The module uses python-pptx only. It does not call paid model APIs.
"""
from __future__ import annotations

import ipaddress
import json
import math
import os
import re
import socket
import uuid
from datetime import datetime, timezone, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse, quote


PRESENTATIONS_DIR = Path("/tmp/universal-mcp-presentations")
PRESENTATIONS_DIR.mkdir(parents=True, exist_ok=True)
PUBLIC_BASE_URL = os.environ.get(
    "PUBLIC_BASE_URL",
    "https://universal-mcp-assistant.onrender.com",
).rstrip("/")
MAX_SLIDES = 60
MAX_JSON_CHARS = 300_000
MAX_IMAGE_BYTES = 8_000_000

PALETTES = {
    "midnight": {"bg":"101827","panel":"1B2940","accent":"62D6C7","accent2":"8DA8FF","text":"F4F7FC","muted":"AAB7CA","white":"FFFFFF"},
    "clinical": {"bg":"F3F7FA","panel":"FFFFFF","accent":"087E8B","accent2":"65A9C0","text":"173042","muted":"607789","white":"FFFFFF"},
    "medical_dark": {"bg":"0B1924","panel":"142A38","accent":"35D0BA","accent2":"70A7E8","text":"F1F7FA","muted":"A9C0CC","white":"FFFFFF"},
    "academic": {"bg":"F7F7F3","panel":"EBECE7","accent":"244C6A","accent2":"A66B42","text":"202D36","muted":"68747B","white":"FFFFFF"},
    "tech": {"bg":"0B1020","panel":"171F35","accent":"7CFFCB","accent2":"7EA6FF","text":"F4F7FF","muted":"A9B6CF","white":"FFFFFF"},
    "editorial": {"bg":"F4F0E9","panel":"E8E0D4","accent":"B34C35","accent2":"283D3B","text":"222421","muted":"77766F","white":"FFFFFF"},
    "minimal": {"bg":"FAFAF8","panel":"F0F0EC","accent":"252525","accent2":"8A8A83","text":"202020","muted":"777777","white":"FFFFFF"},
    "vibrant": {"bg":"17152E","panel":"28234A","accent":"FF6B6B","accent2":"FFD166","text":"FFFFFF","muted":"C4C1DC","white":"FFFFFF"},
    "dark": {"bg":"111315","panel":"22272B","accent":"C2F970","accent2":"77B7FF","text":"F5F7F7","muted":"A8B0B3","white":"FFFFFF"},
    "neon": {"bg":"101018","panel":"202033","accent":"B8FF3B","accent2":"FF4FD8","text":"F7F5FF","muted":"B7B2CC","white":"FFFFFF"},
    "swiss": {"bg":"F7F7F4","panel":"E9E9E3","accent":"E53935","accent2":"1D3557","text":"171717","muted":"666666","white":"FFFFFF"},
    "pastel": {"bg":"F7F2F8","panel":"FFFFFF","accent":"9B7EBD","accent2":"78A6A3","text":"302B36","muted":"77717D","white":"FFFFFF"},
    "luxury": {"bg":"171513","panel":"29231F","accent":"D6B77A","accent2":"B7A99A","text":"F5EFE6","muted":"B8ACA0","white":"FFFFFF"},
    "blueprint": {"bg":"102A43","panel":"173B5E","accent":"4DD0E1","accent2":"F4D35E","text":"F1F7FC","muted":"B4C9D8","white":"FFFFFF"},
    "sunset": {"bg":"24172D","panel":"3A2441","accent":"FF8A5B","accent2":"FFC857","text":"FFF7F0","muted":"D8BFC0","white":"FFFFFF"},
    "organic": {"bg":"F1F0E6","panel":"E2E5D5","accent":"557A46","accent2":"C17C54","text":"263326","muted":"707B68","white":"FFFFFF"},
    "brutalist": {"bg":"F2F0E8","panel":"E5E1D6","accent":"FF3B30","accent2":"222222","text":"111111","muted":"5D5D5D","white":"FFFFFF"},
}

LAYOUTS = [
    "section", "statement", "bullets", "cards", "grid", "split", "comparison",
    "process", "timeline", "roadmap", "diagram", "agenda", "quote", "stats",
    "big_number", "hero", "image_text", "callout", "chart", "table", "matrix",
    "references", "closing",
]


def _pick_design(title: str, design: str) -> str:
    requested = (design or "auto").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "medical": "clinical",
        "healthcare": "clinical",
        "medicine": "clinical",
        "research": "academic",
        "scientific": "academic",
        "programming": "tech",
        "coding": "tech",
        "software": "tech",
        "corporate": "swiss",
        "modern": "midnight",
        "clinical_editorial": "clinical",
    }
    requested = aliases.get(requested, requested)
    if requested == "auto":
        topic = title.lower()
        if any(word in topic for word in ("мед", "клинич", "уролог", "диагност", "пациент", "анатом", "хирург")):
            return "clinical"
        if any(word in topic for word in ("наук", "исслед", "диссертац", "конференц", "обзор литературы")):
            return "academic"
        if any(word in topic for word in ("программ", "код", "разработ", "software", "python", "api", "алгоритм", "данные")):
            return "tech"
        if any(word in topic for word in ("бренд", "мода", "дизайн", "искусств", "креатив")):
            return "editorial"
        return "swiss"
    if requested not in PALETTES:
        raise ValueError("Неизвестный дизайн. Вызовите list_presentation_designs.")
    return requested


def _rgb(value):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(value)


def _fit_font_size(text, width_in, height_in, requested_size, margin_in):
    """Conservative text-fit estimate; reduce font only to a readable floor."""
    import textwrap

    minimum = 11.0 if requested_size >= 13 else (10.0 if requested_size >= 10 else 7.0)
    value = str(text)
    available_width = max(1.0, width_in * 72 - margin_in * 144)
    available_height = max(1.0, height_in * 72 - margin_in * 144)
    words = re.findall(r"\S+", value)
    for candidate in [requested_size - step * 0.5 for step in range(
            int(max(0, (requested_size - minimum) * 2)) + 1)]:
        if candidate < minimum:
            continue
        # Never split an intact word to make a text box appear to fit.
        if any(len(word) * candidate * 0.62 > available_width for word in words):
            continue
        chars_per_line = max(1, int(available_width / (candidate * 0.56)))
        line_count = 0
        for paragraph in value.split("\n"):
            wrapped = textwrap.wrap(
                paragraph, width=chars_per_line, break_long_words=False,
                break_on_hyphens=False, replace_whitespace=False,
            )
            line_count += max(1, len(wrapped))
        max_lines = max(1, int(available_height / (candidate * 1.22)))
        if line_count <= max_lines:
            return candidate
    raise ValueError(
        f"Текст не помещается в блок {width_in:.2f}×{height_in:.2f} дюйма "
        f"даже при минимальном читаемом размере {minimum:g} pt. Сократите текст или увеличьте блок."
    )


def _add_text(slide, text, x, y, w, h, size=18, color="202020", bold=False,
              font="Aptos", align=None, valign=None, margin=0.06, italic=False):
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
    from pptx.util import Inches, Pt

    actual_size = _fit_font_size(text, w, h, float(size), margin)
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = Inches(margin)
    tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign or MSO_ANCHOR.MIDDLE
    para = tf.paragraphs[0]
    para.text = str(text)
    para.alignment = align or PP_ALIGN.LEFT
    para.font.name = font
    para.font.size = Pt(actual_size)
    para.font.bold = bold
    para.font.italic = italic
    para.font.color.rgb = _rgb(color)
    return shape


def _rect(slide, x, y, w, h, fill, rounded=False, line=None):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(fill)
    if line:
        shape.line.color.rgb = _rgb(line)
    else:
        shape.line.fill.background()
    if rounded:
        try:
            shape.adjustments[0] = 0.08
        except Exception:
            pass
    return shape


def _base_slide(prs, palette):
    from pptx.util import Inches

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = _rgb(palette["bg"])
    return slide


def _heading(slide, title, kicker, palette):
    _add_text(slide, str(kicker).upper(), .72, .36, 11.6, .28, 9, palette["accent"], True)
    _add_text(slide, title, .68, .75, 11.9, .88, 27, palette["text"], True, "Aptos Display")


def _add_bullets(slide, bullets, palette, x=.9, y=2.0, w=11.2, h=4.4, size=18):
    from pptx.enum.text import MSO_ANCHOR

    if not isinstance(bullets, list):
        bullets = [str(bullets)]
    if len(bullets) > 7:
        raise ValueError("На одном слайде допускается не более 7 тезисов. Разделите содержимое на несколько слайдов.")
    items = bullets
    if not items:
        return
    row_h = min(.67, h / len(items))
    for index, value in enumerate(items):
        yy = y + index * row_h
        _rect(slide, x, yy + .21, .095, .095, palette["accent"] if index % 2 == 0 else palette["accent2"], rounded=True)
        _add_text(slide, str(value), x + .24, yy, w - .28, row_h - .015, size, palette["text"],
                  valign=MSO_ANCHOR.MIDDLE)


def _add_footer(slide, number, palette, source_text=""):
    from pptx.enum.text import PP_ALIGN

    if source_text:
        _add_text(slide, source_text[:360], .72, 6.73, 11.75, .28, 7.5, palette["muted"],
                  valign=None, margin=.01)
    _add_text(slide, f"{number:02d}", 12.30, 7.06, .48, .22, 9, palette["muted"],
              align=PP_ALIGN.RIGHT, margin=.01)
    _rect(slide, .55, 7.32, 12.05, .012, palette["panel"])


def _source_line(item):
    sources = item.get("sources", item.get("source", ""))
    if isinstance(sources, list):
        value = "Источник: " + " · ".join(str(x) for x in sources[:3])
    else:
        value = ("Источник: " + str(sources)) if sources else ""
    # Full bibliographic records belong on the references slide; keep the footer
    # to one readable line so it cannot collide with the slide number.
    return value if len(value) <= 185 else value[:182].rstrip() + "…"


def _add_notes(slide, item):
    notes = item.get("notes") or item.get("speaker_notes") or ""
    if notes:
        try:
            slide.notes_slide.notes_text_frame.text = str(notes)[:6000]
        except Exception as exc:
            raise RuntimeError(f"Не удалось записать заметки докладчика: {exc}") from exc


def _safe_public_image_url(url):
    parsed = urlparse(str(url))
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Для изображений разрешены только публичные HTTPS-ссылки.")
    if parsed.username or parsed.password:
        raise ValueError("URL изображения не должен содержать логин или пароль.")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443)
    except socket.gaierror as exc:
        raise ValueError("Не удалось определить адрес изображения.") from exc
    for result in addresses:
        address = ipaddress.ip_address(result[4][0])
        if not address.is_global:
            raise ValueError("Ссылка на локальный или непубличный ресурс запрещена.")
    return str(url)


def _add_image(slide, url, x, y, w, h):
    if not url:
        return False
    try:
        import requests
        from PIL import Image

        safe_url = _safe_public_image_url(url)
        response = requests.get(
            safe_url,
            timeout=15,
            allow_redirects=False,
            stream=True,
            headers={"User-Agent": "UniversalMCPAssistant/0.1"},
        )
        response.raise_for_status()
        if not response.headers.get("content-type", "").lower().startswith("image/"):
            return False
        declared = int(response.headers.get("content-length", "0") or 0)
        if declared > MAX_IMAGE_BYTES:
            return False
        chunks = []
        total = 0
        for chunk in response.iter_content(16384):
            total += len(chunk)
            if total > MAX_IMAGE_BYTES:
                return False
            chunks.append(chunk)
        data = b"".join(chunks)
        image = Image.open(BytesIO(data))
        image.verify()
        image = Image.open(BytesIO(data))
        original_ratio = image.width / max(image.height, 1)
        target_ratio = w / h
        picture = slide.shapes.add_picture(BytesIO(data), __import__("pptx").util.Inches(x),
                                           __import__("pptx").util.Inches(y),
                                           width=__import__("pptx").util.Inches(w),
                                           height=__import__("pptx").util.Inches(h))
        if original_ratio > target_ratio:
            crop = (1 - target_ratio / original_ratio) / 2
            picture.crop_left = crop
            picture.crop_right = crop
        elif original_ratio < target_ratio:
            crop = (1 - original_ratio / target_ratio) / 2
            picture.crop_top = crop
            picture.crop_bottom = crop
        return True
    except Exception:
        return False


def _add_chart(slide, item, palette):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Inches, Pt

    chart_data = item.get("chart", item.get("data", {}))
    if not isinstance(chart_data, dict):
        raise ValueError("Для графика передайте объект chart.")
    categories = chart_data.get("categories", [])
    series = chart_data.get("series", [])
    if not isinstance(categories, list) or not categories or len(categories) > 24:
        raise ValueError("График: categories должен содержать от 1 до 24 подписей.")
    if not isinstance(series, list) or not series or len(series) > 5:
        raise ValueError("График: series должен содержать от 1 до 5 наборов данных.")
    normalized = []
    for entry in series:
        if not isinstance(entry, dict):
            raise ValueError("Каждый ряд графика должен быть объектом name/values.")
        values = entry.get("values", [])
        if len(values) != len(categories):
            raise ValueError("Количество значений должно совпадать с количеством категорий.")
        try:
            numeric_values = tuple(float(value) for value in values)
        except (TypeError, ValueError) as exc:
            raise ValueError("Все значения графика должны быть числами.") from exc
        if not all(math.isfinite(value) for value in numeric_values):
            raise ValueError("Значения графика должны быть конечными числами; NaN и бесконечность запрещены.")
        normalized.append((str(entry.get("name", "Ряд данных"))[:60], numeric_values))
    kind = str(chart_data.get("chart_type", "column")).lower()
    kinds = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE_MARKERS,
        "area": XL_CHART_TYPE.AREA,
        "pie": XL_CHART_TYPE.PIE,
        "doughnut": XL_CHART_TYPE.DOUGHNUT,
    }
    if kind not in kinds:
        raise ValueError("Тип графика: column, bar, line, area, pie или doughnut.")
    if kind in ("pie", "doughnut") and len(normalized) > 1:
        normalized = normalized[:1]
    data = CategoryChartData()
    data.categories = [str(category)[:70] for category in categories]
    for name, values in normalized:
        data.add_series(name, values)
    graphic = slide.shapes.add_chart(kinds[kind], Inches(.95), Inches(2.00),
                                     Inches(11.3), Inches(4.45), data)
    chart = graphic.chart
    chart.has_legend = (len(normalized) > 1 or kind in ("pie", "doughnut"))
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)
    if kind not in ("pie", "doughnut"):
        try:
            chart.value_axis.has_major_gridlines = True
            chart.value_axis.tick_labels.font.size = Pt(10)
            chart.category_axis.tick_labels.font.size = Pt(10)
        except Exception:
            pass
    if chart_data.get("show_values"):
        for plot in chart.plots:
            plot.has_data_labels = True
            plot.data_labels.font.size = Pt(10)
    if chart_data.get("caption"):
        _add_text(slide, str(chart_data["caption"]), 1.0, 6.42, 11.0, .24, 9,
                  palette["muted"], valign=MSO_ANCHOR.MIDDLE)


def _add_table(slide, item, palette):
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Inches, Pt

    headers = item.get("headers", [])
    rows = item.get("rows", [])
    if not isinstance(headers, list) or not 1 <= len(headers) <= 7:
        raise ValueError("Таблица: укажите от 1 до 7 заголовков.")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
        raise ValueError("Таблица: укажите от 1 до 10 строк.")
    if any(not isinstance(row, list) or len(row) != len(headers) for row in rows):
        raise ValueError("В каждой строке таблицы должно быть столько ячеек, сколько заголовков.")
    table_shape = slide.shapes.add_table(len(rows) + 1, len(headers),
                                         Inches(.78), Inches(2.0), Inches(11.8), Inches(4.35))
    table = table_shape.table
    width = 11.8 / len(headers)
    for column in table.columns:
        column.width = Inches(width)
    for row_index in range(len(rows) + 1):
        for col_index in range(len(headers)):
            cell = table.cell(row_index, col_index)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(palette["accent"] if row_index == 0 else
                                            (palette["panel"] if row_index % 2 else palette["bg"]))
            cell.margin_left = Inches(.10)
            cell.margin_right = Inches(.10)
            cell.margin_top = Inches(.06)
            cell.margin_bottom = Inches(.06)
            cell.text = str(headers[col_index] if row_index == 0 else rows[row_index - 1][col_index])
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            for paragraph in cell.text_frame.paragraphs:
                paragraph.font.name = "Aptos"
                paragraph.font.size = Pt(11 if row_index else 12)
                paragraph.font.bold = (row_index == 0)
                paragraph.font.color.rgb = _rgb("FFFFFF" if row_index == 0 else palette["text"])


def _add_cover(prs, title, subtitle, design, palette):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    slide = _base_slide(prs, palette)
    _rect(slide, 8.95, 0, 4.38, 7.5, palette["panel"])
    _rect(slide, 9.45, .72, 2.85, .09, palette["accent"])
    _add_text(slide, f"FIELD NOTES  /  {design.upper()}", .78, .62, 7.7, .3, 10,
              palette["accent"], True)
    _add_text(slide, title, .78, 1.55, 7.65, 2.75, 39, palette["text"], True, "Aptos Display")
    if subtitle:
        _add_text(slide, subtitle, .82, 4.48, 7.25, 1.0, 18, palette["muted"])
    _add_text(slide, "IDEA  •  EVIDENCE  •  DESIGN", .82, 6.55, 7.4, .3, 9,
              palette["muted"], True)
    for x, y, diameter, color in [
        (9.55, 1.45, 1.55, palette["accent"]),
        (11.05, 2.55, 1.0, palette["accent2"]),
        (9.92, 3.65, .65, palette["text"]),
        (11.12, 4.55, 1.25, palette["accent"]),
    ]:
        circle = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y),
                                        Inches(diameter), Inches(diameter))
        circle.fill.solid()
        circle.fill.fore_color.rgb = _rgb(color)
        circle.line.fill.background()
    _add_footer(slide, 1, palette)
    return slide


def _render_content_slide(prs, item, number, palette):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.util import Inches

    if not isinstance(item, dict):
        raise ValueError(f"Слайд {number}: ожидался JSON-объект.")
    title = str(item.get("heading", "")).strip()
    kind = str(item.get("type", "bullets")).strip().lower()
    if kind not in LAYOUTS:
        raise ValueError(f"Слайд {number}: неизвестный тип {kind}. Допустимые: {', '.join(LAYOUTS)}.")
    if kind not in ("quote", "stats", "closing", "references") and not title:
        raise ValueError(f"Слайд {number}: укажите heading.")
    if len(title) > 150:
        raise ValueError(f"Слайд {number}: заголовок длиннее 150 символов.")
    kicker = str(item.get("kicker", f"РАЗДЕЛ {number:02d}"))
    slide = _base_slide(prs, palette)

    if kind == "section":
        _rect(slide, 0, 0, .22, 7.5, palette["accent"])
        _add_text(slide, kicker.upper(), .9, 1.55, 10.5, .35, 11, palette["accent"], True)
        _add_text(slide, title, .86, 2.05, 10.8, 2.0, 38, palette["text"], True, "Aptos Display")
        if item.get("subtitle"):
            _add_text(slide, item["subtitle"], .9, 4.35, 9.5, .8, 18, palette["muted"])
    elif kind == "statement":
        _add_text(slide, kicker.upper(), .9, .8, 10.8, .3, 10, palette["accent"], True)
        _add_text(slide, title, .85, 1.5, 11.3, 2.55, 36, palette["text"], True, "Aptos Display")
        if item.get("subtitle"):
            _add_text(slide, item["subtitle"], .9, 4.55, 9.7, .85, 19, palette["muted"])
        _rect(slide, .9, 5.85, 1.35, .08, palette["accent"])
    elif kind in ("cards", "grid"):
        _heading(slide, title, kicker, palette)
        cells = item.get("columns", [])
        if not cells:
            bullets_for_cells = item.get("bullets", [])
            if len(bullets_for_cells) > 6:
                raise ValueError(f"Слайд {number}: карточная композиция поддерживает максимум 6 блоков; не удаляйте пункты, разделите материал.")
            cells = [{"title": f"КЛЮЧ {i+1}", "text": v} for i, v in enumerate(bullets_for_cells)]
        if not cells:
            raise ValueError(f"Слайд {number}: для композиции {kind} нужны columns или bullets.")
        if len(cells) > 6:
            raise ValueError(f"Слайд {number}: в карточной композиции максимум 6 блоков; разделите материал на несколько слайдов.")
        # Three concise items can sit on one row. Four to six items switch to a
        # wider two-column grid so long Russian terms never get squeezed into narrow cards.
        one_row = len(cells) <= 3
        cols = len(cells) if one_row else (2 if len(cells) == 4 else 3)
        rows = math.ceil(len(cells) / cols)
        gap_x = .22
        gap_y = .16
        card_w = (11.9 - gap_x * (cols - 1)) / cols
        card_h = 3.95 if one_row else (4.12 - gap_y * (rows - 1)) / rows
        for j, cell in enumerate(cells):
            if not isinstance(cell, dict):
                cell = {"title": f"ПУНКТ {j+1}", "text": str(cell)}
            col, row = j % cols, j // cols
            x = .72 + col * (card_w + gap_x)
            y = 2.05 + row * (card_h + gap_y)
            _rect(slide, x, y, card_w, card_h, palette["panel"], rounded=True)
            _rect(slide, x + .22, y + .22, .55, .06,
                  palette["accent"] if j % 2 == 0 else palette["accent2"])
            title_h = .40 if one_row else .32
            # Keep a visible vertical gutter between the title and description.
            # With 4–6 cards the compact 2-row grid previously overlapped these
            # text frames by 0.04 in, which the export QA correctly rejected.
            body_y = y + (.92 if one_row else .78)
            body_h = card_h - (1.12 if one_row else .96)
            _add_text(slide, str(cell.get("title", "")), x + .22, y + .38,
                      card_w - .44, title_h, 15 if one_row else 13,
                      palette["text"], True)
            if cell.get("text"):
                _add_text(slide, str(cell.get("text", "")), x + .22, body_y,
                          card_w - .44, max(.42, body_h), 12,
                          palette["muted"], valign=MSO_ANCHOR.TOP)
    elif kind in ("split", "comparison"):
        _heading(slide, title, kicker, palette)
        left = str(item.get("left", ""))
        right = str(item.get("right", ""))
        left_title = str(item.get("left_title", "КОНТЕКСТ" if kind == "split" else "ВАРИАНТ А"))
        right_title = str(item.get("right_title", "ВЫВОД" if kind == "split" else "ВАРИАНТ Б"))
        _rect(slide, .75, 2.05, 5.75, 4.0, palette["panel"], rounded=True)
        _rect(slide, 6.78, 2.05, 5.75, 4.0, palette["panel"], rounded=True)
        _add_text(slide, left_title, 1.05, 2.35, 5.1, .4, 11, palette["accent"], True)
        _add_text(slide, left, 1.05, 2.95, 5.0, 2.55, 18, palette["text"], True, valign=MSO_ANCHOR.TOP)
        _add_text(slide, right_title, 7.08, 2.35, 5.1, .4, 11, palette["accent2"], True)
        _add_text(slide, right, 7.08, 2.95, 5.0, 2.55, 18, palette["text"], True, valign=MSO_ANCHOR.TOP)
    elif kind in ("process", "timeline", "roadmap", "agenda", "diagram"):
        _heading(slide, title, kicker, palette)
        steps = item.get("steps", item.get("bullets", []))
        if not isinstance(steps, list) or not steps:
            raise ValueError(f"Слайд {number}: для {kind} передайте непустой список steps.")
        if len(steps) > 8:
            raise ValueError(f"Слайд {number}: найдено {len(steps)} шагов. Максимум 8; разделите алгоритм на несколько слайдов.")
        labels = []
        for step in steps:
            if isinstance(step, dict):
                label = " ".join(str(step.get(key, "")) for key in ("title", "text")).strip()
            else:
                label = str(step)
            labels.append(label)
        longest_word = max((len(word) for label in labels for word in re.findall(r"\S+", label)), default=0)
        use_grid = (
            len(steps) > 4
            or longest_word > 17
            or any(len(label) > 38 for label in labels)
        )
        if use_grid:
            # Responsive 2-column step cards: preserve every step and give
            # long labels a real text measure instead of splitting words.
            cols = 2
            rows = math.ceil(len(steps) / cols)
            gap_y = .12
            top = 1.93
            usable_h = 4.42
            card_h = (usable_h - gap_y * (rows - 1)) / rows
            for j, step in enumerate(steps):
                col, row = j % cols, j // cols
                x = .75 + col * 6.05
                y = top + row * (card_h + gap_y)
                _rect(slide, x, y, 5.82, card_h, palette["panel"], rounded=True)
                _add_text(slide, f"{j+1:02d}", x + .16, y + .12, .48,
                          min(.38, card_h - .18), 11, palette["accent"] if j % 2 == 0 else palette["accent2"],
                          True, align=PP_ALIGN.CENTER)
                if isinstance(step, dict) and step.get("title"):
                    _add_text(slide, str(step.get("title", "")), x + .78, y + .08,
                              4.82, .30, 12, palette["text"], True)
                    body = str(step.get("text", ""))
                    if body:
                        _add_text(slide, body, x + .78, y + .40, 4.82,
                                  max(.48, card_h - .48), 11.5, palette["muted"],
                                  valign=MSO_ANCHOR.TOP)
                else:
                    _add_text(slide, labels[j], x + .78, y + .10, 4.82,
                              max(.52, card_h - .18), 12.5, palette["text"], True,
                              valign=MSO_ANCHOR.MIDDLE)
        else:
            yline = 3.45
            _rect(slide, 1.0, yline, 11.15, .035, palette["panel"])
            gap = 11.15 / len(steps)
            for j, step in enumerate(steps):
                cx = 1.0 + gap * (j + .5)
                dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - .13), Inches(yline - .11),
                                             Inches(.26), Inches(.26))
                dot.fill.solid()
                dot.fill.fore_color.rgb = _rgb(palette["accent"] if j % 2 == 0 else palette["accent2"])
                dot.line.fill.background()
                _add_text(slide, f"{j+1:02d}", cx - .28, 2.45, .56, .35, 11, palette["accent"], True,
                          align=PP_ALIGN.CENTER)
                _add_text(slide, labels[j], cx - gap * .43, 3.85, gap * .86, 1.75, 13,
                          palette["text"], True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.TOP)
    elif kind == "quote":
        quote = str(item.get("quote", title))
        _add_text(slide, "“", .8, .95, 1.1, 1.2, 68, palette["accent"], True, "Georgia")
        _add_text(slide, quote, 1.55, 1.65, 10.2, 3.0, 30, palette["text"], True, "Aptos Display")
        if item.get("author"):
            _add_text(slide, str(item["author"]), 1.62, 5.15, 9.7, .45, 13, palette["muted"])
    elif kind == "stats":
        _heading(slide, title or "Ключевые показатели", kicker, palette)
        stats = item.get("stats", [])
        if len(stats) > 4:
            raise ValueError(f"Слайд {number}: для stats максимум 4 показателя. Разделите их на несколько слайдов.")
        if stats:
            gap = .25
            card_w = (11.9 - gap * (len(stats) - 1)) / len(stats)
            for j, stat in enumerate(stats):
                x = .72 + j * (card_w + gap)
                _rect(slide, x, 2.25, card_w, 3.2, palette["panel"], rounded=True)
                _add_text(slide, str(stat.get("value", "—")), x + .2, 2.8, card_w - .4, 1.0,
                          34, palette["accent"] if j % 2 == 0 else palette["accent2"], True, "Aptos Display", align=PP_ALIGN.CENTER)
                _add_text(slide, str(stat.get("label", "")), x + .25, 4.0, card_w - .5, .8,
                          13, palette["muted"], align=PP_ALIGN.CENTER)
    elif kind == "hero":
        _add_text(slide, kicker.upper(), .85, .65, 10.8, .3, 10, palette["accent"], True)
        _add_text(slide, title, .82, 1.2, 11.5, 1.45, 36, palette["text"], True, "Aptos Display")
        if item.get("image_url"):
            _add_image(slide, item["image_url"], .85, 2.95, 11.65, 3.3)
        elif item.get("subtitle"):
            _add_text(slide, item["subtitle"], .9, 3.0, 10.0, 1.7, 24, palette["muted"], True)
    elif kind == "image_text":
        _heading(slide, title, kicker, palette)
        image_ok = _add_image(slide, item.get("image_url"), .78, 2.0, 6.1, 4.25)
        if not image_ok:
            _rect(slide, .78, 2.0, 6.1, 4.25, palette["panel"], rounded=True)
            _add_text(slide, "ИЗОБРАЖЕНИЕ", 1.1, 3.6, 5.45, .6, 14, palette["muted"], True, align=PP_ALIGN.CENTER)
        _rect(slide, 7.15, 2.0, 5.35, 4.25, palette["panel"], rounded=True)
        _add_text(slide, str(item.get("subtitle", "")), 7.5, 2.32, 4.65, .85, 17, palette["accent"], True)
        _add_bullets(slide, item.get("bullets", []), palette, 7.45, 3.25, 4.6, 2.6, 14)
    elif kind == "callout":
        _heading(slide, title, kicker, palette)
        _rect(slide, .85, 2.05, 11.65, 3.95, palette["panel"], rounded=True)
        _rect(slide, .85, 2.05, .14, 3.95, palette["accent"])
        _add_text(slide, str(item.get("subtitle", item.get("quote", ""))), 1.35, 2.55, 10.4, 2.4,
                  28, palette["text"], True, "Aptos Display")
    elif kind == "big_number":
        _heading(slide, title, kicker, palette)
        stats = item.get("stats") or [{"value": "—"}]
        value = str(item.get("value", stats[0].get("value", "—")))
        label = str(item.get("label", item.get("subtitle", "")))
        _add_text(slide, value, .95, 2.0, 5.4, 2.25, 70, palette["accent"], True, "Aptos Display")
        _add_text(slide, label, 6.15, 2.45, 5.8, 1.5, 23, palette["text"], True)
        _rect(slide, .98, 5.1, 10.8, .06, palette["accent2"])
    elif kind == "chart":
        _heading(slide, title, kicker, palette)
        _add_chart(slide, item, palette)
    elif kind == "table":
        _heading(slide, title, kicker, palette)
        _add_table(slide, item, palette)
    elif kind == "matrix":
        _heading(slide, title, kicker, palette)
        cells = item.get("quadrants", [])
        if len(cells) != 4:
            raise ValueError(f"Слайд {number}: matrix требует ровно 4 элемента в quadrants.")
        coords = [(.85, 2.0), (6.75, 2.0), (.85, 4.2), (6.75, 4.2)]
        for idx, cell in enumerate(cells):
            x, y = coords[idx]
            cell = cell if isinstance(cell, dict) else {"title": f"КВАДРАНТ {idx+1}", "text": str(cell)}
            _rect(slide, x, y, 5.65, 1.9, palette["panel"], rounded=True)
            _add_text(slide, str(cell.get("title", "")), x + .22, y + .18, 5.1, .4, 14,
                      palette["accent"] if idx % 2 == 0 else palette["accent2"], True)
            _add_text(slide, str(cell.get("text", "")), x + .22, y + .68, 5.1, 1.0, 13,
                      palette["text"], valign=MSO_ANCHOR.TOP)
    elif kind == "references":
        _heading(slide, title or "Источники", kicker, palette)
        references = item.get("references", item.get("bullets", []))
        if not isinstance(references, list) or not references:
            raise ValueError(f"Слайд {number}: список литературы должен содержать источники.")
        if len(references) > 6:
            raise ValueError(f"Слайд {number}: максимум 6 источников на странице. Разделите библиографию на несколько слайдов.")
        cols = 2
        rows = math.ceil(len(references) / cols)
        gap_x, gap_y = .22, .14
        card_w = (11.85 - gap_x) / 2
        card_h = (4.55 - gap_y * (rows - 1)) / rows
        for idx, reference in enumerate(references):
            col, row = idx % cols, idx // cols
            x, y = .74 + col * (card_w + gap_x), 1.92 + row * (card_h + gap_y)
            _rect(slide, x, y, card_w, card_h, palette["panel"], rounded=True)
            _add_text(slide, f"{idx+1:02d}", x + .16, y + .10, .42, .30, 10,
                      palette["accent"] if idx % 2 == 0 else palette["accent2"], True)
            _add_text(slide, str(reference), x + .66, y + .10, card_w - .84,
                      card_h - .18, 10.5, palette["text"], valign=MSO_ANCHOR.TOP)
    elif kind == "closing":
        takeaways = item.get("takeaways") or item.get("key_points") or item.get("bullets") or []
        if not takeaways:
            notes_text = str(item.get("notes") or item.get("speaker_notes") or "").strip()
            if notes_text:
                notes_text = re.sub(r"^(?:итоги|выводы)\s*:\s*" , "", notes_text, flags=re.I)
                takeaways = [part.strip() for part in re.split(r"(?<=[.!?])\s+", notes_text) if len(part.strip()) > 25][:4]
                takeaways = [
                    re.sub(r"^(?:подчеркнуть|отметить|указать)\s+", "", part, flags=re.I).strip()
                    for part in takeaways
                ]
        if not takeaways and item.get("subtitle"):
            takeaways = [str(item["subtitle"])]
        if not takeaways:
            raise ValueError(f"Слайд {number}: заключение должно содержать takeaways/bullets или содержательные заметки докладчика.")
        if len(takeaways) > 4:
            raise ValueError(f"Слайд {number}: для заключения максимум 4 вывода; сократите или разделите.")
        _add_text(slide, "ГЛАВНОЕ", .9, .74, 10.5, .28, 10, palette["accent"], True)
        _add_text(slide, title or "Заключение", .85, 1.08, 11.0, 1.02, 34,
                  palette["text"], True, "Aptos Display")
        top = 2.28
        gap_y = .12
        row_h = min(1.02, (4.12 - gap_y * (len(takeaways) - 1)) / len(takeaways))
        for idx, takeaway in enumerate(takeaways):
            value = str(takeaway.get("text", takeaway.get("title", ""))) if isinstance(takeaway, dict) else str(takeaway)
            y = top + idx * (row_h + gap_y)
            _rect(slide, .86, y, 11.55, row_h, palette["panel"], rounded=True)
            _add_text(slide, f"{idx+1:02d}", 1.02, y + .12, .48, min(.42, row_h - .18),
                      11, palette["accent"] if idx % 2 == 0 else palette["accent2"], True)
            _add_text(slide, value, 1.68, y + .08, 10.42, row_h - .16,
                      15, palette["text"], True, valign=MSO_ANCHOR.MIDDLE)
        _rect(slide, .9, 6.55, 1.45, .07, palette["accent"])
    else:
        _heading(slide, title, kicker, palette)
        bullets = item.get("bullets", [])
        _add_bullets(slide, bullets, palette, size=16 if len(bullets) > 4 else 19)

    if item.get("image_url") and kind not in ("hero", "image_text", "cards", "grid", "stats",
                                                 "process", "timeline", "roadmap", "agenda",
                                                 "quote", "closing", "chart", "table", "matrix",
                                                 "references"):
        _add_image(slide, item["image_url"], 8.15, 2.05, 4.35, 3.95)

    _add_footer(slide, number, palette, _source_line(item))
    _add_notes(slide, item)
    return slide


def build_presentation(title, slides_data, design="auto", subtitle="", output_dir=None):
    from pptx import Presentation
    from pptx.util import Inches

    title = str(title or "").strip()
    if not title:
        raise ValueError("Укажите название презентации.")
    if not isinstance(slides_data, list) or not slides_data:
        raise ValueError("Передайте непустой массив слайдов.")
    if len(slides_data) > MAX_SLIDES:
        raise ValueError(f"За один раз можно создать не более {MAX_SLIDES} содержательных слайдов.")

    selected_design = _pick_design(title, design)
    palette = PALETTES[selected_design]
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    prs.core_properties.title = title[:250]
    prs.core_properties.subject = "Generated by Universal MCP Assistant"
    prs.core_properties.author = "Universal MCP Assistant"
    _add_cover(prs, title, subtitle, selected_design, palette)

    for number, item in enumerate(slides_data, 2):
        _render_content_slide(prs, item, number, palette)

    folder = Path(output_dir) if output_dir else PRESENTATIONS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"presentation-{uuid.uuid4().hex[:16]}.pptx"
    output_path = folder / filename
    prs.save(str(output_path))
    return output_path, selected_design


def _validate_exported_presentation(output_path, slides_data):
    """Reopen the generated package and verify slide geometry and requested speaker notes."""
    import zipfile
    from pptx import Presentation

    if not zipfile.is_zipfile(str(output_path)):
        raise ValueError("Экспортированный файл не является корректным PPTX/ZIP-пакетом.")
    try:
        deck = Presentation(str(output_path))
    except Exception as exc:
        raise ValueError(f"PowerPoint не смог повторно открыть экспортированный файл: {exc}") from exc

    expected_slides = len(slides_data) + 1
    if len(deck.slides) != expected_slides:
        raise ValueError(
            f"Проверка PPTX: ожидалось {expected_slides} слайдов, найдено {len(deck.slides)}."
        )

    width, height = deck.slide_width, deck.slide_height
    geometry_issues = []
    notes_verified = 0
    text_shapes_checked = 0
    for slide_index, slide in enumerate(deck.slides, 1):
        text_boxes = []
        for shape in slide.shapes:
            if shape.left < 0 or shape.top < 0 or shape.left + shape.width > width + 1000 or shape.top + shape.height > height + 1000:
                geometry_issues.append(f"слайд {slide_index}: объект выходит за границы холста")
            if getattr(shape, "has_text_frame", False):
                text = (shape.text or "").strip()
                if text:
                    text_shapes_checked += 1
                    if shape.width <= 0 or shape.height <= 0:
                        geometry_issues.append(f"слайд {slide_index}: текстовый блок имеет нулевой размер")
                    else:
                        sizes = [
                            run.font.size.pt
                            for paragraph in shape.text_frame.paragraphs
                            for run in paragraph.runs if run.font.size is not None
                        ]
                        if not sizes:
                            sizes = [
                                paragraph.font.size.pt
                                for paragraph in shape.text_frame.paragraphs
                                if paragraph.font.size is not None
                            ]
                        font_size = max(sizes) if sizes else 18
                        margins = [
                            shape.text_frame.margin_left, shape.text_frame.margin_right,
                            shape.text_frame.margin_top, shape.text_frame.margin_bottom,
                        ]
                        margin_in = max(margins or [0]) / 914400
                        try:
                            _fit_font_size(
                                text, shape.width / 914400, shape.height / 914400,
                                font_size, margin_in,
                            )
                        except ValueError:
                            geometry_issues.append(
                                f"слайд {slide_index}: возможное переполнение текстового блока «{text[:75]}»"
                            )
                    text_boxes.append((shape.left, shape.top, shape.left + shape.width,
                                       shape.top + shape.height, text[:90].replace("\\n", " ")))
            if getattr(shape, "has_table", False):
                for row_index, row in enumerate(shape.table.rows):
                    for column_index, cell in enumerate(row.cells):
                        cell_text = (cell.text or "").strip()
                        if not cell_text:
                            continue
                        text_shapes_checked += 1
                        cell_sizes = [
                            run.font.size.pt
                            for paragraph in cell.text_frame.paragraphs
                            for run in paragraph.runs if run.font.size is not None
                        ]
                        cell_font_size = max(cell_sizes) if cell_sizes else 11
                        cell_margins = [
                            cell.margin_left, cell.margin_right, cell.margin_top, cell.margin_bottom
                        ]
                        cell_margin = max(cell_margins or [0]) / 914400
                        try:
                            cell_width = shape.table.columns[column_index].width
                            cell_height = row.height
                            _fit_font_size(
                                cell_text, cell_width / 914400, cell_height / 914400,
                                cell_font_size, cell_margin,
                            )
                        except ValueError:
                            geometry_issues.append(
                                f"слайд {slide_index}: возможное переполнение ячейки таблицы "
                                f"{row_index+1}:{column_index+1}"
                            )
        for first in range(len(text_boxes)):
            for second in range(first + 1, len(text_boxes)):
                a, b = text_boxes[first], text_boxes[second]
                overlap_w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
                overlap_h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
                if overlap_w and overlap_h:
                    overlap_area = overlap_w * overlap_h
                    smaller_area = min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1]))
                    if smaller_area and overlap_area / smaller_area > 0.08:
                        geometry_issues.append(
                            f"слайд {slide_index}: пересекаются текстовые блоки «{a[4]}» / «{b[4]}»"
                        )

        if slide_index > 1:
            source_item = slides_data[slide_index - 2]
            expected_notes = str(source_item.get("notes") or source_item.get("speaker_notes") or "").strip()
            if expected_notes:
                if not slide.has_notes_slide:
                    raise ValueError(f"Проверка PPTX: на слайде {slide_index} отсутствуют запрошенные заметки.")
                actual_notes = slide.notes_slide.notes_text_frame.text or ""
                if expected_notes[:120] not in actual_notes:
                    raise ValueError(f"Проверка PPTX: заметки слайда {slide_index} не сохранились полностью.")
                notes_verified += 1

    if geometry_issues:
        raise ValueError("Проверка геометрии PPTX не пройдена: " + "; ".join(geometry_issues[:5]))
    return {
        "slides": len(deck.slides),
        "text_shapes_checked": text_shapes_checked,
        "speaker_notes_verified": notes_verified,
        "geometry": "passed",
        "text_overlap": "passed",
        "text_fit_estimate": "passed",
        "package_reopen": "passed",
    }


def _taste_art_direction(title: str, design: str) -> dict:
    """Deterministic presentation art-direction profile; no external model/API call."""
    profiles = {
        "clinical": {
            "palette": "светлая холодная медицинская основа, бирюзовый и холодно-синий акценты",
            "visuals": "схематичные анатомические и клинические визуализации; точные подписи",
            "rhythm": "чередование схем, сравнений, коротких тезисов и доказательных таблиц",
        },
        "medical_dark": {
            "palette": "тёмная медицинская основа, бирюзовый и холодно-синий акценты",
            "visuals": "контрастные схемы и клинические визуализации с точными подписями",
            "rhythm": "чередование схем, сравнений, коротких тезисов и доказательных таблиц",
        },
        "academic": {
            "palette": "спокойная академическая палитра с редакционной иерархией",
            "visuals": "диаграммы, таблицы и источники вместо декоративных иллюстраций",
            "rhythm": "чередование тезисов, методов, результатов и ограничений",
        },
        "tech": {
            "palette": "технологичная контрастная палитра",
            "visuals": "архитектурные схемы, интерфейсные фрагменты и структурированные данные",
            "rhythm": "чередование архитектуры, кода, процессов и сравнений",
        },
    }
    default = {
        "palette": "ограниченная палитра с одним главным и одним вспомогательным акцентом",
        "visuals": "визуальные материалы только там, где они объясняют содержание",
        "rhythm": "чередование текстовых, диаграммных и сравнительных композиций",
    }
    profile = dict(profiles.get(design, default))
    profile["principles"] = (
        "один главный тезис на слайд; ясная типографическая иерархия; "
        "без случайных градиентов, декоративного шума и повторяющихся карточек"
    )
    if any(word in (title or "").lower() for word in ("мед", "уролог", "анатом", "клинич")):
        profile["accuracy"] = (
            "анатомическая и клиническая точность важнее декора; "
            "не добавлять неподтверждённые данные или анатомические детали"
        )
    return profile


def _quality_preflight(slides_data: list[dict], design: str) -> dict:
    """Run a local deterministic Impeccable-inspired structure audit before PPTX export."""
    from impeccable_engine import audit_slides

    report = audit_slides(slides_data, design)
    errors = [item for item in report["findings"] if item["severity"] == "error"]
    if errors:
        details = " ".join(item["message"] for item in errors)
        raise ValueError("Проверка качества остановила экспорт: " + details)
    return report


_DOI_PATTERN = re.compile(r"\b10\.\d{4,9}/[^\s<>\"'\]\}]+", re.I)


def _source_strings(slides_data):
    values = []
    for slide in slides_data:
        if not isinstance(slide, dict):
            continue
        for field in ("source", "sources", "references"):
            value = slide.get(field)
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
            elif isinstance(value, list):
                values.extend(str(entry).strip() for entry in value if str(entry).strip())
        evidence = slide.get("claim_evidence", [])
        if isinstance(evidence, list):
            values.extend(
                str(entry.get("source", "")).strip()
                for entry in evidence
                if isinstance(entry, dict) and str(entry.get("source", "")).strip()
            )
    return list(dict.fromkeys(values))


def _crossref_work(doi):
    """Resolve one exact DOI against Crossref and return canonical metadata."""
    import requests

    url = "https://api.crossref.org/works/" + quote(doi, safe="/()")
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "UniversalMCPAssistant/1.0", "Accept": "application/json"},
            timeout=12,
        )
    except requests.RequestException as exc:
        raise RuntimeError(
            f"Crossref не ответил при проверке DOI {doi}: {type(exc).__name__}. "
            "Экспорт остановлен, чтобы не выдавать непроверенную библиографию."
        ) from exc
    if response.status_code == 404:
        raise ValueError(f"DOI {doi} не найден в Crossref. Удалите или замените эту ссылку.")
    try:
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise RuntimeError(f"Не удалось прочитать метаданные Crossref для DOI {doi}.") from exc
    item = (payload.get("message") or {})
    canonical_doi = str(item.get("DOI", "")).strip().lower()
    if canonical_doi != doi.lower():
        raise ValueError(
            f"Crossref вернул другой DOI для {doi}: {canonical_doi or 'не указан'}. "
            "Экспорт остановлен."
        )
    title = (item.get("title") or [""])[0].strip()
    if not title:
        raise ValueError(f"Crossref не вернул название публикации для DOI {doi}.")
    authors = item.get("author") or []
    family_names = [str(author.get("family", "")).strip() for author in authors if author.get("family")]
    for key in ("published-online", "published-print", "published", "issued", "created"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0]:
            year = int(parts[0][0])
            break
    else:
        year = None
    containers = item.get("container-title") or []
    journal = str(containers[0]).strip() if containers else ""
    return {
        "doi": doi,
        "title": title,
        "authors": authors,
        "family_names": family_names,
        "journal": journal,
        "year": year,
        "type": item.get("type", ""),
        "url": item.get("URL", f"https://doi.org/{doi}"),
    }


def _format_crossref_reference(metadata):
    authors = metadata["authors"]
    formatted_authors = []
    for author in authors[:3]:
        family = str(author.get("family", "")).strip()
        given = str(author.get("given", "")).strip()
        initials = "".join(part[0] + "." for part in given.split() if part)
        name = " ".join(part for part in (family, initials) if part)
        if name:
            formatted_authors.append(name)
    author_text = ", ".join(formatted_authors)
    if len(authors) > 3:
        author_text += ", et al."
    if not author_text:
        author_text = "Авторский состав по Crossref"
    parts = [author_text, metadata["title"]]
    if metadata["journal"]:
        parts.append(metadata["journal"])
    if metadata["year"]:
        parts.append(str(metadata["year"]))
    parts.append("https://doi.org/" + metadata["doi"])
    return ". ".join(parts)


def _verify_slide_references(slides_data):
    """Verify every explicit DOI and enrich the deck with canonical Crossref references."""
    source_values = _source_strings(slides_data)
    doi_sources = {}
    unverified_sources = []
    for value in source_values:
        matches = []
        for match in _DOI_PATTERN.findall(value):
            doi = match.rstrip(".,;:!?)]}")
            if doi:
                matches.append(doi)
        if matches:
            for doi in matches:
                doi_sources.setdefault(doi.lower(), []).append(value)
        elif not re.search(r"(?:https?://|\bPMID\s*[:#]?\s*\d+)", value, re.I):
            unverified_sources.append(value)

    verified = []
    for doi, citations in doi_sources.items():
        metadata = _crossref_work(doi)
        # When a citation explicitly says "Surname et al." / "Surname и др.",
        # compare the named first author with Crossref rather than trusting the text.
        for citation in citations:
            prefix = re.split(r"\bet\s+al\.?|и\s+др\.?", citation, maxsplit=1, flags=re.I)[0]
            prefix = re.sub(r"^\s*Источник\s*:\s*" , "", prefix, flags=re.I).strip()
            first_token = re.match(r"([A-Za-zА-ЯЁ][A-Za-zА-ЯЁ'’-]+)", prefix)
            if first_token and re.search(r"(?:et\s+al\.?|и\s+др\.?)", citation, re.I):
                claimed = first_token.group(1).lower()
                actual = [name.lower() for name in metadata["family_names"]]
                if actual and claimed not in actual:
                    raise ValueError(
                        f"Библиографическое несоответствие: DOI {doi} разрешается в публикацию "
                        f"с первым автором {metadata['family_names'][0]}, а в слайде указан {first_token.group(1)}. "
                        "Исправьте источник до экспорта."
                    )
            years = [int(value) for value in re.findall(r"\b(?:19|20)\d{2}\b", citation)]
            if years and metadata["year"] and any(abs(year - metadata["year"]) > 1 for year in years):
                raise ValueError(
                    f"Библиографическое несоответствие: DOI {doi} имеет год {metadata['year']} по Crossref, "
                    f"а в ссылке указан {', '.join(map(str, years))}. Исправьте год до экспорта."
                )
        verified.append({
            "doi": doi,
            "title": metadata["title"],
            "year": metadata["year"],
            "journal": metadata["journal"],
            "reference": _format_crossref_reference(metadata),
            "provider": "Crossref",
        })

    if verified:
        reference_texts = [entry["reference"] for entry in verified]
        existing = next(
            (slide for slide in reversed(slides_data)
             if str(slide.get("type", "")).lower() == "references"),
            None,
        )
        if existing is not None:
            current = existing.get("references", existing.get("bullets", []))
            if not isinstance(current, list):
                current = [str(current)]
            merged = list(dict.fromkeys([str(value) for value in current] + reference_texts))
            existing["references"] = merged[:6]
            remaining = merged[6:]
        else:
            remaining = reference_texts
        while remaining:
            if len(slides_data) >= MAX_SLIDES:
                raise ValueError(
                    "Для автоматически добавляемой библиографии нет места: достигнут лимит содержательных слайдов."
                )
            chunk, remaining = remaining[:6], remaining[6:]
            slides_data.append({
                "type": "references",
                "heading": "Проверенные библиографические источники",
                "references": chunk,
                "notes": (
                    "Библиографические метаданные DOI сверены с Crossref. "
                    "Разрешение DOI подтверждает запись и её метаданные, но не доказывает, "
                    "что каждый клинический тезис слайда подтверждён полным текстом публикации."
                ),
            })

    unique_unverified = list(dict.fromkeys(unverified_sources))
    return {
        "doi_checked": len(verified),
        "verified": verified,
        "sources_without_stable_identifier": unique_unverified[:20],
        "note": (
            "Crossref проверяет разрешение DOI и библиографические метаданные. "
            "Он не проверяет достоверность медицинских тезисов и соответствие каждого тезиса содержанию статьи."
        ),
    }


def _is_medical_topic(title, slides_data, design="auto"):
    medical_terms = re.compile(
        r"медицин|клинич|педиатр|уролог|андролог|мочев|почек|почечн|"
        r"невроген|детрузор|мочеиспуск|недержан|рефлюкс|гидронефроз|"
        r"диагностик|лечени|пациент|заболеван|анатом|medical|clinical|"
        r"pediatric|paediatric|urolog|neurogenic|bladder|kidney|renal|patient|treatment|diagnos",
        re.I,
    )
    if design in {"clinical", "medical_dark"}:
        return True
    if medical_terms.search(str(title or "")):
        return True
    for slide in slides_data:
        if medical_terms.search(str(slide.get("heading", ""))):
            return True
    return False


def _validate_claim_evidence(slides_data, medical=False):
    """Require a traceable full-text evidence record for substantive medical slides."""
    if not medical:
        return {"medical_mode": False, "slides_checked": 0, "claims_checked": 0, "status": "not_required"}

    excluded = {"section", "references", "closing"}
    checked_slides = 0
    checked_claims = 0
    issues = []
    accepted_access = {"full_text", "guideline_full_text"}
    accepted_status = {"supports", "partially_supports"}
    for index, slide in enumerate(slides_data, 1):
        kind = str(slide.get("type", "bullets")).lower()
        if kind in excluded:
            continue
        evidence = slide.get("claim_evidence")
        if not isinstance(evidence, list) or not evidence:
            issues.append(
                f"Слайд {index} «{slide.get('heading', '')}»: отсутствует claim_evidence. "
                "Добавьте для каждого ключевого медицинского тезиса источник, место в полном тексте и оценку поддержки."
            )
            continue
        checked_slides += 1
        for claim_index, entry in enumerate(evidence, 1):
            if not isinstance(entry, dict):
                issues.append(f"Слайд {index}, доказательство {claim_index}: ожидается объект.")
                continue
            required = ("claim", "source", "location", "supporting_passage", "source_access", "status")
            missing = [field for field in required if not str(entry.get(field, "")).strip()]
            if missing:
                issues.append(
                    f"Слайд {index}, доказательство {claim_index}: отсутствуют поля {', '.join(missing)}."
                )
                continue
            access = str(entry["source_access"]).strip().lower()
            if access not in accepted_access:
                issues.append(
                    f"Слайд {index}, доказательство {claim_index}: источник не прочитан полностью "
                    f"(source_access={access}). Аннотации и метаданных недостаточно для клинического тезиса."
                )
            status = str(entry["status"]).strip().lower()
            if status not in accepted_status:
                issues.append(
                    f"Слайд {index}, доказательство {claim_index}: статус {status} не подтверждает тезис. "
                    "Переформулируйте тезис, найдите другой источник или явно обозначьте неопределённость."
                )
            if status == "partially_supports" and not str(entry.get("qualification", "")).strip():
                issues.append(
                    f"Слайд {index}, доказательство {claim_index}: для частичной поддержки нужна клиническая оговорка (qualification)."
                )
            source_value = str(entry.get("source", ""))
            stable_id = (
                _DOI_PATTERN.search(source_value)
                or re.search(r"\bPMID\s*[:#]?\s*\d+", source_value, re.I)
                or re.search(r"https?://", source_value, re.I)
            )
            if not stable_id:
                issues.append(
                    f"Слайд {index}, доказательство {claim_index}: у источника нет DOI, PMID или официальной URL-ссылки."
                )
            if len(str(entry.get("supporting_passage", ""))) < 35:
                issues.append(
                    f"Слайд {index}, доказательство {claim_index}: фрагмент/пересказ подтверждения слишком короткий для проверки."
                )
            checked_claims += 1

    if issues:
        raise ValueError(
            "Проверка доказательств остановила экспорт медицинской презентации. "
            + " ".join(issues[:12])
            + " Исправьте карту доказательств и повторите сборку; не удаляйте клинические оговорки и источники."
        )
    return {
        "medical_mode": True,
        "slides_checked": checked_slides,
        "claims_checked": checked_claims,
        "status": "passed",
        "note": (
            "Проверена структурная прослеживаемость тезисов до идентифицированного полного текста/раздела руководства. "
            "Это не автоматическая оценка GRADE и не доказательство истинности пересказа."
        ),
    }


def _cleanup_old_files():
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    try:
        files = sorted(PRESENTATIONS_DIR.glob("presentation-*.pptx"),
                       key=lambda item: item.stat().st_mtime, reverse=True)
        for file in files[50:]:
            file.unlink(missing_ok=True)
        for file in files[:50]:
            modified = datetime.fromtimestamp(file.stat().st_mtime, timezone.utc)
            if modified < cutoff:
                file.unlink(missing_ok=True)
    except Exception:
        pass


def register_presentation_tools(mcp):
    @mcp.tool()
    def list_presentation_designs() -> str:
        """Показывает темы, композиции и форматы для создания PowerPoint-презентаций."""
        theme_info = {
            "clinical": "светлая медицинская, чистая типографика, бирюзовые акценты",
            "medical_dark": "тёмная медицинская, бирюзовый и холодно-синий акценты",
            "academic": "научная и академическая, спокойная редакционная подача",
            "tech": "технологии и программирование, тёмный фон и яркие акценты",
            "editorial": "журнальная, выразительная, с редакционной типографикой",
            "swiss": "строгая современная минималистичная сетка",
            "midnight": "тёмная универсальная, глубокие синие оттенки",
            "minimal": "сдержанная минималистичная",
            "vibrant": "яркая, презентационная, с выразительными цветовыми блоками",
            "neon": "неоновая технологичная",
            "luxury": "премиальная тёмная с золотыми акцентами",
            "blueprint": "схемы, инженерия, архитектура и технические темы",
            "pastel": "мягкая пастельная",
            "organic": "натуральная, природная",
            "sunset": "тёплая контрастная",
            "brutalist": "смелая бруталистская типографика",
        }
        return (
            "ТЕМЫ:\\n" + "\\n".join(f"- {name}: {description}" for name, description in theme_info.items()) +
            "\\n\\nКОМПОЗИЦИИ: " + ", ".join(LAYOUTS) +
            "\\n\\nФормат: PowerPoint 16:9, редактируемые текст, фигуры, таблицы и диаграммы. "
            "Можно создавать до 60 содержательных слайдов плюс обложка."
        )

    @mcp.tool()
    def create_presentation(
        title: str,
        slides_json: str,
        design: str = "auto",
        subtitle: str = "",
    ) -> str:
        """Создаёт полноценную редактируемую PowerPoint-презентацию (.pptx) в формате 16:9.

        Это основной инструмент для презентаций. Не ограничивайтесь планом или текстом:
        подготовьте содержимое слайдов и вызовите инструмент, чтобы сформировать готовый файл.

        slides_json — JSON-массив с объектами слайдов. Один объект = один содержательный слайд.
        Поддерживаемые поля:
        heading, type, kicker, subtitle, bullets, takeaways/key_points, columns:[{title,text}], steps,
        claim_evidence:[{claim,source,location,supporting_passage,source_access,status,qualification}],
        left_title, right_title, left, right, quote, author, stats:[{value,label}],
        value, label, image_url, chart:{chart_type,categories,series:[{name,values}],show_values,caption},
        headers, rows, quadrants:[{title,text} x4], references, source/sources, notes/speaker_notes.

        Типы слайдов:
        section, statement, bullets, cards, grid, split, comparison, process, timeline,
        roadmap, diagram, agenda, quote, stats, big_number, hero, image_text, callout,
        chart, table, matrix, references, closing.

        Дизайн: auto, clinical, medical_dark, academic, tech, editorial, swiss, midnight,
        minimal, vibrant, dark, neon, luxury, blueprint, pastel, organic, sunset, brutalist.

        Алиасы тем: medical/healthcare -> clinical; research/scientific -> academic;
        programming/coding/software -> tech; corporate -> swiss; modern -> midnight.

        Автоматический конвейер качества:
        - Перед экспортом применяется Taste-inspired арт-дирекция и Impeccable-inspired аудит.
        - Макеты адаптируются по длине текста: длинные процессные шаги автоматически перестраиваются
          в широкую двухколоночную схему, а 4–6 карточек — в сетку. Слова не разрываются ради вмещения.
        - Пустое заключение автоматически заполняется короткими выводами из заметок докладчика.
        - Явно переданные DOI проверяются по Crossref; при успешной проверке добавляется отдельный
          слайд с каноническими библиографическими метаданными. Ошибка DOI/несовпадение автора или года
          блокирует экспорт. Источники без стабильного идентификатора отмечаются как непроверенные.
        - Для медицинских презентаций каждый содержательный слайд (кроме разделителей и библиографии)
          обязан иметь claim_evidence: точный тезис, DOI/PMID/официальный URL, страницу/таблицу/раздел,
          краткий подтверждающий пересказ, уровень доступа full_text/guideline_full_text и статус
          supports или partially_supports. Для partial обязателен qualification. Одних метаданных или
          аннотации недостаточно; противоречивые и неясные тезисы не выдаются как подтверждённые.
        - После экспорта PPTX повторно открывается; проверяются геометрия, заметки, примерное
          вмещение текста, таблицы и пересечения текстовых блоков.
        - При ошибке preflight/export НЕ показывай пользователю внутреннюю ошибку с первой попытки:
          исправь структуру/перенос/макет без изменения фактов, чисел, единиц, оговорок и источников,
          затем повтори сборку (не более 3 попыток). При несовпадении DOI заново проверь публикацию,
          не удаляй источник ради прохождения теста. После успешного экспорта, если в среде Алисы
          доступно рендерирование PPTX в изображения/PDF, просмотри каждый слайд и исправь реальные
          дефекты до выдачи. Если рендер недоступен, честно укажи, что пиксельная проверка не выполнена.
          Не заявляй о визуальном аудите только на основании структурного балла.

        Рекомендации по качеству:
        - Для большой учебной лекции, мастер-класса или конференционного доклада обычно готовьте
          20–35 содержательных слайдов; для глубокого обзора или учебного модуля — 30–50.
          Точное число всегда подчиняйте запросу пользователя.
        - Один слайд — одна главная мысль. Чередуйте композиции; не ставьте один тип более
          двух раз подряд. Чередуйте обложку раздела, тезис, схему, график, таблицу, карточки,
          сравнение, иллюстрацию и итог.
        - Не заполняйте каждый слайд длинными списками. Обычно 2–5 коротких тезисов,
          крупные заголовки, свободное пространство и конкретный визуальный смысл.
        - Используйте chart для реальных числовых рядов, table для сопоставления данных,
          timeline/process/diagram для последовательностей. Не придумывайте статистику.
        - Для медицинских презентаций проверяйте клинические утверждения, даты рекомендаций,
          дозировки и статистику по прочитанным первичным источникам и актуальным руководствам.
          Передавайте DOI в source/sources/references либо официальную ссылку. DOI проверяется
          автоматически по Crossref, но это подтверждает только библиографическую запись, не
          медицинскую истинность тезиса. Добавляйте полные ссылки и не передавайте данные пациентов.
        - Для программирования сверяйте API и синтаксис с актуальной документацией; код
          размещайте короткими фрагментами, а архитектуру показывайте схемами.
        - Добавляйте notes для заметок докладчика. Это попадёт в область заметок PowerPoint.
        - Изображения задавайте только публичными HTTPS image_url. Ссылки на локальные адреса
          и приватные сети блокируются. Если существующий generate_image доступен и настроен,
          можно создать несколько оригинальных иллюстраций для обложек разделов и image-led
          слайдов, затем передать их URL в image_url. Не генерируйте картинки для каждого слайда:
          графики, таблицы и схемы лучше оставлять редактируемыми объектами PowerPoint.
          Если генерация недоступна, используйте выразительные схемы из фигур PowerPoint.
        - Все тексты, таблицы, фигуры и графики остаются редактируемыми в PowerPoint.
        - Создаётся максимум 60 содержательных слайдов плюс автоматически созданная обложка.
        """
        try:
            if len(slides_json) > MAX_JSON_CHARS:
                return f"Слишком большой JSON. Максимум {MAX_JSON_CHARS} символов."
            slides_data = json.loads(slides_json)
            if isinstance(slides_data, dict):
                slides_data = slides_data.get("slides")
            if not isinstance(slides_data, list) or not slides_data:
                return "Передайте непустой массив слайдов."
            selected_design = _pick_design(title, design)
            medical_report = _validate_claim_evidence(
                slides_data, _is_medical_topic(title, slides_data, selected_design)
            )
            reference_report = _verify_slide_references(slides_data)
            quality_report = _quality_preflight(slides_data, selected_design)
            art_direction = _taste_art_direction(title, selected_design)
            _cleanup_old_files()
            output_path, selected_design = build_presentation(
                title=title,
                slides_data=slides_data,
                design=selected_design,
                subtitle=subtitle,
            )
            export_report = _validate_exported_presentation(output_path, slides_data)
            slide_count = len(slides_data) + 1
            url = f"{PUBLIC_BASE_URL}/download/{output_path.name}"
            summary = quality_report["summary"]
            findings = quality_report["findings"]
            warnings = [item["message"] for item in findings if item["severity"] == "warning"]
            suggestions = [item["message"] for item in findings if item["severity"] == "info"]
            direction_text = (
                f"АРТ-ДИРЕКЦИЯ: {art_direction['palette']}; {art_direction['visuals']}; "
                f"{art_direction['rhythm']}. {art_direction['principles']}."
            )
            quality_text = (
                f"Автопроверка структуры: {quality_report['score']}/100; "
                f"ошибок {summary['errors']}, предупреждений {summary['warnings']}, "
                f"замечаний {summary['suggestions']}. "
                f"Проверка экспортированного PPTX: открытие, геометрия, оценка вмещения текста, "
                f"пересечения текстовых блоков и заметки пройдены; текстовых объектов {export_report['text_shapes_checked']}, "
                f"заметок {export_report['speaker_notes_verified']}. "
                f"DOI проверено Crossref: {reference_report['doi_checked']}; "
                f"клинических тезисов с картой доказательств: {medical_report['claims_checked']}. "
                f"Пиксельный рендер в серверном генераторе не выполняется; визуальный просмотр должен быть сделан в среде Алисы, если доступен."
            )
            notes = ""
            if warnings or suggestions:
                notes = " Замечания: " + " ".join((warnings + suggestions)[:8])
            if reference_report["sources_without_stable_identifier"]:
                missing_count = len(reference_report["sources_without_stable_identifier"])
                notes += f" Не удалось автоматически проверить {missing_count} ссылок без DOI/PMID/официального URL; добавьте устойчивые идентификаторы."
            return (
                f"Презентация создана: {slide_count} слайдов (включая обложку), "
                f"тема «{selected_design}». Формат PowerPoint 16:9. "
                f"Текст, фигуры, таблицы и диаграммы редактируются. "
                f"{direction_text} {quality_text}{notes} "
                f"Проверка медицинской прослеживаемости: {medical_report['status']}. "
                f"Библиографическая оговорка: Crossref подтверждает DOI и метаданные, но не содержание медицинских тезисов. "
                f"Скачать файл: {url}"
            )
        except json.JSONDecodeError:
            return "Не удалось прочитать slides_json. Передайте корректный JSON-массив."
        except Exception as exc:
            return f"Не удалось создать презентацию: {type(exc).__name__}: {exc}"

    @mcp.custom_route("/download/{filename}", methods=["GET"])
    async def download_presentation(request):
        from starlette.responses import FileResponse, PlainTextResponse

        filename = request.path_params.get("filename", "")
        if not re.fullmatch(r"presentation-[a-f0-9]{16}\.pptx", filename):
            return PlainTextResponse("Некорректное имя файла", status_code=400)
        file_path = PRESENTATIONS_DIR / filename
        if not file_path.is_file():
            return PlainTextResponse(
                "Файл не найден. Возможно, экземпляр Render перезапускался или ссылка устарела.",
                status_code=404,
            )
        return FileResponse(
            str(file_path),
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            filename=filename,
        )
