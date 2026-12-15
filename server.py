import ipaddress
import json
import os
import socket
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

# Alice's direct custom MCP plugin currently expects legacy SSE at /sse.
mcp = FastMCP(
    "Universal MCP Assistant",
    streamable_http_path="/sse",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            "universal-mcp-assistant.onrender.com",
            "universal-mcp-assistant.onrender.com:*",
        ],
        allowed_origins=["https://universal-mcp-assistant.onrender.com"],
    ),
)

# Register research workspace tools first.
from research_workspace import register_research_workspace_tools
register_research_workspace_tools(mcp)

from learning_engine import register_learning_tools
register_learning_tools(mcp)

from research_engine import register_research_tools
register_research_tools(mcp)

from research_review import register_review_tools
register_review_tools(mcp)

# Free-tier multi-provider LLM router (API keys are configured as server env vars).
from model_router import register_model_router_tools
register_model_router_tools(mcp)

# Redis-backed iPhone SMS draft bridge.
from sms_bridge import register_sms_bridge
register_sms_bridge(mcp)

# Temporary diagnostic: determine whether Alice AI passes image attachments to MCP.
from image_input_probe import register_image_probe
register_image_probe(mcp)
USER_AGENT = "UniversalMCPAssistant/0.1 (+https://github.com/arturkim357-arch/universal-mcp-assistant)"
MAX_PAGE_BYTES = 1_000_000


def _validate_public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Укажите полный публичный URL, начинающийся с http:// или https://")
    if parsed.username or parsed.password:
        raise ValueError("URL с логином или паролем не поддерживаются")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError("Не удалось определить адрес сайта") from exc
    for item in addresses:
        ip = ipaddress.ip_address(item[4][0])
        if not ip.is_global:
            raise ValueError("Доступ к локальным и непубличным адресам запрещён")
    return url


@mcp.custom_route("/debug/tools", methods=["GET"])
async def debug_tools(request):
    from starlette.responses import JSONResponse
    tools = mcp._tool_manager.list_tools()
    return JSONResponse({
        "count": len(tools),
        "tools": [tool.name for tool in tools]
    })

@mcp.tool()
def search_web(query: str, max_results: int = 5) -> str:
    """Ищет информацию в интернете и возвращает заголовки, ссылки и краткие фрагменты."""
    if not query.strip():
        return "Введите поисковый запрос."
    limit = max(1, min(int(max_results), 8))
    try:
        results = DDGS().text(query.strip(), max_results=limit)
        items = []
        for i, item in enumerate(results, 1):
            items.append(
                f"{i}. {item.get('title', 'Без заголовка')}\n"
                f"URL: {item.get('href', '')}\n"
                f"{item.get('body', '')}"
            )
        return "\n\n".join(items) if items else "По запросу ничего не найдено."
    except Exception as exc:
        return f"Поиск временно недоступен: {type(exc).__name__}: {exc}"


@mcp.tool()
def fetch_webpage(url: str, max_characters: int = 12000) -> str:
    """Загружает публичную веб-страницу и извлекает основной текст."""
    try:
        safe_url = _validate_public_url(url)
        response = requests.get(
            safe_url,
            headers={"User-Agent": USER_AGENT},
            timeout=15,
            allow_redirects=False,
            stream=True,
        )
        if 300 <= response.status_code < 400:
            return "Сайт перенаправляет запрос. Откройте ссылку из результата поиска вручную."
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "text/html" not in content_type and "text/plain" not in content_type:
            return f"Неподдерживаемый тип содержимого: {content_type or 'не указан'}"
        chunks = []
        total = 0
        for chunk in response.iter_content(16384):
            total += len(chunk)
            if total > MAX_PAGE_BYTES:
                break
            chunks.append(chunk)
        raw = b"".join(chunks)
        encoding = response.encoding or "utf-8"
        html = raw.decode(encoding, errors="replace")
        if "text/html" in content_type:
            soup = BeautifulSoup(html, "html.parser")
            for node in soup(["script", "style", "nav", "footer", "header", "noscript"]):
                node.decompose()
            title = soup.title.get_text(" ", strip=True) if soup.title else "Без заголовка"
            text = soup.get_text(" ", strip=True)
            result = f"{title}\n\n{text}"
        else:
            result = html
        limit = max(500, min(int(max_characters), 20000))
        return result[:limit] + ("\n\n[Текст обрезан]" if len(result) > limit else "")
    except Exception as exc:
        return f"Не удалось прочитать страницу: {type(exc).__name__}: {exc}"


@mcp.tool()
def calculate(expression: str) -> str:
    """Вычисляет арифметическое выражение. Поддерживаются числа, +, -, *, /, %, скобки и степень **."""
    import ast
    import operator

    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise ValueError("Слишком большая степень")
            value = ops[type(node.op)](left, right)
            if abs(value) > 1e100:
                raise ValueError("Результат слишком велик")
            return value
        if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
            return ops[type(node.op)](evaluate(node.operand))
        raise ValueError("Недопустимое выражение")

    try:
        tree = ast.parse(expression, mode="eval")
        return str(evaluate(tree))
    except Exception as exc:
        return f"Не удалось вычислить выражение: {exc}"


@mcp.tool()
def get_current_datetime() -> str:
    """Возвращает текущие дату и время UTC."""
    return datetime.now(timezone.utc).isoformat()


