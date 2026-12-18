"""Independent public-web OSINT search tools.

This module does not use or redistribute Blackbird source code or datasets.
It searches public, search-engine-indexed pages and reports links/snippets only.
"""
import re
from urllib.parse import urlparse


USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{2,64}$")
EMAIL_RE = re.compile(r"^[^\s@<>]{1,128}@[^\s@<>.]+(?:\.[^\s@<>.]+)+$")

PLATFORM_QUERIES = (
    "site:github.com",
    "site:gitlab.com",
    "site:reddit.com",
    "site:instagram.com",
    "site:x.com OR site:twitter.com",
    "site:tiktok.com",
    "site:pinterest.com",
    "site:medium.com",
    "site:twitch.tv",
    "site:steamcommunity.com",
    "site:youtube.com",
    "site:about.me",
    "site:behance.net",
    "site:deviantart.com",
    "site:stackoverflow.com",
)


def _search(queries, max_results):
    try:
        from ddgs import DDGS
        ddgs = DDGS()
        results = []
        seen = set()
        per_query = max(2, min(int(max_results), 8))
        for query in queries:
            try:
                batch = ddgs.text(query, max_results=per_query)
                for item in batch or []:
                    url = str(item.get("href") or "").strip()
                    parsed = urlparse(url)
                    if parsed.scheme not in ("http", "https") or not parsed.hostname:
                        continue
                    key = url.split("#", 1)[0].rstrip("/")
                    if key in seen:
                        continue
                    seen.add(key)
                    results.append({
                        "title": str(item.get("title") or "Без заголовка")[:300],
                        "url": url[:1500],
                        "snippet": str(item.get("body") or "")[:900],
                        "domain": parsed.hostname.lower(),
                    })
                    if len(results) >= max_results:
                        return results
            except Exception:
                continue
        return results
    except Exception as exc:
        raise RuntimeError(f"Публичный поисковый провайдер недоступен: {type(exc).__name__}: {exc}") from exc


def register_public_osint_tools(mcp):
    @mcp.tool()
    def osint_public_username_search(username: str, max_results: int = 20) -> str:
        """Ищет публично индексируемые страницы с заданным никнеймом на разных платформах."""
        username = (username or "").strip()
        if not USERNAME_RE.fullmatch(username):
            return "Некорректный никнейм. Допустимы 2–64 символа: латинские буквы, цифры, точка, дефис и подчёркивание."
        limit = max(1, min(int(max_results), 30))
        queries = [f'"{username}"']
        queries.extend(f'{site} "{username}"' for site in PLATFORM_QUERIES)
        try:
            items = _search(queries, limit)
        except Exception as exc:
            return str(exc)
        if not items:
            return f"Публичных индексируемых совпадений по нику «{username}» не найдено. Это не доказывает отсутствие аккаунтов."
        blocks = [
            f"Публичный поиск по никнейму: {username}",
            "Результаты поисковой выдачи; совпадение ника не подтверждает, что профили принадлежат одному человеку.",
        ]
        for i, item in enumerate(items, 1):
            blocks.append(
                f"{i}. {item['title']}\n"
                f"Домен: {item['domain']}\n"
                f"URL: {item['url']}\n"
                f"Фрагмент: {item['snippet'] or 'Нет фрагмента'}"
            )
        blocks.append("Проверяйте каждый профиль отдельно. Поисковая выдача может быть неполной, устаревшей или содержать ложные совпадения.")
        return "\n\n".join(blocks)

    @mcp.tool()
    def osint_public_email_search(email: str, max_results: int = 15) -> str:
        """Ищет точные публично индексируемые упоминания email; не проверяет доступ к почтовому ящику."""
        email = (email or "").strip()
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            return "Укажите корректный email-адрес."
        limit = max(1, min(int(max_results), 20))
        queries = [f'"{email}"', f'"{email}" profile OR contact OR author']
        try:
            items = _search(queries, limit)
        except Exception as exc:
            return str(exc)
        if not items:
            return "Точных публично индексируемых упоминаний email не найдено. Это не доказывает, что адрес нигде не опубликован."
        blocks = [
            f"Публичные индексируемые упоминания email: {email}",
            "Показаны только ссылки и фрагменты поисковой выдачи. Это не проверка владения адресом, утечек паролей или доступа к аккаунтам.",
        ]
        for i, item in enumerate(items, 1):
            blocks.append(
                f"{i}. {item['title']}\nДомен: {item['domain']}\n"
                f"URL: {item['url']}\nФрагмент: {item['snippet'] or 'Нет фрагмента'}"
            )
        blocks.append("Не используйте результаты для фишинга, преследования или попыток доступа к чужим аккаунтам.")
        return "\n\n".join(blocks)

    @mcp.tool()
    def public_osint_guide() -> str:
        """Описывает возможности и ограничения независимого публичного OSINT-поиска."""
        return (
            "Независимый Public OSINT — поиск по публично индексируемым веб-страницам через DuckDuckGo Search.\n"
            "Инструменты: osint_public_username_search, osint_public_email_search.\n"
            "По никнейму выполняется общий поиск и поиск по нескольким популярным платформам; "
            "по email — поиск точного публичного упоминания.\n"
            "Это не эквивалент Blackbird: модуль не проверяет напрямую сотни сайтов и не гарантирует полноту. "
            "Отсутствие результата не означает отсутствие аккаунта. Совпадение имени/ника не подтверждает личность.\n"
            "Не выполняются вход в аккаунты, обход авторизации, поиск паролей, сбор закрытых данных или "
            "автоматическое профилирование личности. Проверяйте источники вручную."
        )
