"""Audit provenance and traceability of scientific claims to source excerpts.

This tool validates metadata and exact quote-to-context matching. It does NOT
decide whether a quote semantically supports a claim; that requires human review.
"""
import json
import re
import unicodedata

MAX_RECORDS = 300
VALID_SOURCE_TYPES = {"full_text", "abstract", "supplement", "guideline", "webpage", "unknown"}
VALID_ASSESSMENTS = {"supports", "partially_supports", "contradicts", "unclear", "not_assessed"}


def _norm(value):
    value = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def register_evidence_audit_tools(mcp):
    @mcp.tool()
    def research_evidence_audit(records_json: str) -> str:
        """Проверяет прослеживаемость научных утверждений до конкретных фрагментов источника.

        Передавай JSON-массив записей или объект {"records": [...]}. Для каждой
        записи укажи claim, PMID и/или DOI и/или source_url, source_type,
        source_location (например, Results, стр. 6, Table 2), evidence_quote
        (дословный фрагмент) и source_context (текст того же места, извлечённый
        из первоисточника). Инструмент проверяет метаданные, наличие локатора,
        точное совпадение цитаты с контекстом, дубликаты и заполненность полей.

        ВАЖНО: совпадение цитаты подтверждает только её наличие в переданном
        контексте. Оно НЕ доказывает, что цитата логически подтверждает claim,
        что контекст действительно получен из указанного источника или что
        источник достоверен. Семантическую связь оценивает человек по оригиналу.
        Не передавай пересказ вместо дословной цитаты.
        """
        try:
            payload = json.loads(records_json)
            records = payload.get("records", []) if isinstance(payload, dict) else payload
            if not isinstance(records, list):
                raise ValueError("Ожидается JSON-массив или объект с массивом records.")
            if len(records) > MAX_RECORDS:
                raise ValueError(f"За один вызов допускается не более {MAX_RECORDS} записей.")
        except Exception as exc:
            return json.dumps({"status": "invalid_input", "error": str(exc)}, ensure_ascii=False)

        findings = []
        seen_pmids, seen_dois = {}, {}
        summary = {
            "records_received": len(records),
            "quote_matches": 0,
            "quote_not_found": 0,
            "records_with_complete_locator": 0,
            "records_missing_source_identity": 0,
            "manual_semantic_review_required": len(records),
        }

        def add(severity, code, message, record_id):
            findings.append({
                "severity": severity, "code": code,
                "message": message, "record_id": record_id
            })

        for index, record in enumerate(records):
            if not isinstance(record, dict):
                add("high", "invalid_record", "Запись должна быть JSON-объектом.", str(index + 1))
                continue

            rid = str(record.get("record_id") or f"record_{index + 1}")
            claim = str(record.get("claim") or "").strip()
            pmid = str(record.get("pmid") or "").strip()
            doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", str(record.get("doi") or "").strip(), flags=re.I)
            doi = re.sub(r"^doi:\\s*", "", doi, flags=re.I)
            source_url = str(record.get("source_url") or "").strip()
            source_type = str(record.get("source_type") or "unknown").strip().lower()
            location = str(record.get("source_location") or "").strip()
            quote = str(record.get("evidence_quote") or "").strip()
            context = str(record.get("source_context") or "").strip()
            assessment = str(record.get("semantic_assessment") or "not_assessed").strip().lower()

            if not claim:
                add("high", "missing_claim", "Не заполнено проверяемое научное утверждение (claim).", rid)
            if not (pmid or doi or source_url):
                summary["records_missing_source_identity"] += 1
                add("high", "missing_source_identity", "Нет PMID, DOI или URL источника.", rid)
            if pmid and not re.fullmatch(r"\d{1,9}", pmid):
                add("high", "invalid_pmid_format", "PMID должен содержать только цифры.", rid)
            if doi and not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
                add("high", "invalid_doi_format", "DOI не соответствует ожидаемому формату.", rid)

            if source_type not in VALID_SOURCE_TYPES:
                add("warning", "unknown_source_type", "Неизвестный source_type; используйте full_text, abstract, supplement, guideline, webpage или unknown.", rid)
            if source_type == "unknown":
                add("warning", "source_type_unknown", "Не определено, откуда извлечён фрагмент: из полного текста, аннотации или другого источника.", rid)

            if location:
                summary["records_with_complete_locator"] += 1
            else:
                add("high", "missing_source_location", "Нет точного локатора: раздела, страницы, таблицы или другого места в источнике.", rid)

            if not quote:
                add("high", "missing_evidence_quote", "Не приложен дословный фрагмент, на котором основано утверждение.", rid)
            elif len(quote) > 2000:
                add("warning", "quote_too_long", "Цитата превышает 2000 символов; сократите до минимального подтверждающего фрагмента.", rid)

            if not context:
                add("high", "missing_source_context", "Нет текста контекста из первоисточника для проверки дословного совпадения.", rid)
            elif quote:
                if _norm(quote) in _norm(context):
                    summary["quote_matches"] += 1
                else:
                    summary["quote_not_found"] += 1
                    add("high", "quote_not_found_in_context", "Дословная цитата не найдена в переданном source_context. Проверьте копирование, OCR и соответствие страницы.", rid)

            if assessment not in VALID_ASSESSMENTS:
                add("warning", "invalid_semantic_assessment", "Недопустимый semantic_assessment; используйте supports, partially_supports, contradicts, unclear или not_assessed.", rid)
            elif assessment == "not_assessed":
                add("warning", "semantic_review_pending", "Семантическая связь между цитатой и утверждением ещё не оценена человеком.", rid)
            elif assessment in {"partially_supports", "contradicts", "unclear"}:
                add("warning", "semantic_review_attention", "Указана неполная поддержка, противоречие или неопределённость; проверьте формулировку вывода.", rid)

            if pmid:
                if pmid in seen_pmids:
                    add("warning", "duplicate_pmid", f"PMID уже использован в записи {seen_pmids[pmid]}; проверьте, не дублируется ли публикация.", rid)
                else:
                    seen_pmids[pmid] = rid
            if doi:
                key = doi.casefold()
                if key in seen_dois:
                    add("warning", "duplicate_doi", f"DOI уже использован в записи {seen_dois[key]}; проверьте дубликат.", rid)
                else:
                    seen_dois[key] = rid

        severity_counts = {}
        for item in findings:
            severity_counts[item["severity"]] = severity_counts.get(item["severity"], 0) + 1

        result = {
            "status": "audit_completed",
            "summary": summary,
            "findings_total": len(findings),
            "severity_counts": severity_counts,
            "findings": findings,
            "interpretation": {
                "quote_match": "Подтверждает только наличие переданного фрагмента в переданном контексте, но не его происхождение и не семантическую поддержку утверждения.",
                "semantic_support": "Требует ручного сопоставления claim с полным контекстом первоисточника, включая методы, таблицы, знаменатели и ограничения.",
                "source_identity": "Формат PMID/DOI проверяется локально; регистрация и библиографические метаданные требуют отдельной проверки через PubMed/Crossref."
            },
            "required_fields_for_best_results": [
                "record_id", "claim", "pmid", "doi", "source_url",
                "source_type", "source_location", "evidence_quote",
                "source_context", "semantic_assessment"
            ],
            "limitations": [
                "Инструмент не загружает первоисточник и не подтверждает, что source_context взят именно из указанной статьи.",
                "Совпадение цитаты не доказывает, что она подтверждает claim.",
                "Для оценки смысла необходимо читать окружающий контекст, методы, таблицы и определения исходов.",
                "OCR и ошибки извлечения PDF могут приводить к ложному отсутствию совпадения."
            ]
        }
        return json.dumps(result, ensure_ascii=False, indent=2)
