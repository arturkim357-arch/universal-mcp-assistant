"""End-to-end verification of scientific claims against PubMed, Crossref and local evidence audits.

This tool verifies identifiers and source excerpts deterministically. It does not
make semantic or clinical judgments and does not fetch arbitrary user-supplied URLs.
"""
import json
import re
import unicodedata
import xml.etree.ElementTree as ET

import requests

from research_data_audit import audit_records

NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
UA = "ScientificResearchMCP/1.1 (claim verification)"


def _norm(value):
    value = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def _clean_doi(value):
    value = str(value or "").strip()
    value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value, flags=re.I)
    value = re.sub(r"^doi:\s*", "", value, flags=re.I)
    return value.strip()


def _fetch_pubmed(pmid):
    if not re.fullmatch(r"\d{1,9}", str(pmid or "")):
        return {"found": False, "error": "invalid_pmid_format"}
    response = requests.get(
        NCBI + "efetch.fcgi",
        params={"db": "pubmed", "id": str(pmid), "retmode": "xml"},
        headers={"User-Agent": UA},
        timeout=20,
    )
    response.raise_for_status()
    root = ET.fromstring(response.content)
    article = root.find(".//PubmedArticle")
    if article is None:
        return {"found": False, "error": "pmid_not_found"}
    citation = article.find("./MedlineCitation")
    art = citation.find("./Article") if citation is not None else None
    if art is None:
        return {"found": False, "error": "article_metadata_missing"}

    title_node = art.find("ArticleTitle")
    title = "".join(title_node.itertext()).strip() if title_node is not None else ""
    abstract_parts = []
    for part in art.findall("./Abstract/AbstractText"):
        label = part.attrib.get("Label") or part.attrib.get("NlmCategory") or ""
        body = "".join(part.itertext()).strip()
        if body:
            abstract_parts.append((label + ": " if label else "") + body)
    doi = ""
    for item in article.findall("./PubmedData/ArticleIdList/ArticleId"):
        if item.attrib.get("IdType") == "doi":
            doi = (item.text or "").strip()
            break
    journal = ""
    if art.find("./Journal/Title") is not None:
        journal = "".join(art.find("./Journal/Title").itertext()).strip()
    return {
        "found": True,
        "pmid": str(pmid),
        "title": title,
        "doi": doi,
        "journal": journal,
        "abstract": "\n".join(abstract_parts),
        "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/" + str(pmid) + "/",
        "source": "PubMed / NCBI E-utilities",
    }


def _fetch_crossref(doi):
    doi = _clean_doi(doi)
    if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
        return {"found": False, "error": "invalid_doi_format", "doi": doi}
    response = requests.get(
        "https://api.crossref.org/works/" + requests.utils.quote(doi, safe="/"),
        headers={"User-Agent": UA},
        timeout=20,
    )
    if response.status_code == 404:
        return {"found": False, "doi": doi, "source": "Crossref"}
    response.raise_for_status()
    item = response.json().get("message", {})
    return {
        "found": True,
        "doi": item.get("DOI", doi),
        "title": (item.get("title") or [None])[0],
        "journal": (item.get("container-title") or [None])[0],
        "type": item.get("type"),
        "publisher": item.get("publisher"),
        "url": item.get("URL"),
        "source": "Crossref",
    }


