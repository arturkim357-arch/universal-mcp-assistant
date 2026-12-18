"""Independent public-web OSINT utilities; no Blackbird source is bundled."""
import ipaddress
import re
import socket
from urllib.parse import quote, urlparse


USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{2,64}$")
EMAIL_RE = re.compile(r"^[^\s@<>]{1,128}@[^\s@<>.]+(?:\.[^\s@<>.]+)+$")
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$")
PLATFORM_QUERIES = (
    "site:github.com", "site:gitlab.com", "site:reddit.com",
    "site:instagram.com", "site:x.com OR site:twitter.com",
    "site:tiktok.com", "site:pinterest.com", "site:medium.com",
    "site:twitch.tv", "site:steamcommunity.com", "site:youtube.com",
    "site:about.me", "site:behance.net", "site:deviantart.com",
    "site:stackoverflow.com",
)
USER_AGENT = "UniversalMCPAssistant-PublicOSINT/1.0"


def _requests():
    import requests
    return requests


def _search(queries, max_results):
    try:
        from ddgs import DDGS
        ddgs = DDGS()
        results, seen = [], set()
        per_query = max(2, min(int(max_results), 8))
        for query in queries:
            try:
                for item in ddgs.text(query, max_results=per_query) or []:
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


def _public_domain(domain):
    domain = (domain or "").strip().lower().rstrip(".")
    if not DOMAIN_RE.fullmatch(domain):
        raise ValueError("Укажите корректное доменное имя без схемы и пути.")
    try:
        records = socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Домен не разрешается в DNS или временно недоступен.") from exc
    ips = {ipaddress.ip_address(record[4][0]) for record in records}
    if not ips or any(not ip.is_global for ip in ips):
        raise ValueError("Локальные, служебные и непубличные адреса не поддерживаются.")
    return domain


def _http_get(url, timeout=12, max_bytes=250000):
    requests = _requests()
    response = requests.get(
        url, headers={"User-Agent": USER_AGENT}, timeout=timeout,
        allow_redirects=False, stream=True,
    )
    if 300 <= response.status_code < 400:
        return response, b""
    response.raise_for_status()
    chunks, total = [], 0
    for chunk in response.iter_content(16384):
        total += len(chunk)
        if total > max_bytes:
            break
        chunks.append(chunk)
    return response, b"".join(chunks)


