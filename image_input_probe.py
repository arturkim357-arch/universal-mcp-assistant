"""Temporary diagnostics for determining whether Alice passes image attachments to MCP tools.

Only metadata is recorded; image bytes, text values, and complete URLs are never stored.
The in-memory log is process-local and is cleared on restart.
"""
import base64
import re
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

_LOG: deque = deque(maxlen=20)
_DATA_URI = re.compile(r"^data:([\\w/+.-]+);base64,", re.I)
_B64 = re.compile(r"^[A-Za-z0-9+/=\\s]{200,}$")
_MAGIC = {
    b"\\xff\\xd8\\xff": "jpeg",
    b"\\x89PNG": "png",
    b"RIFF": "riff/webp-or-other",
    b"GIF8": "gif",
}


def _format_from_bytes(raw: bytes) -> str:
    return next((name for signature, name in _MAGIC.items() if raw.startswith(signature)), "unknown")


def _describe(value: Any, depth: int = 0) -> dict:
    if value is None:
        return {"type": "none"}

    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        return {
            "type": "bytes",
            "length": len(raw),
            "image_format": _format_from_bytes(raw[:16]),
        }

    if isinstance(value, str):
        v = value.strip()
        info = {"type": "str", "length": len(v)}
        data_uri = _DATA_URI.match(v)
        if data_uri:
            info["kind"] = "data-uri"
            info["media_type"] = data_uri.group(1)
            return info

        if v.startswith(("http://", "https://")):
            parsed = urlparse(v)
            info["kind"] = "url"
            info["scheme"] = parsed.scheme
            suffix = parsed.path.rsplit(".", 1)[-1].lower() if "." in parsed.path else ""
            info["path_ext"] = suffix[:8]
            return info

        if _B64.fullmatch(v):
            try:
                sample = base64.b64decode(v[:64] + "=" * (-len(v[:64]) % 4))
                info["kind"] = "base64-like"
                info["image_format"] = _format_from_bytes(sample)
            except Exception:
                info["kind"] = "text"
            return info

        info["kind"] = "text"
        return info

    if isinstance(value, (list, tuple)) and depth < 3:
        return {
            "type": "list",
            "count": len(value),
            "items": [_describe(item, depth + 1) for item in value[:5]],
        }

    if isinstance(value, dict) and depth < 3:
        keys = list(value.keys())
        return {
            "type": "dict",
            "keys": [str(key)[:80] for key in keys[:15]],
            "values": {
                str(key)[:80]: _describe(item, depth + 1)
                for key, item in list(value.items())[:10]
            },
        }

    return {"type": type(value).__name__}


def register_image_probe(mcp):
    @mcp.tool()
    def probe_image_input(
        image: Optional[Any] = None,
        image_url: Optional[Any] = None,
        file: Optional[Any] = None,
        file_url: Optional[Any] = None,
        attachments: Optional[Any] = None,
        note: str = "",
    ) -> str:
        """Диагностирует передачу вложенного изображения; сохраняет только технические метаданные."""
        received = {
            "image": image,
            "image_url": image_url,
            "file": file,
            "file_url": file_url,
            "attachments": attachments,
        }
        report = {key: _describe(value) for key, value in received.items() if value is not None}
        record = {
            "time": datetime.now(timezone.utc).isoformat(),
            "note_length": len(note[:200]),
            "received": report,
        }
        _LOG.append(record)

        if not report:
            return (
                "Инструмент вызван, но аргументы изображения или файла не получены. "
                "Возможно, чат Алисы не передаёт вложения в MCP."
            )
        return "Получены только метаданные аргументов (содержимое изображения не сохраняется): " + str(report)

    @mcp.tool()
    def get_image_probe_log() -> str:
        """Показывает последние диагностические записи без исходных изображений и текста."""
        if not _LOG:
            return "Журнал пуст: probe_image_input ещё не вызывался."
        return "\\n".join(str(record) for record in list(_LOG))