def _audit_one(record, index):
    rid = str(record.get("record_id") or "record_" + str(index))
    findings = []
    result = {
        "record_id": rid,
        "identity": {},
        "evidence": {},
  "manual_semantic_review_required": True,
    }

    pmid = str(record.get("pmid") or "").strip()
    doi = _clean_doi(record.get("doi"))
    source_type = str(record.get("source_type") or "unknown").strip().lower()
    quote = str(record.get("evidence_quote") or "").strip()
    context = str(record.get("source_context") or "").strip()

    pubmed = None
    crossref = None
    if pmid:
        try:
            pubmed = _fetch_pubmed(pmid)
            result["identity"]["pubmed"] = pubmed
            if not pubmed.get("found"):
                findings.append({"severity": "high", "code": "pubmed_identity_not_verified"})
        except Exception as exc:
            result["identity"]["pubmed"] = {
                "found": False, "error": type(exc).__name__ + ": " + str(exc)[:250]
            }
            findings.append({"severity": "high", "code": "pubmed_lookup_failed"})

    if doi:
        try:
            crossref = _fetch_crossref(doi)
            result["identity"]["crossref"] = crossref
            if not crossref.get("found"):
                findings.append({"severity": "high", "code": "crossref_doi_not_found"})
        except Exception as exc:
            result["identity"]["crossref"] = {
                "found": False, "error": type(exc).__name__ + ": " + str(exc)[:250]
            }
            findings.append({"severity": "high", "code": "crossref_lookup_failed"})

    if not pmid and not doi:
        findings.append({"severity": "high", "code": "missing_source_identity"})

    if pubmed and pubmed.get("found") and doi:
        pubmed_doi = _clean_doi(pubmed.get("doi"))
        if pubmed_doi and pubmed_doi.casefold() != doi.casefold():
            findings.append({
                "severity": "high", "code": "pubmed_doi_mismatch",
                "message": "Переданный DOI отличается от DOI, указанного в записи PubMed."
            })
        elif not pubmed_doi:
            findings.append({
                "severity": "warning", "code": "pubmed_doi_missing",
                "message": "В записи PubMed DOI не указан; соответствие PMID и DOI не подтверждено."
            })

          if pubmed and pubmed.get("found") and crossref and crossref.get("found"):
        ptitle = _norm(pubmed.get("title")).rstrip(" .,:;!?")
        ctitle = _norm(crossref.get("title")).rstrip(" .,:;!?")
        if ptitle and ctitle and ptitle != ctitle:
            findings.append({
                "severity": "warning", "code": "pubmed_crossref_title_mismatch",
                "message": "Заголовки в PubMed и Crossref различаются; проверьте вариант названия и идентификаторы."
            })

    evidence = {
        "quote_in_submitted_context": bool(quote and context and _norm(quote) in _norm(context)),
        "quote_verified_against_pubmed_abstract": None,
        "source_context_origin_verified": False,
    }
    if quote and context and not evidence["quote_in_submitted_context"]:
        findings.append({"severity": "high", "code": "quote_not_found_in_submitted_context"})

    if source_type == "abstract":
        if pubmed and pubmed.get("found"):
            abstract = pubmed.get("abstract") or ""
            evidence["quote_verified_against_pubmed_abstract"] = bool(
                quote and abstract and _norm(quote) in _norm(abstract)
            )
            if quote and not evidence["quote_verified_against_pubmed_abstract"]:
                findings.append({
                    "severity": "high", "code": "quote_not_found_in_pubmed_abstract",
                    "message": "Цитата отсутствует в аннотации, полученной непосредственно из PubMed."
                })
            elif not abstract:
                findings.append({
                    "severity": "warning", "code": "pubmed_abstract_unavailable"
                })
        else:
            findings.append({
                "severity": "warning", "code": "abstract_quote_not_independently_verified",
                "message": "Без доступной записи PubMed цитата сверена только с переданным контекстом."
            })
    elif source_type in {"full_text", "supplement", "guideline", "webpage"}:
        findings.append({
            "severity": "warning", "code": "non_pubmed_source_context_not_independently_fetched",
            "message": "Для этого типа источника инструмент проверил цитату в переданном контексте, но не загрузил первоисточник."
        })
    else:
        findings.append({
            "severity": "warning", "code": "source_type_not_verified",
            "message": "Укажите source_type: abstract, full_text, supplement, guideline или webpage."
        })

    result["evidence"] = evidence
    result["findings"] = findings
    result["status"] = "checks_completed"
    return result