@mcp.tool()
def extract_key_points(text: str, max_points: int = 7) -> str:
    """Делит предоставленный текст на смысловые абзацы и возвращает первые ключевые фрагменты; не заменяет AI-суммаризацию."""
    if not text.strip():
        return "Передайте текст для обработки."
    limit = max(1, min(int(max_points), 12))
    paragraphs = [p.strip() for p in text.replace("\r", "").split("\n") if p.strip()]
    if not paragraphs:
        paragraphs = [s.strip() for s in text.split(".") if s.strip()]
    return "\n".join(f"• {p[:700]}" for p in paragraphs[:limit])



PRESENTATIONS_DIR = Path("/tmp/universal-mcp-presentations")
PRESENTATIONS_DIR.mkdir(parents=True, exist_ok=True)
PUBLIC_BASE_URL = os.environ.get(
    "PUBLIC_BASE_URL",
    "https://universal-mcp-assistant.onrender.com",
)


@mcp.tool()
def create_presentation(
    title: str,
    slides_json: str,
    design: str = "midnight",
    subtitle: str = "",
) -> str:
    """Создаёт профессиональную презентацию PowerPoint 16:9 с продуманной арт-дирекцией.
    slides_json — JSON-массив с объектами слайдов. Поддерживаемые поля:
    heading, type (cover|statement|cards|split|process|timeline|quote|stats|comparison|section|bullets|closing),
    bullets (список строк), subtitle, kicker, image_url, quote, author, stats (список {value,label}),
    columns (список {title,text}), steps (список строк), left_title, right_title, left, right.
    Дизайн: auto, midnight, clinical, editorial, minimal, vibrant, dark, neon, swiss, pastel, luxury, blueprint, sunset, organic, brutalist.
    Дополнительные типы: hero, image_text, callout, grid, big_number, diagram.
    При design=auto стиль выбирается по теме. Чередуйте композиции и визуальные акценты.
    Один слайд — одна главная мысль. Короткий текст, крупная типографика, выразительная иерархия.
    Не используйте один и тот же тип слайда более двух раз подряд.
    """
    try:
        import json
        from io import BytesIO
        from urllib.parse import urlparse
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
        from pptx.util import Inches, Pt

        if not title.strip():
            return "Укажите название презентации."
        slides_data = json.loads(slides_json)
        if not isinstance(slides_data, list) or not slides_data:
            return "Передайте непустой JSON-массив с содержимым слайдов."
        if len(slides_data) > 24:
            return "За один раз можно создать не более 24 содержательных слайдов."

        palettes = {
            "midnight": {"bg":"101827","panel":"1B2940","accent":"62D6C7","accent2":"8DA8FF","text":"F4F7FC","muted":"AAB7CA","white":"FFFFFF"},
            "clinical": {"bg":"F3F7FA","panel":"FFFFFF","accent":"087E8B","accent2":"65A9C0","text":"173042","muted":"607789","white":"FFFFFF"},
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
        requested_design = design.strip().lower()
        if requested_design == "auto":
            topic = title.lower()
            if any(word in topic for word in ("мед", "клинич", "уролог", "диагност", "пациент")):
                requested_design = "clinical"
            elif any(word in topic for word in ("бренд", "мода", "дизайн", "искусств", "креатив")):
                requested_design = "editorial"
            elif any(word in topic for word in ("технолог", "ai", "ии", "будущ")):
                requested_design = "neon"
            else:
                requested_design = "swiss"
        if requested_design == "clinical-editorial":
            requested_design = "clinical"
        p = palettes.get(requested_design, palettes["midnight"])
        def rgb(hex_value):
            return RGBColor.from_string(hex_value)
        def add_text(slide, text, x, y, w, h, size=20, color=None, bold=False,
                     font="Aptos", align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.MIDDLE,
                     margin=0.04, italic=False):
            shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
            tf = shape.text_frame
            tf.clear()
            tf.word_wrap = True
            tf.margin_left = Inches(margin); tf.margin_right = Inches(margin)
            tf.margin_top = Inches(margin); tf.margin_bottom = Inches(margin)
            tf.vertical_anchor = valign
            para = tf.paragraphs[0]
            para.text = str(text)
            para.alignment = align
            para.font.name = font
            para.font.size = Pt(size)
            para.font.bold = bold
            para.font.italic = italic
            para.font.color.rgb = rgb(color or p["text"])
            return shape
        def rect(slide, x, y, w, h, fill, radius=False, line=None):
            shape = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                Inches(x), Inches(y), Inches(w), Inches(h))
            shape.fill.solid(); shape.fill.fore_color.rgb = rgb(fill)
            if line:
                shape.line.color.rgb = rgb(line)
            else:
                shape.line.fill.background()
            if radius:
                try: shape.adjustments[0] = 0.08
                except Exception: pass
            return shape
        def base_slide():
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = rgb(p["bg"])
            return slide
        def add_footer(slide, number):
            add_text(slide, f"{number:02d}", 12.35, 7.08, .45, .2, 9, p["muted"], align=PP_ALIGN.RIGHT)
            rect(slide, .55, 7.18, 11.55, .012, p["panel"])
        def heading(slide, text, kicker=""):
            if kicker:
                add_text(slide, kicker.upper(), .72, .38, 10.8, .28, 9, p["accent"], True)
            add_text(slide, text, .68, .78, 11.9, .8, 27, p["text"], True, "Aptos Display")
        def add_bullets(slide, bullets, x=.9, y=2.0, w=11.2, h=4.5, size=19):
            items = bullets[:6]
            if not items: return
            row_h = min(.78, h / len(items))
            for i, item in enumerate(items):
                yy = y + i * row_h
                rect(slide, x, yy + .18, .10, .10, p["accent"], radius=True)
                add_text(slide, item, x + .27, yy, w - .3, row_h - .03, size, p["text"])
        def add_image(slide, url, x, y, w, h):
            if not url: return False
            try:
                parsed = urlparse(str(url))
                if parsed.scheme not in ("https", "http") or not parsed.hostname:
                    return False
                response = requests.get(str(url), timeout=12, stream=True,
                                        headers={"User-Agent": USER_AGENT})
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if not content_type.startswith("image/"):
                    return False
                data = response.content
                if len(data) > 8_000_000: return False
                slide.shapes.add_picture(BytesIO(data), Inches(x), Inches(y),
                                         width=Inches(w), height=Inches(h))
                return True
            except Exception:
                return False

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        # Cover with a strong editorial composition.
        cover = base_slide()
        rect(cover, 9.15, 0, 4.18, 7.5, p["panel"])
        rect(cover, 9.55, .72, 2.85, .10, p["accent"])
        add_text(cover, "PRESENTATION / " + design.upper(), .78, .62, 7.8, .3, 10, p["accent"], True)
        add_text(cover, title.strip(), .78, 1.65, 7.8, 2.65, 37, p["text"], True, "Aptos Display")
        if subtitle:
            add_text(cover, subtitle, .82, 4.48, 7.3, 1.05, 17, p["muted"])
        add_text(cover, "INSIGHT  •  STRUCTURE  •  DESIGN", .82, 6.55, 7.6, .3, 9, p["muted"], True)
        # Abstract geometric motif, no stock-template clipart.
        for i, (x, y, d, col) in enumerate([(9.75,1.55,1.45,p["accent"]),(11.05,2.55,1.0,p["accent2"]),(10.05,3.55,.62,p["text"]),(11.15,4.35,1.45,p["accent"])]):
            circ = cover.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
            circ.fill.solid(); circ.fill.fore_color.rgb = rgb(col); circ.line.fill.background()
        add_footer(cover, 1)

        for index, item in enumerate(slides_data, 2):
            if not isinstance(item, dict):
                return f"Слайд {index-1}: ожидается объект."
            title_text = str(item.get("heading", "")).strip()
            kind = str(item.get("type", "bullets")).lower()
            if not title_text and kind not in ("quote", "stats", "closing"):
                return f"Слайд {index-1}: укажите heading."
            slide = base_slide()
            kicker = str(item.get("kicker", f"РАЗДЕЛ {index-1:02d}"))
            if kind == "section":
                rect(slide, 0, 0, .22, 7.5, p["accent"])
                add_text(slide, kicker.upper(), .9, 1.55, 10.5, .35, 11, p["accent"], True)
                add_text(slide, title_text, .86, 2.05, 10.8, 2.0, 36, p["text"], True, "Aptos Display")
                if item.get("subtitle"): add_text(slide, item["subtitle"], .9, 4.35, 9.5, .8, 18, p["muted"])
            elif kind == "statement":
                add_text(slide, kicker.upper(), .9, .8, 10.8, .3, 10, p["accent"], True)
                add_text(slide, title_text, .85, 1.55, 11.3, 2.5, 34, p["text"], True, "Aptos Display")
                if item.get("subtitle"): add_text(slide, item["subtitle"], .9, 4.55, 9.7, .85, 18, p["muted"])
                rect(slide, .9, 5.85, 1.25, .08, p["accent"])
            elif kind == "cards":
                heading(slide, title_text, kicker)
                cols = item.get("columns", [])
                if not cols:
                    cols = [{"title":f"КЛЮЧ {i+1}","text":v} for i,v in enumerate(item.get("bullets", [])[:4])]
                n = min(len(cols), 4)
                if n:
                    gap = .22; cw = (11.9 - gap*(n-1))/n
                    for j, c in enumerate(cols[:n]):
                        x = .72 + j*(cw+gap)
                        rect(slide, x, 2.05, cw, 3.95, p["panel"], radius=True)
                        rect(slide, x+.22, 2.35, .55, .06, p["accent"] if j%2==0 else p["accent2"])
                        add_text(slide, str(c.get("title","")), x+.22, 2.72, cw-.44, .75, 17, p["text"], True)
                        add_text(slide, str(c.get("text","")), x+.22, 3.55, cw-.44, 1.9, 13, p["muted"], valign=MSO_ANCHOR.TOP)
            elif kind == "split":
                heading(slide, title_text, kicker)
                left = item.get("left", item.get("bullets", [""])[0] if item.get("bullets") else "")
                right = item.get("right", item.get("subtitle", ""))
                rect(slide, .75, 2.05, 5.75, 3.95, p["panel"], radius=True)
                rect(slide, 6.78, 2.05, 5.75, 3.95, p["panel"], radius=True)
                add_text(slide, str(item.get("left_title","КОНТЕКСТ")), 1.05, 2.35, 5.1, .4, 11, p["accent"], True)
                add_text(slide, str(left), 1.05, 2.95, 5.0, 2.4, 19, p["text"], True, valign=MSO_ANCHOR.TOP)
                add_text(slide, str(item.get("right_title","ВЫВОД")), 7.08, 2.35, 5.1, .4, 11, p["accent2"], True)
                add_text(slide, str(right), 7.08, 2.95, 5.0, 2.4, 19, p["text"], True, valign=MSO_ANCHOR.TOP)
            elif kind == "process" or kind == "timeline":
                heading(slide, title_text, kicker)
                steps = item.get("steps", item.get("bullets", []))[:6]
                if steps:
                    yline = 3.55
                    rect(slide, 1.05, yline, 11.0, .035, p["panel"])
                    gap = 11.0 / len(steps)
                    for j, step in enumerate(steps):
                        cx = 1.05 + gap*(j+.5)
                        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx-.13), Inches(yline-.11), Inches(.26), Inches(.26))
                        dot.fill.solid(); dot.fill.fore_color.rgb = rgb(p["accent"] if j%2==0 else p["accent2"]); dot.line.fill.background()
                        add_text(slide, f"{j+1:02d}", cx-.28, 2.55, .56, .35, 11, p["accent"], True, align=PP_ALIGN.CENTER)
                        add_text(slide, str(step), cx-gap*.43, 3.95, gap*.86, 1.55, 13, p["text"], True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.TOP)
            elif kind == "quote":
                quote = str(item.get("quote", title_text))
                add_text(slide, "“", .8, 1.0, 1.1, 1.2, 68, p["accent"], True, "Georgia")
                add_text(slide, quote, 1.55, 1.75, 10.2, 2.9, 29, p["text"], True, "Aptos Display")
                if item.get("author"): add_text(slide, str(item["author"]), 1.62, 5.15, 9.7, .45, 13, p["muted"])
            elif kind == "stats":
                heading(slide, title_text or "Ключевые показатели", kicker)
                stats = item.get("stats", [])
                n = min(len(stats), 4)
                if n:
                    gap = .25; cw = (11.9-gap*(n-1))/n
                    for j, st in enumerate(stats[:n]):
                        x=.72+j*(cw+gap)
                        rect(slide,x,2.25,cw,3.2,p["panel"],radius=True)
                        add_text(slide,str(st.get("value","—")),x+.2,2.8,cw-.4,1.0,32,p["accent"] if j%2==0 else p["accent2"],True,"Aptos Display",align=PP_ALIGN.CENTER)
                        add_text(slide,str(st.get("label","")),x+.25,4.0,cw-.5,.8,13,p["muted"],align=PP_ALIGN.CENTER)
            elif kind == "comparison":
                heading(slide, title_text, kicker)
                left = item.get("left", ""); right = item.get("right", "")
                for j,(label,body) in enumerate([(item.get("left_title","ВАРИАНТ А"),left),(item.get("right_title","ВАРИАНТ Б"),right)]):
                    x=.78+j*6.05
                    rect(slide,x,2.05,5.75,4.1,p["panel"],radius=True)
                    add_text(slide,str(label),x+.32,2.38,5.0,.4,12,p["accent"] if j==0 else p["accent2"],True)
                    add_text(slide,str(body),x+.32,3.0,5.0,2.55,17,p["text"],valign=MSO_ANCHOR.TOP)
            elif kind == "hero":
                add_text(slide, kicker.upper(), .85, .72, 10.8, .3, 10, p["accent"], True)
                add_text(slide, title_text, .82, 1.35, 11.5, 1.35, 34, p["text"], True, "Aptos Display")
                if item.get("image_url"):
                    add_image(slide, item["image_url"], .85, 3.0, 11.65, 3.2)
                elif item.get("subtitle"):
                    add_text(slide, item["subtitle"], .9, 3.15, 9.8, 1.6, 24, p["muted"], True)
            elif kind == "image_text":
                heading(slide, title_text, kicker)
                image_url = item.get("image_url")
                if image_url:
                    add_image(slide, image_url, .78, 2.0, 6.1, 4.25)
                rect(slide, 7.15, 2.0, 5.35, 4.25, p["panel"], radius=True)
                add_text(slide, str(item.get("subtitle", "")), 7.5, 2.35, 4.65, .9, 17, p["accent"], True)
                add_bullets(slide, item.get("bullets", []), 7.45, 3.35, 4.6, 2.5, 14)
            elif kind == "callout":
                heading(slide, title_text, kicker)
                rect(slide, .85, 2.05, 11.65, 3.95, p["panel"], radius=True)
                rect(slide, .85, 2.05, .14, 3.95, p["accent"])
                add_text(slide, str(item.get("subtitle", item.get("quote", ""))), 1.35, 2.55, 10.4, 2.4, 27, p["text"], True, "Aptos Display")
            elif kind == "grid":
                heading(slide, title_text, kicker)
                cells = item.get("columns", [])
                if not cells:
                    cells = [{"title":f"ТЕЗИС {i+1}","text":v} for i,v in enumerate(item.get("bullets", [])[:6])]
                n = min(len(cells), 6)
                for j, cell in enumerate(cells[:n]):
                    col, row = j % 3, j // 3
                    x, y = .78 + col*4.02, 2.0 + row*2.08
                    rect(slide, x, y, 3.78, 1.78, p["panel"], radius=True)
                    add_text(slide, str(cell.get("title","")), x+.2, y+.18, 3.35, .42, 14, p["accent"] if j%2==0 else p["accent2"], True)
                    add_text(slide, str(cell.get("text","")), x+.2, y+.68, 3.35, .85, 12, p["text"], valign=MSO_ANCHOR.TOP)
            elif kind == "big_number":
                heading(slide, title_text, kicker)
                value = str(item.get("value", (item.get("stats") or [{"value":"—"}])[0].get("value","—")))
                label = str(item.get("label", item.get("subtitle", "")))
                add_text(slide, value, .95, 2.0, 5.4, 2.25, 68, p["accent"], True, "Aptos Display")
                add_text(slide, label, 6.15, 2.45, 5.8, 1.5, 23, p["text"], True)
                rect(slide, .98, 5.1, 10.8, .06, p["accent2"])
            elif kind == "diagram":
                heading(slide, title_text, kicker)
                nodes = item.get("steps", item.get("bullets", []))[:5]
                if nodes:
                    n = len(nodes)
                    width = 11.35 / n
                    for j, node in enumerate(nodes):
                        x = .8 + j*width
                        rect(slide, x, 2.65, width-.18, 2.15, p["panel"], radius=True)
                        add_text(slide, f"{j+1:02d}", x+.12, 2.85, width-.42, .35, 12, p["accent"], True, align=PP_ALIGN.CENTER)
                        add_text(slide, str(node), x+.12, 3.35, width-.42, 1.15, 13, p["text"], True, align=PP_ALIGN.CENTER)
                        if j < n-1:
                            add_text(slide, "→", x+width-.22, 3.4, .35, .5, 20, p["accent2"], True, align=PP_ALIGN.CENTER)
            elif kind == "closing":
                add_text(slide, "ГЛАВНОЕ", .9, 1.2, 10.5, .3, 10, p["accent"], True)
                add_text(slide, title_text or "Спасибо за внимание", .85, 2.0, 11.0, 1.5, 37, p["text"], True, "Aptos Display")
                if item.get("subtitle"): add_text(slide, item["subtitle"], .9, 4.0, 10.0, .9, 18, p["muted"])
                rect(slide,.9,5.65,1.45,.09,p["accent"])
            else:
                heading(slide, title_text, kicker)
                bullets = item.get("bullets", [])
                add_bullets(slide, bullets, size=17 if len(bullets)>4 else 19)
            # Optional photo/illustration area; preserve layout if remote image fails.
            image_url = item.get("image_url")
            if image_url and kind not in ("cards","stats","process","timeline","quote","closing"):
                if add_image(slide, image_url, 8.15, 2.05, 4.35, 3.95):
                    # Add a subtle accent edge to integrate the image into the layout.
                    rect(slide, 8.15, 2.05, .07, 3.95, p["accent"])
            add_footer(slide, index)

        filename = f"presentation-{uuid.uuid4().hex[:12]}.pptx"
        output_path = PRESENTATIONS_DIR / filename
        prs.save(str(output_path))
        return (
            f"Презентация создана: {len(slides_data)+1} слайдов, стиль «{requested_design}». "
            f"Скачать: {PUBLIC_BASE_URL}/download/{filename}"
        )
    except json.JSONDecodeError:
        return "Не удалось прочитать slides_json. Передайте корректный JSON-массив."
    except Exception as exc:
        return f"Не удалось создать презентацию: {type(exc).__name__}: {exc}"


