"""Read-only connectors to official U.S. public healthcare data APIs.

This is an MCP-native integration inspired by the source coverage of Google's
HCLS MCP examples; it is not the OpenAI Healthcare Public Data plugin.
No patient records are accessed. Never submit patient-identifiable information.
"""
import json
import re
from typing import Any

import requests

TIMEOUT = 20
UA = "UniversalMCPAssistant-HealthcarePublicData/1.0 (public-data client)"
MAX_RESULTS = 10


def _get_json(url: str, params: dict | None = None) -> Any:
    response = requests.get(
        url, params=params or {}, headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def _limit(value: int, maximum: int = MAX_RESULTS) -> int:
    return max(1, min(int(value), maximum))


def _clean(value: str, max_length: int = 250) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError("Укажите поисковый запрос.")
    if len(value) > max_length:
        raise ValueError(f"Слишком длинный запрос: максимум {max_length} символов.")
    return value


def _render(source: str, query: str, records: list, note: str = "") -> str:
    payload = {
        "source": source,
        "query": query,
        "retrieved_from": "official public API",
        "result_count": len(records),
        "results": records,
        "limitations": note or (
            "Результаты являются данными первоисточника, а не клинической рекомендацией. "
            "Проверяйте актуальность, применимость и полный документ."
        ),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _records(data: Any, *paths: str) -> list:
    current = data
    for key in paths:
        if not isinstance(current, dict):
            return []
        current = current.get(key)
    return current if isinstance(current, list) else []


def register_healthcare_tools(mcp):
    @mcp.tool()
    def healthcare_pubmed_search(query: str, max_results: int = 5) -> str:
        """Поиск публикаций PubMed через официальный NCBI E-utilities.
        Возвращает PMID, заголовок, год и ссылку; это не подтверждение клинического вывода.
        Не передавайте персональные данные пациентов.
        """
        try:
            q = _clean(query)
            limit = _limit(max_results)
            base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
            search = _get_json(base + "esearch.fcgi", {
                "db": "pubmed", "term": q, "retmode": "json", "retmax": limit,
                "sort": "relevance",
            })
            ids = search.get("esearchresult", {}).get("idlist", [])
            if not ids:
                return _render("PubMed / NCBI", q, [])
            summary = _get_json(base + "esummary.fcgi", {
                "db": "pubmed", "id": ",".join(ids), "retmode": "json",
            })
            result = summary.get("result", {})
            rows = []
            for pmid in ids:
                item = result.get(pmid, {})
                rows.append({
                    "pmid": pmid, "title": item.get("title", ""),
                    "pubdate": item.get("pubdate", ""),
                    "journal": item.get("fulljournalname", ""),
                    "authors": [a.get("name", "") for a in item.get("authors", [])[:8]],
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                })
            return _render("PubMed / NCBI", q, rows,
                           "Метаданные PubMed. Для оценки доказательств откройте статью и проверьте дизайн, результаты и ограничения.")
        except Exception as exc:
            return f"PubMed временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_trials_search(query: str, max_results: int = 5) -> str:
        """Поиск исследований в ClinicalTrials.gov API v2: NCT ID, статус, фазы и ссылки."""
        try:
            q = _clean(query)
            data = _get_json("https://clinicaltrials.gov/api/v2/studies", {
                "query.term": q, "pageSize": _limit(max_results), "format": "json",
                "countTotal": "false",
                "fields": "NCTId,BriefTitle,OverallStatus,Phase,StudyType,StartDate,CompletionDate,StudyUrl",
            })
            rows = []
            for study in data.get("studies", []):
                p = study.get("protocolSection", {})
                ident = p.get("identificationModule", {})
                status = p.get("statusModule", {})
                design = p.get("designModule", {})
                rows.append({
                    "nct_id": (ident.get("nctId") or ""),
                    "title": ident.get("briefTitle", ""),
                    "status": status.get("overallStatus", ""),
                    "phases": design.get("phases", []),
                    "study_type": design.get("studyType", ""),
                    "start_date": (status.get("startDateStruct") or {}).get("date", ""),
                    "completion_date": (status.get("completionDateStruct") or {}).get("date", ""),
                    "url": "https://clinicaltrials.gov/study/" + (ident.get("nctId") or ""),
                })
            return _render("ClinicalTrials.gov", q, rows,
                           "Реестр исследований. Регистрация исследования не означает доказанную эффективность или одобрение вмешательства.")
        except Exception as exc:
            return f"ClinicalTrials.gov временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_drug_lookup(query: str, max_results: int = 5) -> str:
        """Поиск названий препаратов в RxNorm и DailyMed. Возвращает идентификаторы и официальные SPL-ссылки."""
        try:
            q = _clean(query, 200)
            limit = _limit(max_results)
            rx = _get_json("https://rxnav.nlm.nih.gov/REST/drugs.json", {"name": q})
            groups = _records(rx, "drugGroup", "conceptGroup")
            concepts = []
            for group in groups:
                for concept in group.get("conceptProperties", []) or []:
                    concepts.append({
                        "rxcui": concept.get("rxcui"),
                        "name": concept.get("name"),
                        "synonym": concept.get("synonym"),
                        "tty": concept.get("tty"),
                        "source": "RxNorm",
                        "url": "https://rxnav.nlm.nih.gov/REST/rxcui/" + str(concept.get("rxcui") or "") + "/properties.json",
                    })
            dm = _get_json("https://dailymed.nlm.nih.gov/dailymed/services/v2/drugnames.json", {
                "drug_name": q, "page": 1, "pagesize": limit,
            })
            dailymed = []
            for item in dm.get("data", [])[:limit]:
                dailymed.append({
                    "drug_name": item.get("drug_name", ""),
                    "setid": item.get("setid", ""),
                    "source": "DailyMed",
                    "url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=" + str(item.get("setid") or ""),
                })
            return _render("RxNorm + DailyMed", q, concepts[:limit] + dailymed,
                           "RxNorm нормализует лекарственные понятия; DailyMed публикует FDA-submitted labeling. Проверяйте конкретную форму, дозировку, страну и дату редакции. Это не назначение лечения.")
        except Exception as exc:
            return f"RxNorm/DailyMed временно недоступны: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_fda_search(query: str, dataset: str = "drug_label", max_results: int = 5) -> str:
        """Поиск в openFDA: drug_label или drug_event. Для нежелательных явлений учитывайте неполноту и отсутствие причинно-следственной связи."""
        try:
            q = _clean(query, 300)
            limit = _limit(max_results)
            if dataset not in {"drug_label", "drug_event"}:
                return "dataset должен быть drug_label или drug_event."
            endpoint = "label" if dataset == "drug_label" else "event"
            params = {"search": q, "limit": limit}
            data = _get_json(f"https://api.fda.gov/drug/{endpoint}.json", params)
            rows = []
            for item in data.get("results", []):
                if dataset == "drug_label":
                    rows.append({
                        "brand_name": (item.get("openfda", {}).get("brand_name") or [""])[0],
                        "generic_name": (item.get("openfda", {}).get("generic_name") or [""])[0],
                        "manufacturer": (item.get("openfda", {}).get("manufacturer_name") or [""])[0],
                        "effective_time": item.get("effective_time", ""),
                        "warnings": (item.get("warnings") or item.get("boxed_warning") or [])[:2],
                        "url": "https://api.fda.gov/drug/label.json",
                    })
                else:
                    rows.append({
                        "safety_report_id": item.get("safetyreportid", ""),
                        "receivedate": item.get("receivedate", ""),
                        "serious": item.get("serious", ""),
                        "patient_reactions": [
                            r.get("reactionmeddrapt", "")
                            for r in (item.get("patient", {}).get("reaction") or [])[:5]
                        ],
                        "medicinal_products": [
                            p.get("medicinalproduct", "")
                            for p in (item.get("patient", {}).get("drug") or [])[:5]
                        ],
                        "url": "https://api.fda.gov/drug/event.json",
                    })
            note = ("Маркировка FDA; не является российской инструкцией." if dataset == "drug_label" else
                    "Сообщения о нежелательных явлениях не доказывают причинность, частоту или сравнительный риск; возможны дубли и неполнота.")
            return _render("openFDA " + dataset, q, rows, note)
        except Exception as exc:
            return f"openFDA временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_cms_coverage_search(query: str, max_results: int = 5) -> str:
        """Поиск в официальном CMS Medicare Coverage Database через открытый Coverage API."""
        try:
            q = _clean(query, 200)
            limit = _limit(max_results)
            data = _get_json("https://api.coverage.cms.gov/v1/reports/national-coverage-ncd/")
            rows = data if isinstance(data, list) else data.get("data", data.get("results", []))
            terms = q.casefold().split()
            filtered = []
            for item in rows if isinstance(rows, list) else []:
                blob = json.dumps(item, ensure_ascii=False).casefold()
                if all(term in blob for term in terms):
                    filtered.append({
                        "document": item,
                        "source": "CMS Medicare Coverage Database",
                        "url": "https://www.cms.gov/medicare-coverage-database/",
                    })
                if len(filtered) >= limit:
                    break
            return _render("CMS Medicare Coverage Database (NCD report)", q, filtered,
                           "Поиск выполняется по опубликованному отчёту NCD. Он не охватывает автоматически все LCD и статьи; проверяйте конкретного MAC, регион и актуальную версию.")
        except Exception as exc:
            return f"CMS Coverage API временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_cms_open_data_search(query: str, max_results: int = 5) -> str:
        """Поиск наборов данных в официальном каталоге CMS data.gov-compatible DCAT."""
        try:
            q = _clean(query, 250).casefold()
            limit = _limit(max_results)
            data = _get_json("https://data.cms.gov/data.json")
            datasets = data.get("dataset", []) if isinstance(data, dict) else []
            terms = q.split()
            rows = []
            for item in datasets:
                title = item.get("title", "")
                description = item.get("description", "")
                blob = (str(title) + " " + str(description)).casefold()
                if all(term in blob for term in terms):
                    dist = item.get("distribution") or []
                    rows.append({
                        "title": title,
                        "description": str(description)[:1000],
                        "modified": item.get("modified", ""),
                        "publisher": (item.get("publisher") or {}).get("name", ""),
                        "distributions": [
                            {"format": d.get("format", ""), "url": d.get("downloadURL") or d.get("accessURL", "")}
                            for d in dist[:3]
                        ],
                        "source_url": item.get("landingPage", "https://data.cms.gov/"),
                    })
                if len(rows) >= limit:
                    break
            return _render("CMS Open Data Catalog", q, rows,
                           "Каталог наборов данных CMS. Описание набора не является анализом качества данных; проверяйте методологию и период охвата.")
        except Exception as exc:
            return f"Каталог CMS временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_care_compare_search(query: str, max_results: int = 5) -> str:
        """Поиск официальных наборов CMS Provider Data Catalog, используемых Medicare Care Compare."""
        try:
            q = _clean(query, 250)
            limit = _limit(max_results)
            data = _get_json("https://data.cms.gov/provider-data/api/1/search", {"keyword": q})
            items = data if isinstance(data, list) else data.get("results", data.get("data", []))
            rows = []
            for item in items[:limit] if isinstance(items, list) else []:
                dataset_id = item.get("identifier") or item.get("id") or item.get("dataset_id", "")
                rows.append({
                    "title": item.get("title", item.get("name", "")),
                    "description": str(item.get("description", ""))[:800],
                    "dataset_id": dataset_id,
                    "api_url": (f"https://data.cms.gov/provider-data/api/1/datastore/query/{dataset_id}/0" if dataset_id else ""),
                    "source_url": "https://data.cms.gov/provider-data/",
                })
            return _render("CMS Provider Data Catalog / Medicare Care Compare", q, rows,
                           "Каталог содержит данные, используемые Medicare Care Compare, но не является рейтингом для клинического выбора. Показатели зависят от типа учреждения, периода и методики CMS.")
        except Exception as exc:
            return f"CMS Provider Data Catalog временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_npi_lookup(
        organization: str = "", first_name: str = "", last_name: str = "",
        city: str = "", state: str = "", postal_code: str = "", max_results: int = 5,
    ) -> str:
        """Поиск организаций и специалистов в официальном NPPES NPI Registry США.
        Используйте только публичные профессиональные данные, не данные пациентов.
        """
        try:
            params = {"version": "2.1", "limit": _limit(max_results)}
            supplied = {
                "organization_name": organization, "first_name": first_name,
                "last_name": last_name, "city": city, "state": state,
                "postal_code": postal_code,
            }
            if not any(str(v).strip() for v in supplied.values()):
                return "Укажите название организации или профессиональные поисковые поля."
            for key, value in supplied.items():
                value = str(value or "").strip()
                if value:
                    if len(value) > 100:
                        return f"Поле {key}: максимум 100 символов."
                    params[key] = value
            data = _get_json("https://npiregistry.cms.hhs.gov/api/", params)
            rows = []
            for item in data.get("results", []):
                basic = item.get("basic", {})
                addresses = item.get("addresses", [])
                primary = next((a for a in addresses if a.get("address_purpose") == "LOCATION"), {})
                rows.append({
                    "npi": item.get("number"),
                    "entity_type": item.get("enumeration_type"),
                    "name": (basic.get("organization_name") or
                             " ".join(x for x in [basic.get("first_name"), basic.get("last_name")] if x)),
                    "credential": basic.get("credential", ""),
                    "status": basic.get("status", ""),
                    "primary_location": {
                        "city": primary.get("city", ""), "state": primary.get("state", ""),
                        "postal_code": primary.get("postal_code", ""),
                    },
                    "taxonomy": [
                        {"code": t.get("code"), "description": t.get("desc")}
                        for t in item.get("taxonomies", [])[:4]
                    ],
                    "url": "https://npiregistry.cms.hhs.gov/",
                })
            return _render("NPPES NPI Registry", json.dumps(supplied, ensure_ascii=False), rows,
                           "NPI подтверждает наличие записи в реестре, но не является самостоятельной проверкой лицензии, квалификации, качества или текущего права практики.")
        except Exception as exc:
            return f"NPPES NPI Registry временно недоступен: {type(exc).__name__}: {str(exc)[:250]}"

    @mcp.tool()
    def healthcare_public_data_guide() -> str:
        """Возвращает каталог подключённых официальных медицинских источников и ограничения."""
        return json.dumps({
            "integration": "Healthcare Public Data — MCP-native implementation",
            "not_the_original_plugin": True,
            "sources": {
                "PubMed": "NCBI E-utilities",
                "ClinicalTrials.gov": "API v2",
                "DailyMed and RxNorm": "NLM DailyMed Services + RxNav REST",
                "openFDA": "FDA drug labeling and adverse event endpoints",
                "CMS Coverage": "Medicare Coverage API (NCD report search)",
                "CMS Open Data": "CMS DCAT public catalog",
                "Medicare Care Compare": "CMS Provider Data Catalog search",
                "NPI Registry": "NPPES API 2.1",
            },
            "safety": [
                "Read-only access to public APIs; no patient records or EHR access.",
                "Never submit patient names, dates of birth, record numbers, or other identifiers.",
                "U.S. administrative and regulatory data are not Russian clinical guidelines.",
                "A search result, registry entry, safety report, or trial registration is not proof of clinical efficacy or causality.",
                "Check the primary source, update date, population, methods, and jurisdiction before clinical use.",
            ],
            "documentation": {
                "PubMed": "https://www.ncbi.nlm.nih.gov/books/NBK25501/",
                "ClinicalTrials.gov": "https://clinicaltrials.gov/data-api/about-api",
                "DailyMed": "https://dailymed.nlm.nih.gov/dailymed/app-support-web-services.cfm",
                "RxNorm": "https://rxnav.nlm.nih.gov/",
                "openFDA": "https://open.fda.gov/apis/",
                "CMS Coverage": "https://api.coverage.cms.gov/docs/",
                "CMS Open Data": "https://data.cms.gov/api-docs",
                "Care Compare": "https://data.cms.gov/provider-data/docs",
                "NPI": "https://npiregistry.cms.hhs.gov/api-page",
            },
        }, ensure_ascii=False, indent=2)
