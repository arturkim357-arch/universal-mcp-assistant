import ipaddress
import os
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

# Alice's direct custom MCP plugin currently expects legacy SSE at /sse.
mcp = FastMCP(
    "Universal MCP Assistant",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            "universal-mcp-assistant.onrender.com",
            "universal-mcp-assistant.onrender.com:*",
        ],
        allowed_origins=["https://universal-mcp-assistant.onrender.com"],
    ),
)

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


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request):
    from starlette.responses import JSONResponse
    return JSONResponse({"status": "ok"})


# Alice sends MCP requests with POST, so expose Streamable HTTP at /sse.
app = mcp.streamable_http_app(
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

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