@mcp.custom_route("/download/{filename}", methods=["GET"])
async def download_presentation(request):
    from starlette.responses import FileResponse, PlainTextResponse

    filename = request.path_params.get("filename", "")
    if not filename.startswith("presentation-") or not filename.endswith(".pptx"):
        return PlainTextResponse("Некорректное имя файла", status_code=400)
    file_path = PRESENTATIONS_DIR / filename
    if not file_path.is_file():
        return PlainTextResponse("Файл не найден. Возможно, сервер перезапускался.", status_code=404)
    return FileResponse(
        str(file_path),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        filename=filename,
    )


IMAGES_DIR = Path("/tmp/universal-mcp-images")
IMAGES_DIR.mkdir(parents=True, exist_ok=True)


@mcp.tool()
def list_image_styles() -> str:
    """Показывает каталог художественных стилей и цветовых направлений генератора изображений."""
    styles = {
        "Фотография": ["photorealistic", "cinematic", "fashion", "macro", "documentary", "product", "architecture"],
        "Живопись": ["oil_painting", "watercolor", "gouache", "acrylic", "impressionism", "expressionism", "classical_painting"],
        "Иллюстрация": ["editorial", "illustration", "storybook", "comic", "manga", "anime", "flat_vector", "line_art"],
        "Дизайн": ["poster", "art_deco", "bauhaus", "minimalism", "surrealism", "concept_art", "fantasy", "pixel_art"],
        "Объём и материалы": ["3d", "clay_3d", "isometric", "paper_cut", "origami", "neon", "vintage_film"],
    }
    palettes = ["auto", "warm", "cool", "pastel", "earth", "monochrome", "vivid", "jewel", "neon", "muted"]
    return "СТИЛИ\\n" + "\\n".join(f"{category}: {', '.join(items)}" for category, items in styles.items()) + "\\n\\nПАЛИТРЫ: " + ", ".join(palettes)


