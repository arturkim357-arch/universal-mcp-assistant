"""MCP adapter for an independently installed Blackbird OSINT CLI.

The upstream Blackbird repository currently has no declared license. This project
therefore does not vendor, copy, or redistribute its source. Configure
BLACKBIRD_COMMAND to point at a separately installed, authorized CLI command.
"""
import json
import os
import shlex
import subprocess
from typing import Optional


def _command():
    raw = os.environ.get("BLACKBIRD_COMMAND", "").strip()
    if not raw:
        return None
    parts = shlex.split(raw)
    if not parts:
        return None
    return parts


def _run(flag: str, value: str, timeout: int = 180) -> str:
    value = (value or "").strip()
    if not value:
        return "Укажите значение для поиска."
    if len(value) > 320:
        return "Слишком длинный запрос: максимум 320 символов."
    if "\x00" in value or "\n" in value or "\r" in value:
        return "Запрос содержит недопустимые управляющие символы."
    command = _command()
    if not command:
        return (
            "Blackbird MCP-адаптер подключён, но CLI ещё не установлен/не настроен. "
            "Укажите BLACKBIRD_COMMAND в Render Environment, например: "
            "/opt/blackbird/.venv/bin/python /opt/blackbird/blackbird.py"
        )
    args = command + [flag, value]
    try:
        completed = subprocess.run(
            args, capture_output=True, text=True, timeout=max(10, min(int(timeout), 240)),
            check=False, shell=False,
        )
    except subprocess.TimeoutExpired:
        return "Blackbird превысил лимит времени выполнения. Попробуйте позже или сузьте запрос."
    except FileNotFoundError:
        return "Команда Blackbird не найдена. Проверьте BLACKBIRD_COMMAND и установку CLI."
    except Exception as exc:
        return f"Не удалось запустить Blackbird: {type(exc).__name__}: {str(exc)[:300]}"
    output = (completed.stdout or "").strip()
    errors = (completed.stderr or "").strip()
    if completed.returncode != 0:
        detail = errors or output or "CLI завершился с ненулевым кодом."
        return f"Blackbird завершился с кодом {completed.returncode}:\n{detail[:12000]}"
    if not output:
        return "Blackbird завершил поиск, но не вернул текстовый результат. " + errors[:1000]
    return output[:24000] + ("\n[Вывод обрезан до 24 000 символов.]" if len(output) > 24000 else "")


def register_blackbird_tools(mcp):
    @mcp.tool()
    def blackbird_search_username(username: str, timeout_seconds: int = 180) -> str:
        """Ищет публичные профили по никнейму на поддерживаемых Blackbird платформах."""
        return _run("--username", username, timeout_seconds)

    @mcp.tool()
    def blackbird_search_email(email: str, timeout_seconds: int = 180) -> str:
        """Ищет публичные совпадения по email через установленный Blackbird CLI."""
        return _run("--email", email, timeout_seconds)

    @mcp.tool()
    def blackbird_status() -> str:
        """Проверяет, настроен ли внешний Blackbird CLI для MCP-адаптера."""
        command = _command()
        if not command:
            return json.dumps({
                "adapter": "ready",
                "cli_configured": False,
                "environment_variable": "BLACKBIRD_COMMAND",
                "upstream": "https://github.com/p1ngul1n0/blackbird",
                "note": "Upstream source is not bundled; install it separately and configure the command.",
            }, ensure_ascii=False, indent=2)
        return json.dumps({
            "adapter": "ready",
            "cli_configured": True,
            "command": command[0],
            "upstream": "https://github.com/p1ngul1n0/blackbird",
        }, ensure_ascii=False, indent=2)

    @mcp.tool()
    def blackbird_guide() -> str:
        """Показывает возможности и настройку Blackbird в Алисе."""
        return (
            "BLACKBIRD — OSINT-поиск публичных аккаунтов.\n"
            "Инструменты: blackbird_search_username, blackbird_search_email, blackbird_status.\n"
            "Поиск выполняется установленным upstream CLI по его поддерживаемым платформам.\n"
            "Настройка: установить Blackbird отдельно в окружение сервера и задать "
            "BLACKBIRD_COMMAND в Render Environment (полный путь к Python и blackbird.py).\n"
            "Пример: /opt/blackbird/.venv/bin/python /opt/blackbird/blackbird.py\n"
            "MCP-адаптер передаёт запрос как отдельный аргумент процесса; shell не используется. "
            "Он не сохраняет запросы и не отправляет их в стороннюю LLM.\n"
            "Результаты могут содержать ложные совпадения, блокировки платформ и устаревшие ссылки. "
            "Публичная доступность сведений не подтверждает их достоверность и не означает разрешение "
            "на любое дальнейшее использование. Проверяйте каждый профиль вручную.\n"
            "Исходный код Blackbird не включён в этот проект: в upstream-репозитории не обнаружена "
            "явно указанная лицензия. Установка и использование upstream выполняются отдельно."
        )
