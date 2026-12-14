"""Research workspace tools: PDF extraction, DOI metadata checks, and protocol planning.

These tools support reproducible research workflows. They do not replace expert
appraisal, source verification, or the reasoning of the connected language model.
"""
import ipaddress
import json
import re
import socket
from io import BytesIO
from urllib.parse import urlparse

import requests
from pypdf import PdfReader

UA = "UniversalMCPAssistant/0.2 (research workspace)"
MAX_PDF_BYTES = 15 * 1024 * 1024
TIMEOUT = 25


def _validate_public_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Укажите полный публичный URL PDF, начинающийся с http:// или https://.")
    if parsed.username or parsed.password:
        raise ValueError("URL с логином или паролем не поддерживается.")
    try:
        addresses = socket.getaddrinfo(
            parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
        )
    except socket.gaierror as exc:
        raise ValueError("Не удалось определить адрес сайта.") from exc
    for item in addresses:
        if not ipaddress.ip_address(item[4][0]).is_global:
            raise ValueError("Доступ к локальным и непубличным адресам запрещён.")
    return url.strip()


def register_research_workspace_tools(mcp):
    @mcp.tool()
    def research_read_pdf(url: str, start_page: int = 1, end_page: int = 10,
                          max_characters: int = 24000) -> str:
        """Скачивает и извлекает текст из открытого PDF по URL.

        Страницы нумеруются с 1. Читай документ последовательными диапазонами,
        пока не будут охвачены все страницы, необходимые для ответа. Сверяй
        номера страниц с таблицами/рисунками. Если PDF сканированный, защищён,
        повреждён или превышает лимит, сообщи об этом; не утверждай, что прочитал
        документ целиком. Максимум 15 МБ за загрузку и 25 страниц за вызов.
        """
        try:
            safe_url = _validate_public_url(url)
            first = max(1, int(start_page))
            last = max(first, int(end_page))
            if last - first + 1 > 25:
                return json.dumps({"error": "За один вызов можно прочитать не более 25 страниц."}, ensure_ascii=False)
            response = requests.get(
                safe_url, headers={"User-Agent": UA}, timeout=TIMEOUT,
                allow_redirects=False, stream=True
            )
            if 300 <= response.status_code < 400:
                return json.dumps({
                    "error": "Сервер перенаправляет запрос. Передайте конечный URL PDF.",
                    "status_code": response.status_code
                }, ensure_ascii=False)
            response.raise_for_status()
            chunks, total = [], 0
            for chunk in response.iter_content(65536):
                total += len(chunk)
                if total > MAX_PDF_BYTES:
                    return json.dumps({"error": "PDF превышает лимит 15 МБ; используйте меньший/официальный файл."}, ensure_ascii=False)
                chunks.append(chunk)
            data = b"".join(chunks)
            if not data.startswith(b"%PDF"):
                return json.dumps({
                    "error": "По URL получен не PDF-файл.",
                    "content_type": response.headers.get("content-type", "")
                }, ensure_ascii=False)
            reader = PdfReader(BytesIO(data), strict=False)
            if reader.is_encrypted:
                return json.dumps({"error": "PDF защищён паролем; извлечение текста невозможно."}, ensure_ascii=False)
            total_pages = len(reader.pages)
            if first > total_pages:
                return json.dumps({"error": "Начальная страница за пределами документа.", "total_pages": total_pages}, ensure_ascii=False)
            last = min(last, total_pages)
            page_items = []
            remaining = max(1000, min(int(max_characters), 26000))
            for page_no in range(first - 1, last):
                page_text = (reader.pages[page_no].extract_text() or "").strip()
                if not page_text:
                    page_items.append({"page": page_no + 1, "text": "", "warning": "Текстовый слой не найден; возможно, страница сканированная."})
                    continue
                excerpt = page_text[:remaining]
                page_items.append({"page": page_no + 1, "text": excerpt})
                remaining -= len(excerpt)
                if remaining <= 0:
                    break
            extracted = sum(bool(x.get("text")) for x in page_items)
            return json.dumps({
                "url": safe_url,
                "pdf_metadata": {str(k): str(v) for k, v in (reader.metadata or {}).items() if v is not None},
                "total_pages": total_pages,
                "requested_pages": [first, last],
                "returned_pages": [x["page"] for x in page_items],
                "pages_with_extractable_text": extracted,
                "text_limit_reached": remaining <= 0,
                "pages": page_items,
                "warning": "Извлечение текста не гарантирует, что таблицы, формулы, изображения и сноски распознаны корректно. Для них проверяй визуальную страницу PDF."
            }, ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"error": type(exc).__name__ + ": " + str(exc)[:400]}, ensure_ascii=False)

    @mcp.tool()
    def research_verify_doi(doi: str) -> str:
        """Проверяет DOI через Crossref и возвращает зарегистрированные метаданные.

        Используй для проверки названия, авторов, журнала, года, типа публикации
        и DOI. Совпадение Crossref не доказывает корректность результатов статьи
        и не заменяет чтение полного текста. Если DOI отсутствует в Crossref,
        укажи это; не придумывай метаданные.
        """
        value = (doi or "").strip()
        value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value, flags=re.I)
        value = re.sub(r"^doi:\s*", "", value, flags=re.I).strip()
        if not re.fullmatch(r"10\.\d{4,9}/\S+", value):
            return json.dumps({"error": "Некорректный формат DOI.", "doi": value}, ensure_ascii=False)
        try:
            response = requests.get(
                "https://api.crossref.org/works/" + requests.utils.quote(value, safe="/"),
                headers={"User-Agent": UA}, timeout=15
            )
            if response.status_code == 404:
                return json.dumps({"doi": value, "found": False, "source": "Crossref"}, ensure_ascii=False)
            response.raise_for_status()
            item = response.json().get("message", {})
            authors = []
            for author in item.get("author", [])[:30]:
                authors.append(" ".join(x for x in [author.get("given"), author.get("family")] if x))
            result = {
                "doi": item.get("DOI", value),
                "found": True,
                "title": (item.get("title") or [None])[0],
                "authors": authors,
                "container_title": (item.get("container-title") or [None])[0],
                "publisher": item.get("publisher"),
                "type": item.get("type"),
                "published": item.get("published") or item.get("published-print") or item.get("published-online"),
                "volume": item.get("volume"),
                "issue": item.get("issue"),
                "page": item.get("page"),
                "url": item.get("URL"),
                "license": item.get("license", []),
                "source": "Crossref",
                "caveat": "Метаданные Crossref подтверждают регистрацию библиографической записи, но не содержание и достоверность результатов."
            }
            return json.dumps(result, ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"doi": value, "error": type(exc).__name__ + ": " + str(exc)[:300]}, ensure_ascii=False)

    @mcp.tool()
    def research_design_protocol(topic: str, domain: str = "general",
                                 question_type: str = "effectiveness") -> str:
        """Создаёт структурированный план исследования до начала поиска.

        Помогает не пропускать протоколирование вопроса, критерии включения,
        базы, стратегию поиска, извлечение данных, оценку риска смещения,
        синтез и журнал решений. Это шаблон планирования, а не готовый протокол
        с выдуманными критериями. Не заполняй неизвестные параметры догадками.
        """
        subject = (topic or "").strip()
        if not subject:
            return json.dumps({"error": "Укажите тему исследования."}, ensure_ascii=False)
        domain_value = (domain or "general").strip().lower()
        framework = "PICO" if question_type.lower() in ("effectiveness", "intervention", "эффективность", "вмешательство") else "PEO/PCC"
        standards = {
            "medical": ["PRISMA 2020 для систематического обзора", "RoB 2 для РКИ", "ROBINS-I для нерандомизированных вмешательств", "GRADE для определённости доказательств", "AMSTAR 2 для оценки систематических обзоров"],
            "clinical": ["PRISMA 2020", "RoB 2", "ROBINS-I", "GRADE", "AMSTAR 2"],
            "education": ["PRISMA 2020 при систематическом обзоре", "RoB 2 для РКИ", "ROBINS-I для нерандомизированных вмешательств", "отдельная оценка валидности образовательных измерительных инструментов"],
            "general": ["PRISMA 2020 при систематическом обзоре", "подходящий инструмент риска смещения для каждого дизайна", "журнал происхождения данных и решений"]
        }.get(domain_value, ["PRISMA 2020 при систематическом обзоре", "подходящий инструмент риска смещения для каждого дизайна"])
        result = {
            "topic": subject,
            "domain": domain_value,
            "question_framework": framework,
            "required_steps": [
                {"step": 1, "name": "Research question", "output": "Одно проверяемое предложение; популяция/контекст, вмешательство или явление, сравнение, исходы, временной горизонт."},
                {"step": 2, "name": "Protocol", "output": "Критерии включения/исключения, типы дизайнов, языки, период, первичные и вторичные исходы; до поиска зафиксировать протокол и изменения."},
                {"step": 3, "name": "Search", "output": "Несколько независимых баз; полные поисковые строки для каждой базы; дата поиска; поиск ссылок и реестров; сохранить необработанные результаты."},
                {"step": 4, "name": "Deduplication", "output": "Удалять дубликаты по DOI/PMID/названию, сохраняя журнал совпадений; отличать публикации одной когорты от независимых выборок."},
                {"step": 5, "name": "Screening", "output": "Два независимых прохода по заголовку/аннотации и полному тексту; фиксировать причину исключения."},
                {"step": 6, "name": "Full-text extraction", "output": "Читать методы, результаты, таблицы, приложения; сохранять точные страницы, цитаты/фрагменты и статус доступа."},
                {"step": 7, "name": "Data extraction", "output": "Стандартизированная таблица: популяция, дизайн, N, вмешательство, компаратор, исходы, время, статистика, финансирование, конфликты интересов."},
                {"step": 8, "name": "Critical appraisal", "output": "Выбирать инструмент по дизайну; не переносить RoB 2 на квазиэксперименты; оценивать измерения и пропуски."},
                {"step": 9, "name": "Synthesis", "output": "Сначала описательный синтез; метаанализ только при клинической/методологической сопоставимости; проверять шкалы, единицы, зависимость эффектов и гетерогенность."},
                {"step": 10, "name": "Claims ledger", "output": "Каждый вывод привязать к источнику, странице/таблице, типу доказательства, ограничениям и уровню уверенности."},
                {"step": 11, "name": "Audit", "output": "Проверить числовые данные, DOI, противоречия, выборочное цитирование, причинные формулировки и применимость."},
                {"step": 12, "name": "Reproducibility", "output": "Сохранить поисковые строки, дату, версии файлов, решения скрининга, таблицы извлечения и журнал исправлений."}
            ],
            "recommended_standards": standards,
            "unknowns_to_resolve_before_execution": [
                "точная популяция и контекст",
                "точное определение вмешательства/явления",
                "сравнение и минимально значимые исходы",
                "допустимые дизайны",
                "временной период и языки",
                "будет ли количественный метаанализ уместен"
            ],
            "mandatory_output_sections": [
                "Краткий ответ на вопрос",
                "Методы поиска и дата последнего поиска",
                "PRISMA-поток и причины исключения",
                "Таблица характеристик исследований",
                "Оценка риска смещения по каждому исследованию",
                "Синтез результатов с единицами и доверительными интервалами",
                "Противоречия и независимость выборок",
                "Ограничения и пробелы",
                "Выводы с уровнем уверенности",
                "Приложение: поисковые строки и журнал решений"
            ],
            "important": "Не заполняй отсутствующие данные предположениями. Помечай каждый элемент как проверенный по полному тексту, по аннотации, по метаданным или не проверенный."
        }
        return json.dumps(result, ensure_ascii=False, indent=2)