@mcp.tool()
def generate_image(
    prompt: str,
    style: str = "editorial",
    palette: str = "auto",
    composition: str = "balanced",
    steps: int = 8,
) -> str:
    """Создаёт изображение через Cloudflare Workers AI FLUX.1 schnell.
    style: photorealistic, cinematic, fashion, macro, documentary, product, architecture,
    editorial, illustration, storybook, comic, manga, anime, flat_vector, line_art,
    oil_painting, watercolor, gouache, acrylic, impressionism, expressionism,
    classical_painting, poster, art_deco, bauhaus, minimalism, surrealism, concept_art,
    fantasy, pixel_art, 3d, clay_3d, isometric, paper_cut, origami, neon, vintage_film.
    palette: auto, warm, cool, pastel, earth, monochrome, vivid, jewel, neon, muted.
    composition: balanced, centered, rule_of_thirds, close_up, wide, symmetrical, dynamic.
    """
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        return "Не настроены CLOUDFLARE_ACCOUNT_ID и CLOUDFLARE_API_TOKEN в Render Environment."
    if not prompt or not prompt.strip():
        return "Опишите, что нужно изобразить."
    if len(prompt) > 1500:
        return "Сократите описание до 1500 символов."

    style_guides = {
        "editorial": "Premium editorial art direction, refined visual storytelling, elegant art direction, precise details.",
        "photorealistic": "Photorealistic professional photography, believable materials and skin, natural light, accurate optics.",
        "cinematic": "Cinematic film still, intentional lens choice, layered lighting, atmospheric depth, film color grading.",
        "fashion": "High-end fashion campaign, sophisticated styling, sculptural pose, luxury editorial photography.",
        "macro": "Extreme macro photography, precise micro-textures, shallow depth of field, controlled studio light.",
        "documentary": "Authentic documentary photography, natural available light, candid composition, realistic environment.",
        "product": "Premium commercial product photography, precise silhouette, tactile materials, controlled reflections.",
        "architecture": "Architectural photography, coherent perspective, carefully composed geometry, realistic materials.",
        "illustration": "Polished contemporary illustration, expressive shapes, deliberate line quality, cohesive art direction.",
        "storybook": "Whimsical hand-painted storybook illustration, expressive characters, layered painterly detail.",
        "comic": "Professional graphic novel art, confident ink contours, expressive staging, controlled halftone texture.",
        "manga": "Detailed manga illustration, expressive linework, dynamic framing, intentional screentone shading.",
        "anime": "High-quality anime key visual, clean expressive design, nuanced cel shading, cinematic composition.",
        "flat_vector": "Clean vector illustration, geometric forms, crisp edges, deliberate negative space.",
        "line_art": "Elegant hand-drawn line art, varied line weight, confident contours, restrained shading.",
        "oil_painting": "Museum-quality oil painting, layered brushwork, rich pigment, convincing light and form.",
        "watercolor": "Expressive watercolor painting, transparent washes, natural pigment blooms, textured paper.",
        "gouache": "Opaque gouache illustration, matte pigment, bold simplified shapes, refined color blocking.",
        "acrylic": "Contemporary acrylic painting, confident brushstrokes, saturated pigments, tactile painted surface.",
        "impressionism": "Impressionist painting, broken color, lively brushwork, atmospheric natural light.",
        "expressionism": "Expressive modern painting, emotional forms, energetic brushwork, purposeful color contrast.",
        "classical_painting": "Classical fine-art painting, balanced composition, modeled volume, subtle chiaroscuro.",
        "poster": "Art-directed collectible poster, striking hierarchy, bold graphic shapes, intentional empty space.",
        "art_deco": "Art Deco design, elegant symmetry, stepped geometry, ornamental detail, metallic accents.",
        "bauhaus": "Bauhaus-inspired design, functional geometry, primary shapes, disciplined grid and typography space.",
        "minimalism": "Refined minimalist artwork, essential forms, generous negative space, subtle material contrast.",
        "surrealism": "Dreamlike surrealist fine art, unexpected visual associations, precise painterly atmosphere.",
        "concept_art": "Professional entertainment concept art, strong silhouette design, environmental storytelling, rich depth.",
        "fantasy": "High-end fantasy illustration, imaginative worldbuilding, intricate forms, atmospheric scale.",
        "pixel_art": "Intentional high-resolution pixel art, controlled limited palette, crisp pixel clusters.",
        "3d": "Premium 3D render, physically plausible materials, global illumination, refined studio lighting.",
        "clay_3d": "Tactile clay 3D illustration, soft sculpted forms, subtle fingerprints, gentle studio shadows.",
        "isometric": "Precise isometric illustration, consistent perspective, clean geometry, readable spatial layers.",
        "paper_cut": "Layered paper-cut artwork, crisp cut edges, dimensional paper shadows, tactile color layers.",
        "origami": "Sculptural origami artwork, folded geometric planes, realistic paper texture and shadows.",
        "neon": "Polished neon-lit artwork, luminous tubes, controlled glow, deep tonal contrast.",
        "vintage_film": "Analog vintage film photography, organic grain, gentle halation, restrained nostalgic color."
    }
    palette_guides = {
        "auto": "Choose a harmonious palette that supports the subject and mood.",
        "warm": "Warm palette: amber, ochre, terracotta, warm reds and golden highlights.",
        "cool": "Cool palette: deep blue, teal, cyan, slate and restrained cool highlights.",
        "pastel": "Soft pastel palette with gentle transitions and controlled contrast.",
        "earth": "Natural earth palette: clay, sand, olive, umber and muted greens.",
        "monochrome": "Sophisticated monochrome palette with a full range of tonal values.",
        "vivid": "Vivid saturated palette with deliberate complementary color accents.",
        "jewel": "Rich jewel tones: emerald, sapphire, ruby, amethyst and deep teal.",
        "neon": "Electric neon palette with luminous accents against controlled dark values.",
        "muted": "Muted sophisticated palette, low saturation, nuanced tonal relationships."
    }
    composition_guides = {
        "balanced": "Balanced professional composition with clear focal hierarchy.",
        "centered": "Centered iconic composition with deliberate symmetry and clean margins.",
        "rule_of_thirds": "Composition guided by the rule of thirds and intentional negative space.",
        "close_up": "Close-up framing that emphasizes the subject's form, texture and expression.",
        "wide": "Wide establishing composition with environmental context and layered depth.",
        "symmetrical": "Carefully controlled symmetrical composition and visual rhythm.",
        "dynamic": "Dynamic diagonal composition, purposeful movement and energetic visual flow."
    }

    selected_style = style.strip().lower().replace("-", "_").replace(" ", "_")
    selected_palette = palette.strip().lower()
    selected_composition = composition.strip().lower().replace("-", "_").replace(" ", "_")
    if selected_style not in style_guides:
        return "Неизвестный стиль. Вызовите list_image_styles, чтобы увидеть каталог."
    if selected_palette not in palette_guides:
        return "Неизвестная палитра. Допустимо: " + ", ".join(palette_guides)
    if selected_composition not in composition_guides:
        return "Неизвестная композиция. Допустимо: " + ", ".join(composition_guides)

    art_direction = (
        f"Art style: {style_guides[selected_style]} "
        f"Color direction: {palette_guides[selected_palette]} "
        f"Composition: {composition_guides[selected_composition]} "
        "Professional art direction, coherent anatomy and perspective, intentional shapes, "
        "clear focal point, refined lighting, rich but controlled detail. "
        "Avoid visual clutter, malformed anatomy, extra fingers, watermarks, logos and unintended text."
    )
    full_prompt = f"{prompt.strip()}. {art_direction}"
    if len(full_prompt) > 2048:
        full_prompt = full_prompt[:2048]

    try:
        response = requests.post(
            f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell",
            headers={"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"},
            json={"prompt": full_prompt, "steps": max(4, min(int(steps), 8))},
            timeout=180,
        )
        if response.status_code != 200:
            try:
                detail = response.json()
                message = detail.get("errors", [{}])[0].get("message", response.text[:500])
            except Exception:
                message = response.text[:500]
            return f"Cloudflare AI вернул ошибку HTTP {response.status_code}: {message}"
        payload = response.json()
        image_b64 = (payload.get("result") or {}).get("image")
        if not image_b64:
            return "Cloudflare ответил без изображения. Проверьте доступность модели и квоту Workers AI."
        import base64
        image_bytes = base64.b64decode(image_b64, validate=True)
        if len(image_bytes) < 1000:
            return "Получен некорректный или пустой файл изображения."
        filename = f"image-{uuid.uuid4().hex[:12]}.jpg"
        output_path = IMAGES_DIR / filename
        output_path.write_bytes(image_bytes)
        return (
            f"Изображение создано: стиль «{selected_style}», палитра «{selected_palette}», "
            f"композиция «{selected_composition}». Скачать: {PUBLIC_BASE_URL}/image/{filename}"
        )
    except requests.Timeout:
        return "Генерация заняла слишком много времени. Попробуйте ещё раз с более коротким описанием."
    except Exception as exc:
        return f"Не удалось создать изображение: {type(exc).__name__}: {exc}"