def register_claim_verification_tools(mcp):
    @mcp.tool()
    def research_claim_verification(records_json: str) -> str:
        """Выполняет комплексную проверку научных утверждений по нескольким уровням.

        Вход: JSON-массив или объект {"records":[...]}. На каждую запись передавай:
        record_id, claim, pmid и/или doi, source_type, source_location,
        evidence_quote, source_context. Для числовой проверки дополнительно:
        sample_size, events, denominator, denominator_definition, percentage,
        outcome_class, effect_measure, effect_value, confidence_interval,
        p_value, extraction_level, positive_cases, negative_cases,
        sensitivity, specificity.

        Инструмент независимо запрашивает PubMed по PMID и Crossref по DOI,
        сравнивает доступные библиографические данные, проверяет цитату в
        переданном контексте, а для source_type=abstract дополнительно ищет
        цитату в аннотации, полученной из PubMed. Числовые поля передаются
        в существующий audit_records для арифметических и структурных проверок.

        НЕ оценивает клинический смысл утверждения, риск смещения, GRADE,
        достоверность результатов и причинность. Не загружает произвольные
        URL и не подтверждает происхождение контекста полного текста.
        """
        try:
            payload = json.loads(records_json)
            records = payload.get("records", []) if isinstance(payload, dict) else payload
            if not isinstance(records, list):
                raise ValueError("Ожидается JSON-массив или объект с массивом records.")
            if len(records) > 100:
                raise ValueError("За один вызов допускается не более 100 записей.")
            if any(not isinstance(item, dict) for item in records):
                raise ValueError("Каждая запись должна быть JSON-объектом.")
        except Exception as exc:
            return json.dumps({"status": "invalid_input", "error": str(exc)}, ensure_ascii=False)

        checked = []
        for index, record in enumerate(records, start=1):
            checked.append(_audit_one(record, index))

        try:
            numeric_audit = audit_records(records)
        except Exception as exc:
            numeric_audit = {
                "status": "error",
                "message": type(exc).__name__ + ": " + str(exc)[:300],
            }

        severity_counts = {}
        total_findings = 0
        for item in checked:
            for finding in item.get("findings", []):
                severity = finding.get("severity", "warning")
                severity_counts[severity] = severity_counts.get(severity, 0) + 1
                total_findings += 1

        output = {
            "status": "verification_completed",
            "summary": {
                "records_received": len(records),
                "records_with_pubmed_lookup": sum(bool(str(x.get("pmid") or "").strip()) for x in records),
                "records_with_crossref_lookup": sum(bool(str(x.get("doi") or "").strip()) for x in records),
              "manual_semantic_review_required": sum(
    bool(item.get("manual_semantic_review_required", True)) for item in checked
),
                "identity_and_quote_findings": total_findings,
                "numeric_audit_findings": numeric_audit.get("findings_total"),
            },
            "records": checked,
            "identity_and_quote_severity_counts": severity_counts,
            "numeric_audit": numeric_audit,
            "interpretation": {
                "verified_identity": "PubMed/Crossref lookup verifies available bibliographic records, not study validity.",
                "abstract_quote": "For source_type=abstract, quote is checked against the abstract fetched directly from PubMed.",
                "full_text_quote": "For full_text/supplement/guideline/webpage, only the submitted context is checked; the source itself is not fetched.",
                "semantic_support": "Always requires human review against the original source, including definitions, methods, tables, denominators and limitations.",
                "numeric_audit": "Checks arithmetic and structural consistency of supplied numbers; it cannot confirm that values were transcribed correctly."
            },
            "limitations": [
                "A DOI found in Crossref does not prove that the article's findings are correct.",
                "A PMID and DOI are cross-checked only when both are supplied and corresponding metadata are available.",
                "A matching quote does not prove semantic support for the claim.",
                "Only abstract quotations are independently checked against PubMed text; full-text source provenance remains unverified.",
                "Network/API failures are reported and must not be interpreted as proof that an identifier is invalid.",
                "No automatic risk-of-bias, GRADE, or clinical judgment is performed."
            ]
        }
        return json.dumps(output, ensure_ascii=False, indent=2)
