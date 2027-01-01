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
    instructions=(
        "Выполняй команду сразу, если данных достаточно. Отвечай кратко, если не запрошены детали. "
        "Для простой задачи выбирай минимально достаточный инструмент. "
        "Не запрашивай повторно уже полученные сведения и не дублируй вызовы. "
        "Независимые операции чтения выполняй параллельно, если клиент это поддерживает. "
        "Сравнивай модели только по запросу. Сохраняй проверку фактов, особенно медицинских, "
        "и необходимые подтверждения действий. Сообщай об успехе только после проверки результата."
    ),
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

# Reusable agent-skill discovery workflow.
from find_skills_engine import register_skills_tools
register_skills_tools(mcp)

# Project-installed design, writing and presentation skills.
from skills_catalog_engine import register_skill_catalog_tools
register_skill_catalog_tools(mcp)

# UI/UX Pro Max local design knowledge base and BM25 search.
from ui_ux_pro_max_engine import register_ui_ux_pro_max_tools
register_ui_ux_pro_max_tools(mcp)

# Independent public-web OSINT search tools (no Blackbird source bundled).
from public_osint_engine import register_public_osint_tools
register_public_osint_tools(mcp)

# Blackbird OSINT CLI adapter (upstream source is installed separately).
from blackbird_mcp_adapter import register_blackbird_tools
register_blackbird_tools(mcp)

# Read-only connectors to official U.S. public healthcare data APIs.
from healthcare_public_data_engine import register_healthcare_tools
register_healthcare_tools(mcp)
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



# Professional editable PowerPoint generator.
from presentation_engine import register_presentation_tools
register_presentation_tools(mcp)

# Impeccable-inspired design review and quality tools.
from impeccable_engine import register_impeccable_tools
register_impeccable_tools(mcp)

# Taste-inspired art direction and Animate-inspired motion planning.
from taste_animate_engine import register_taste_tools, register_animate_tools
register_taste_tools(mcp)
register_animate_tools(mcp)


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