@mcp.custom_route("/image/{filename}", methods=["GET"])
async def download_image(request):
    from starlette.responses import FileResponse, PlainTextResponse

    filename = request.path_params.get("filename", "")
    if not filename.startswith("image-") or not filename.endswith(".jpg"):
        return PlainTextResponse("Некорректное имя файла", status_code=400)
    file_path = IMAGES_DIR / filename
    if not file_path.is_file():
        return PlainTextResponse("Файл не найден. Возможно, сервер перезапускался.", status_code=404)
    return FileResponse(str(file_path), media_type="image/jpeg", filename=filename)


# Telegram task assistant. Access is restricted to one explicitly allowed Telegram user.
TELEGRAM_TASKS_PATH = "telegram/tasks.json"
TELEGRAM_BRANCH = "learning-memory"


def _telegram_config():
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    allowed_id = os.environ.get("TELEGRAM_ALLOWED_USER_ID", "").strip()
    if not bot_token or not allowed_id:
        raise RuntimeError("Добавьте TELEGRAM_BOT_TOKEN и TELEGRAM_ALLOWED_USER_ID в Render Environment.")
    if not allowed_id.isdigit():
        raise RuntimeError("TELEGRAM_ALLOWED_USER_ID должен содержать только цифры.")
    return bot_token, int(allowed_id)


