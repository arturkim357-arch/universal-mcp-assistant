"""Multi-source research tools for the Universal MCP Assistant.

The module gathers general-web and scholarly metadata. The connected language
model is responsible for planning follow-up queries, reading sources, comparing
evidence, and writing the final synthesis; tool results never constitute a
verified conclusion by themselves.
"""
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import socket
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS

UA = "UniversalMCPAssistant-DeepResearch/1.0"
TIMEOUT = 18
_SEARCH_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="research")
MAX_BYTES = 1_000_000


def _safe_public_url(url):
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Нужен полный публичный URL с http:// или https://.")
    if parsed.username or parsed.password:
        raise ValueError("URL с логином или паролем запрещён.")
    try:
        addresses = socket.getaddrinfo(
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise ValueError("Не удалось определить адрес сайта.") from exc
    for item in addresses:
        if not ipaddress.ip_address(item[4][0]).is_global:
            raise ValueError("Обращение к локальным и непубличным адресам запрещено.")
    return url.strip()


def _abstract_from_openalex(inverted):
    if not isinstance(inverted, dict):
        return ""
    words = []
    for word, positions in inverted.items():
        for position in positions:
            words.append((position, word))
    words.sort(key=lambda item: item[0])
    return " ".join(word for _, word in words)


def _get_json(url, params):
    response = requests.get(
        url, params=params, headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def register_research_tools(mcp):
    @mcp.tool()
    def deep_research_search(topic: str, max_results_per_source: int = 5) -> str:
        """Многоисточниковый поиск для глубокого исследования.

        Ищет отдельно в общем интернете, OpenAlex, Crossref и Europe PMC.
        Используй для каждого самостоятельного подвопроса исследования, а не
        только один раз на исходную тему. Для серьёзного вывода сформируй
        несколько независимых поисковых формулировок, включая запрос на
        опровержение первоначальной гипотезы. Результаты — кандидаты на
        проверку, а не автоматически подтверждённые факты. После поиска
        открывай первоисточники через deep_research_read. Возвращает URL,
        даты, авторов и доступные аннотации. Бесплатные публичные API;
        доступность и полнота зависят от источника.
        """
        topic = (topic or "").strip()
        if not topic:
            return "Укажите тему или конкретный поисковый вопрос."
        if len(topic) > 500:
            return "Сократите поисковый запрос до 500 символов."
        limit = max(1, min(int(max_results_per_source), 8))
        result = {"query": topic, "sources": {}, "warnings": []}

        def web():
            rows = DDGS(timeout=TIMEOUT).text(topic, max_results=limit)
            return [
                {
                    "title": item.get("title", ""),
                    "url": item.get("href", ""),
                    "snippet": item.get("body", ""),
                    "provider": "DuckDuckGo search",
                }
                for item in rows
            ]

        def openalex():
            data = _get_json(
                "https://api.openalex.org/works",
                {"search": topic, "per-page": limit,
                 "select": "id,doi,title,publication_year,authorships,primary_location,open_access,abstract_inverted_index"},
            )
            works = []
            for item in data.get("results", []):
                authors = [
                    a.get("author", {}).get("display_name", "")
                    for a in item.get("authorships", [])[:8]
                ]
                location = item.get("primary_location") or {}
                source = location.get("source") or {}
                works.append({
                    "title": item.get("title", ""),
                    "year": item.get("publication_year"),
                    "authors": authors,
                    "journal_or_source": source.get("display_name", ""),
                    "doi": item.get("doi"),
                    "url": item.get("doi") or item.get("id", ""),
                    "open_access": (item.get("open_access") or {}).get("is_oa"),
                    "abstract": _abstract_from_openalex(item.get("abstract_inverted_index"))[:5000],
                    "provider": "OpenAlex",
                })
            return works

        def crossref():
            data = _get_json(
                "https://api.crossref.org/works",
                {"query": topic, "rows": limit,
                 "select": "DOI,title,author,published,created,container-title,URL,type"},
            )
            works = []
            for item in data.get("message", {}).get("items", []):
                date_parts = (item.get("published") or item.get("created") or {}).get("date-parts") or []
                date_value = "-".join(str(v) for v in date_parts[0]) if date_parts else ""
                authors = [
                    " ".join(v for v in (a.get("given"), a.get("family")) if v)
                    for a in item.get("author", [])[:8]
                ]
                works.append({
                    "title": (item.get("title") or [""])[0],
                    "year_or_date": date_value,
                    "authors": authors,
                    "journal_or_source": (item.get("container-title") or [""])[0],
                    "doi": item.get("DOI"),
                    "url": item.get("URL", ""),
                    "type": item.get("type", ""),
                    "provider": "Crossref",
                })
            return works

        def europe_pmc():
            data = _get_json(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                {"query": topic, "format": "json", "pageSize": limit,
                 "resultType": "core", "sort": "RELEVANCE"},
            )
            works = []
            for item in data.get("resultList", {}).get("result", []):
                authors = [
                    a.get("fullName", "")
                    for a in (item.get("authorList") or {}).get("author", [])[:8]
                ]
                pmid = item.get("pmid", "")
                pmcid = item.get("pmcid", "")
                doi = item.get("doi", "")
                if pmcid:
                    url = "https://europepmc.org/articles/" + pmcid
                elif pmid:
                    url = "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/"
                elif doi:
                    url = "https://doi.org/" + doi
                else:
                    url = item.get("url", "")
                works.append({
                    "title": item.get("title", ""),
                    "year": item.get("firstPublicationDate", item.get("pubYear", "")),
                    "authors": authors,
                    "journal_or_source": item.get("journalTitle", ""),
                    "pmid": pmid,
                    "pmcid": pmcid,
                    "doi": doi,
                    "url": url,
                    "abstract": item.get("abstractText", "")[:5000],
                    "provider": "Europe PMC",
                })
            return works

        sources = (
            ("web", "Общий веб-поиск", web),
            ("openalex", "OpenAlex", openalex),
            ("crossref", "Crossref", crossref),
            ("europe_pmc", "Europe PMC", europe_pmc),
        )
        pending = [(name, label, _SEARCH_POOL.submit(fetch)) for name, label, fetch in sources]
        for name, label, future in pending:
            try:
                result["sources"][name] = future.result()
            except Exception as exc:
                result["sources"][name] = []
                result["warnings"].append(f"{label}: {type(exc).__name__}")

        counts = {name: len(items) for name, items in result["sources"].items()}
        result["result_counts"] = counts
        result["research_note"] = (
            "Провайдеры индексируют пересекающиеся коллекции: одинаковая публикация "
            "может встретиться несколько раз. Сверяйте DOI/PMID, дату, тип публикации "
            "и первоисточник. Отсутствие результата не доказывает отсутствие данных."
        )
        return json.dumps(result, ensure_ascii=False, indent=2)

    @mcp.tool()
    def deep_research_read(url: str, max_characters: int = 16000) -> str:
        """Читает публичную HTML-страницу как следующий шаг исследования.

        Передавай URL конкретного первоисточника из поисковой выдачи. Не считай
        сниппет достаточным доказательством. Читай методологию, результаты,
        ограничения и дату публикации. PDF, paywall, авторизация и сайты,
        блокирующие автоматическое чтение, могут быть недоступны; в таком случае
        сообщи об ограничении и не додумывай содержание.
        """
        try:
            safe_url = _safe_public_url(url)
            response = requests.get(
                safe_url,
                headers={"User-Agent": UA},
                timeout=TIMEOUT,
                allow_redirects=False,
                stream=True,
            )
            if 300 <= response.status_code < 400:
                return "Источник перенаправляет запрос. Откройте конечную ссылку вручную и передайте её повторно."
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" not in content_type and "text/plain" not in content_type:
                return "Неподдерживаемый тип содержимого: " + (content_type or "не указан") + ". PDF и другие файлы этим инструментом не извлекаются."
            chunks = []
            total = 0
            for chunk in response.iter_content(16384):
                total += len(chunk)
                if total > MAX_BYTES:
                    break
                chunks.append(chunk)
            raw = b"".join(chunks)
            html = raw.decode(response.encoding or "utf-8", errors="replace")
            if "text/html" in content_type:
                soup = BeautifulSoup(html, "html.parser")
                for node in soup(["script", "style", "nav", "footer", "header", "noscript", "svg"]):
                    node.decompose()
                title = soup.title.get_text(" ", strip=True) if soup.title else "Без заголовка"
                for node in soup(["meta", "link"]):
                    node.decompose()
                text = soup.get_text(" ", strip=True)
                output = title + "\n\n" + text
            else:
                output = html
            limit = max(1000, min(int(max_characters), 24000))
            truncated = len(output) > limit
            return output[:limit] + ("\n\n[Текст обрезан; доступен не весь материал.]" if truncated else "")
        except Exception as exc:
            return "Не удалось прочитать источник: " + type(exc).__name__ + ": " + str(exc)[:300]