def register_public_osint_tools(mcp):
    @mcp.tool()
    def osint_public_username_search(username: str, max_results: int = 20) -> str:
        """Ищет публично индексируемые страницы с никнеймом на разных платформах."""
        username = (username or "").strip()
        if not USERNAME_RE.fullmatch(username):
            return "Некорректный никнейм. Допустимы 2–64 символа: латиница, цифры, точка, дефис и подчёркивание."
        limit = max(1, min(int(max_results), 30))
        items = _search([f'"{username}"'] + [f'{site} "{username}"' for site in PLATFORM_QUERIES], limit)
        if not items:
            return f"Публичных индексируемых совпадений по нику «{username}» не найдено; это не доказывает отсутствие аккаунтов."
        blocks = [f"Публичный поиск по никнейму: {username}", "Совпадение ника не подтверждает принадлежность профилей одному человеку."]
        for i, item in enumerate(items, 1):
            blocks.append(f"{i}. {item['title']}\nДомен: {item['domain']}\nURL: {item['url']}\nФрагмент: {item['snippet'] or 'Нет фрагмента'}")
        return "\n\n".join(blocks) + "\n\nВыдача может быть неполной, устаревшей или содержать ложные совпадения."

    @mcp.tool()
    def osint_public_email_search(email: str, max_results: int = 15) -> str:
        """Ищет точные публично индексируемые упоминания email; не проверяет ящик или пароли."""
        email = (email or "").strip()
        if len(email) > 254 or not EMAIL_RE.fullmatch(email):
            return "Укажите корректный email-адрес."
        items = _search([f'"{email}"', f'"{email}" profile OR contact OR author'], max(1, min(int(max_results), 20)))
        if not items:
            return "Точных публично индексируемых упоминаний email не найдено. Это не доказывает, что адрес нигде не опубликован."
        blocks = [f"Публичные упоминания email: {email}", "Только открытые поисковые результаты; не проверяются владение адресом, пароли или доступ к аккаунтам."]
        for i, item in enumerate(items, 1):
            blocks.append(f"{i}. {item['title']}\nДомен: {item['domain']}\nURL: {item['url']}\nФрагмент: {item['snippet'] or 'Нет фрагмента'}")
        return "\n\n".join(blocks)

    @mcp.tool()
    def osint_public_phone_search(phone: str, max_results: int = 12) -> str:
        """Ищет публичные веб-упоминания номера телефона; не устанавливает владельца номера."""
        phone = (phone or "").strip()
        if not PHONE_RE.fullmatch(phone):
            return "Некорректный формат телефона. Укажите номер с кодом страны или в международном формате."
        digits = re.sub(r"\D", "", phone)
        if not 7 <= len(digits) <= 15:
            return "Длина номера должна составлять 7–15 цифр."
        variants = list(dict.fromkeys([phone, digits, "+" + digits]))
        items = _search([f'"{value}"' for value in variants], max(1, min(int(max_results), 15)))
        if not items:
            return "Публичных индексируемых упоминаний номера не найдено. Это не подтверждает отсутствие публикаций."
        blocks = ["Публичные упоминания номера телефона:", "Результаты могут содержать устаревшие данные или совпадения с другим абонентом."]
        for i, item in enumerate(items, 1):
            blocks.append(f"{i}. {item['title']}\nДомен: {item['domain']}\nURL: {item['url']}\nФрагмент: {item['snippet'] or 'Нет фрагмента'}")
        return "\n\n".join(blocks)

    @mcp.tool()
    def osint_domain_recon(domain: str) -> str:
        """Собирает пассивные публичные сведения о домене: DNS, RDAP, сертификаты и HTTP-заголовки."""
        try:
            domain = _public_domain(domain)
            out = [f"Пассивная разведка публичного домена: {domain}"]
            try:
                ips = sorted({item[4][0] for item in socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)})
                out.append("DNS A/AAAA (системный resolver): " + ", ".join(ips[:20]))
            except OSError as exc:
                out.append(f"DNS: ошибка разрешения ({type(exc).__name__})")
            try:
                response = _requests().get(f"https://rdap.org/domain/{quote(domain)}", headers={"User-Agent": USER_AGENT}, timeout=12)
                if response.ok:
                    data = response.json()
                    registrar = next((e.get("vcardArray", [None, []])[1] for e in data.get("entities", []) if "registrar" in e.get("roles", [])), [])
                    registrar_name = next((v[3] for v in registrar if len(v) > 3 and v[0] == "fn"), "не указан")
                    out.append(f"RDAP: статус {', '.join(data.get('status', [])) or 'не указан'}; registrar: {registrar_name}")
                    events = [f"{e.get('eventAction')}: {e.get('eventDate')}" for e in data.get("events", []) if e.get("eventAction") in ("registration", "expiration", "last changed")]
                    if events:
                        out.append("RDAP events: " + "; ".join(events[:6]))
                else:
                    out.append(f"RDAP: HTTP {response.status_code}")
            except Exception as exc:
                out.append(f"RDAP недоступен: {type(exc).__name__}")
            try:
                response = _requests().get(f"https://crt.sh/?q=%25.{quote(domain)}&output=json", headers={"User-Agent": USER_AGENT}, timeout=15)
                if response.ok:
                    rows = response.json()
                    names = sorted({name.strip().lower().lstrip("*.") for row in rows for name in row.get("name_value", "").splitlines() if name.strip().lower().endswith("." + domain) or name.strip().lower() == domain})
                    out.append(f"Certificate Transparency: найдено уникальных имён {len(names)}")
                    if names:
                        out.append("Имена из сертификатов (не означают, что хосты активны): " + ", ".join(names[:60]))
                else:
                    out.append(f"Certificate Transparency: HTTP {response.status_code}")
            except Exception as exc:
                out.append(f"Certificate Transparency недоступен: {type(exc).__name__}")
            try:
                response = _requests().get(f"https://{domain}/", headers={"User-Agent": USER_AGENT}, timeout=12, allow_redirects=False)
                out.append(f"HTTPS: HTTP {response.status_code}; server={response.headers.get('server', 'не указан')}; content-type={response.headers.get('content-type', 'не указан')}")
                for header in ("strict-transport-security", "content-security-policy", "x-content-type-options", "x-frame-options", "referrer-policy", "permissions-policy"):
                    out.append(f"{header}: {response.headers.get(header, 'не обнаружен')}")
            except Exception as exc:
                out.append(f"HTTPS-запрос не выполнен: {type(exc).__name__}")
            return "\n".join(out) + "\n\nЭто пассивная проверка публичных источников; она не сканирует порты и не эксплуатирует уязвимости."
        except Exception as exc:
            return f"Не удалось выполнить проверку домена: {exc}"

    @mcp.tool()
    def osint_domain_public_artifacts(domain: str) -> str:
        """Ищет публичные поддомены и исторические URL через Certificate Transparency и Wayback CDX."""
        try:
            domain = _public_domain(domain)
            out = [f"Публичные артефакты домена: {domain}"]
            try:
                response = _requests().get(f"https://crt.sh/?q=%25.{quote(domain)}&output=json", headers={"User-Agent": USER_AGENT}, timeout=15)
                response.raise_for_status()
                rows = response.json()
                names = sorted({name.strip().lower().lstrip("*.") for row in rows for name in row.get("name_value", "").splitlines() if name.strip().lower().endswith("." + domain)})
                out.append(f"Поддомены по сертификатам: {len(names)}")
                out.extend(names[:100])
                if not names:
                    out.append("Поддомены в доступной выдаче не найдены.")
            except Exception as exc:
                out.append(f"Certificate Transparency недоступен: {type(exc).__name__}")
            try:
                response = _requests().get("https://web.archive.org/cdx/search/cdx", params={"url": f"*.{domain}/*", "output": "json", "filter": "statuscode:200", "collapse": "urlkey", "fl": "timestamp,original,statuscode", "limit": "40"}, headers={"User-Agent": USER_AGENT}, timeout=20)
                response.raise_for_status()
                rows = response.json()
                if len(rows) > 1:
                    out.append("Исторические публичные URL (Wayback Machine):")
                    out.extend(" | ".join(row) for row in rows[1:41])
                else:
                    out.append("Исторические URL в выбранной выдаче не найдены.")
            except Exception as exc:
                out.append(f"Wayback CDX недоступен: {type(exc).__name__}")
            return "\n".join(out) + "\n\nРезультаты не подтверждают текущую доступность поддоменов или страниц."
        except Exception as exc:
            return f"Не удалось выполнить запрос: {exc}"

    @mcp.tool()
    def osint_domain_security_files(domain: str) -> str:
        """Читает публичные security.txt и robots.txt домена без обхода ограничений."""
        try:
            domain = _public_domain(domain)
            out = [f"Публичные служебные файлы: {domain}"]
            for path in ("/.well-known/security.txt", "/security.txt", "/robots.txt"):
                try:
                    response, body = _http_get(f"https://{domain}{path}", max_bytes=50000)
                    if response.status_code == 404:
                        out.append(f"{path}: не найден")
                    elif response.status_code >= 400:
                        out.append(f"{path}: HTTP {response.status_code}")
                    else:
                        text = body.decode(response.encoding or "utf-8", errors="replace")
                        out.append(f"{path} (HTTP {response.status_code}):\n{text[:4000]}")
                except Exception as exc:
                    out.append(f"{path}: недоступен ({type(exc).__name__})")
            return "\n\n".join(out)
        except Exception as exc:
            return f"Не удалось проверить домен: {exc}"

    @mcp.tool()
    def public_osint_guide() -> str:
        """Описывает инструменты, источники и ограничения публичного OSINT."""
        return (
            "Независимый Public OSINT — поиск по публично индексируемым страницам и пассивным публичным источникам.\n"
            "Инструменты: osint_public_username_search, osint_public_email_search, osint_public_phone_search, "
            "osint_domain_recon, osint_domain_public_artifacts, osint_domain_security_files.\n"
            "Источники: DuckDuckGo Search, DNS resolver, RDAP, crt.sh Certificate Transparency, Wayback Machine CDX, "
            "публичные HTTP-заголовки, security.txt и robots.txt.\n"
            "Модуль не эквивалентен Blackbird и не гарантирует полноту. Совпадения не доказывают личность или владение "
            "аккаунтом/номером. Не выполняются вход в аккаунты, обход авторизации, подбор/извлечение паролей, "
            "эксплуатация уязвимостей, сканирование портов или сбор закрытых данных.\n"
            "Проверка утечек паролей не реализована: для неё допустима только интеграция с законным сервисом, "
            "не раскрывающим пароли и соблюдающим проверку прав на запрос. Для тестирования безопасности собственных "
            "систем предусмотрен отдельный авторизованный сценарий, не включённый в этот пассивный OSINT-модуль."
        )