def _telegram_headers():
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Не настроен GITHUB_TOKEN для постоянного хранения задач.")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _telegram_read_tasks():
    repo = os.environ.get("GITHUB_REPOSITORY", "arturkim357-arch/universal-mcp-assistant").strip()
    url = f"https://api.github.com/repos/{repo}/contents/{TELEGRAM_TASKS_PATH}?ref={TELEGRAM_BRANCH}"
    response = requests.get(url, headers=_telegram_headers(), timeout=20)
    if response.status_code == 404:
        return [], None, repo
    if response.status_code >= 400:
        raise RuntimeError(f"Хранилище задач недоступно: GitHub HTTP {response.status_code}. Проверьте права GITHUB_TOKEN.")
    import base64
    payload = response.json()
    raw = base64.b64decode(payload.get("content", "")).decode("utf-8")
    data = json.loads(raw) if raw.strip() else {"tasks": []}
    return data.get("tasks", []), payload.get("sha"), repo


def _telegram_write_tasks(tasks, sha, repo):
    import base64
    url = f"https://api.github.com/repos/{repo}/contents/{TELEGRAM_TASKS_PATH}"
    body = json.dumps({"tasks": tasks[-300:]}, ensure_ascii=False, indent=2).encode("utf-8")
    payload = {
        "message": "Update Telegram task list",
        "content": base64.b64encode(body).decode("ascii"),
        "branch": TELEGRAM_BRANCH,
    }
    if sha:
        payload["sha"] = sha
    response = requests.put(url, headers=_telegram_headers(), json=payload, timeout=20)
    if response.status_code >= 400:
        raise RuntimeError(f"Не удалось сохранить задачи: GitHub HTTP {response.status_code}.")
    return True


def _telegram_add_task_text(task_text):
    task_text = (task_text or "").strip()
    if not task_text:
        return "Напишите задачу после команды /task."
    if len(task_text) > 500:
        return "Слишком длинная задача: максимум 500 символов."
    tasks, sha, repo = _telegram_read_tasks()
    next_id = max([int(t.get("id", 0)) for t in tasks] or [0]) + 1
    tasks.append({
        "id": next_id,
        "text": task_text,
        "status": "open",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
    })
    _telegram_write_tasks(tasks, sha, repo)
    return f"Задача #{next_id} добавлена."


def _telegram_list_tasks_text():
    tasks, _, _ = _telegram_read_tasks()
    if not tasks:
        return "Список задач пуст."
    lines = []
    for task in tasks[-40:]:
        mark = "✓" if task.get("status") == "done" else "○"
        lines.append(f"{mark} #{task.get('id')}: {task.get('text')}")
    return "\n".join(lines)


def _telegram_complete_task(task_id):
    tasks, sha, repo = _telegram_read_tasks()
    for task in tasks:
        if int(task.get("id", -1)) == int(task_id):
            if task.get("status") == "done":
                return f"Задача #{task_id} уже отмечена выполненной."
            task["status"] = "done"
            task["completed_at"] = datetime.now(timezone.utc).isoformat()
            _telegram_write_tasks(tasks, sha, repo)
            return f"Задача #{task_id} отмечена выполненной."
    return f"Задача #{task_id} не найдена."


def _telegram_send(chat_id, message):
    token, _ = _telegram_config()
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": message[:4000]},
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


@mcp.tool()
def telegram_setup_webhook() -> str:
    """Подключает Telegram-бота к MCP-серверу через защищённый webhook."""
    try:
        token, _ = _telegram_config()
        import hashlib
        secret = hashlib.sha256(token.encode("utf-8")).hexdigest()
        response = requests.post(
            f"https://api.telegram.org/bot{token}/setWebhook",
            json={
                "url": PUBLIC_BASE_URL.rstrip("/") + "/telegram/webhook",
                "secret_token": secret,
                "allowed_updates": ["message"],
                "drop_pending_updates": True,
            },
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()
        return "Webhook подключён." if result.get("ok") else f"Telegram не подтвердил подключение: {result}"
    except Exception as exc:
        return f"Не удалось подключить Telegram: {type(exc).__name__}: {exc}"


@mcp.tool()
def telegram_list_tasks() -> str:
    """Показывает задачи, сохранённые через Telegram-бота."""
    try:
        return _telegram_list_tasks_text()
    except Exception as exc:
        return f"Не удалось получить задачи: {type(exc).__name__}: {exc}"


@mcp.tool()
def telegram_add_task(task: str) -> str:
    """Добавляет задачу в общий список Telegram и Алисы."""
    try:
        return _telegram_add_task_text(task)
    except Exception as exc:
        return f"Не удалось добавить задачу: {type(exc).__name__}: {exc}"


@mcp.tool()
def telegram_complete_task(task_id: int) -> str:
    """Отмечает задачу выполненной по её номеру."""
    try:
        return _telegram_complete_task(task_id)
    except Exception as exc:
        return f"Не удалось завершить задачу: {type(exc).__name__}: {exc}"


@mcp.custom_route("/telegram/webhook", methods=["POST"])
async def telegram_webhook(request):
    from starlette.responses import JSONResponse
    try:
        token, allowed_id = _telegram_config()
        import hashlib
        expected = hashlib.sha256(token.encode("utf-8")).hexdigest()
        supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not supplied or not __import__("hmac").compare_digest(supplied, expected):
            return JSONResponse({"ok": False}, status_code=403)
        update = await request.json()
        message = update.get("message") or {}
        sender = message.get("from") or {}
        chat = message.get("chat") or {}
        text_value = (message.get("text") or "").strip()
        if int(sender.get("id", 0)) != allowed_id or not chat.get("id"):
            return JSONResponse({"ok": True})
        if not text_value:
            answer = "Пока поддерживаются текстовые команды. Напишите /help."
        elif text_value.startswith("/start") or text_value.startswith("/help"):
            answer = (
                "Управление задачами:\\n"
                "/task текст задачи — добавить\\n"
                "/list — показать список\\n"
                "/done номер — отметить выполненной\\n"
                "/help — помощь"
            )
        elif text_value.startswith("/task"):
            answer = _telegram_add_task_text(text_value[5:].strip())
        elif text_value.startswith("/list"):
            answer = _telegram_list_tasks_text()
        elif text_value.startswith("/done"):
            parts = text_value.split(maxsplit=1)
            if len(parts) != 2 or not parts[1].isdigit():
                answer = "Формат: /done номер"
            else:
                answer = _telegram_complete_task(int(parts[1]))
        else:
            answer = "Команда не распознана. Напишите /help."
        _telegram_send(chat["id"], answer)
        return JSONResponse({"ok": True})
    except Exception as exc:
        # Return 200 to avoid Telegram retry storms; details remain in Render logs.
        print(f"Telegram webhook error: {type(exc).__name__}: {exc}")
        return JSONResponse({"ok": True})


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request):
    from starlette.responses import JSONResponse
    return JSONResponse({"status": "ok"})


# Alice sends MCP requests with POST, so expose Streamable HTTP at /sse.
app = mcp.streamable_http_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
