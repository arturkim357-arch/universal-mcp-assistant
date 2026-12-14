"""Deterministic quality checks for extracted study-level evidence.

This tool checks structured extraction records. It does not appraise clinical truth,
replace full-text verification, or calculate GRADE/RoB/AMSTAR scores.
"""
import json
import re
from collections import Counter
from typing import Any


OUTCOME_CLASSES = {
    "confirmed_neurogenic_bladder_dysfunction",
    "urodynamically_unsafe_bladder",
    "non_neurogenic_lower_urinary_tract_dysfunction",
    "lower_urinary_tract_symptoms",
    "urinary_incontinence",
    "urinary_tract_anomaly",
    "upper_urinary_tract_outcome",
    "other",
    "unclear",
}

ALIASES = {
    "n": "sample_size",
    "numerator": "events",
    "denominator": "denominator",
    "percent": "percentage",
    "pct": "percentage",
    "ci": "confidence_interval",
    "p": "p_value",
    "outcome": "outcome_class",
    "level": "extraction_level",
}


def _number(value: Any):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize(record: dict) -> dict:
    result = dict(record)
    for old, new in ALIASES.items():
        if old in result and new not in result:
            result[new] = result[old]
    return result


def _issue(findings, severity, code, message, record_id=None):
    item = {"severity": severity, "code": code, "message": message}
    if record_id is not None:
        item["record_id"] = record_id
    findings.append(item)


def _decimal_tolerance(value: float) -> float:
    text = str(value)
    decimals = len(text.split(".", 1)[1]) if "." in text else 0
    return 0.5 * (10 ** (-decimals)) + 0.05


def _parse_ci(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return _number(value[0]), _number(value[1])
    if isinstance(value, str):
        nums = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", value.replace(",", "."))
        if len(nums) >= 2:
            return _number(nums[0]), _number(nums[1])
    return None, None

def _parse_p(value):
    if isinstance(value, str):
        match = re.search(r"(?:p\\s*)?(<=|>=|<|>)?\\s*(0?\\.\\d+|1(?:\\.0+)?)", value.strip(), re.I)
        if match:
            return _number(match.group(2)), match.group(1) or "="
    number = _number(value)
    return (number, "=") if number is not None else (None, None)


def _ratio_measure(effect):
    return str(effect or "").strip().upper() in {"OR", "RR", "HR", "IRR", "RRR", "PR"}


def audit_records(payload: Any) -> dict:
    if isinstance(payload, dict):
        records = payload.get("records", [])
    else:
        records = payload
    if not isinstance(records, list):
        raise ValueError("Ожидается JSON-массив записей или объект с полем records.")
    if len(records) > 500:
        raise ValueError("За один вызов допускается не более 500 записей.")

    findings = []
    normalized = []
    pmids, dois = [], []
    counts = Counter()

    for index, raw in enumerate(records, start=1):
        if not isinstance(raw, dict):
            _issue(findings, "error", "record_not_object", "Запись должна быть JSON-объектом.", index)
            continue
        r = _normalize(raw)
        normalized.append(r)
        rid = r.get("record_id") or r.get("pmid") or r.get("doi") or index
        counts["records_received"] += 1

        pmid = str(r.get("pmid", "")).strip()
        doi = str(r.get("doi", "")).strip().lower()
        if pmid:
            pmids.append((pmid, rid))
        if doi:
            dois.append((doi, rid))

        level = str(r.get("extraction_level", "")).strip().lower()
        if not level:
            _issue(findings, "warning", "missing_extraction_level",
                   "Не указан уровень извлечения: полный текст, аннотация или поисковый фрагмент.", rid)
        elif level not in {"full_text", "abstract", "snippet", "metadata", "unknown"}:
            _issue(findings, "warning", "unrecognized_extraction_level",
                   "Используйте full_text, abstract, snippet, metadata или unknown.", rid)
        elif level in {"snippet", "metadata", "unknown"}:
            _issue(findings, "high", "weak_source_access",
                   "Результат извлечён не из полного текста; численные выводы требуют проверки.", rid)
        elif level == "abstract":
            _issue(findings, "warning", "abstract_only",
                   "Доступна только аннотация; методологию и численные данные следует сверить с полным текстом.", rid)

        if not r.get("source_location") and not r.get("page") and not r.get("table"):
            _issue(findings, "warning", "missing_source_location",
                   "Не указана страница, таблица, рисунок или раздел первоисточника.", rid)

        outcome = str(r.get("outcome_class", "")).strip().lower()
        if not outcome:
            _issue(findings, "warning", "missing_outcome_class",
                   "Не классифицирован клинический исход.", rid)
        elif outcome not in OUTCOME_CLASSES:
            _issue(findings, "warning", "nonstandard_outcome_class",
                   "Класс исхода не входит в контролируемый список; проверьте, не смешаны ли разные исходы.", rid)
        if outcome in {"unclear", "other"}:
            _issue(findings, "warning", "ambiguous_outcome",
                   "Клинический исход требует ручного уточнения.", rid)

        events = _number(r.get("events"))
        denom = _number(r.get("denominator"))
        pct = _number(r.get("percentage"))
        if events is not None and denom is not None:
            if denom <= 0 or events < 0 or events > denom:
                _issue(findings, "error", "invalid_count_denominator",
                       "Числитель/знаменатель невозможны: проверьте n событий и размер соответствующей подгруппы.", rid)
            elif pct is not None:
                expected = events / denom * 100
                if abs(expected - pct) > _decimal_tolerance(pct):
                    _issue(findings, "error", "percentage_mismatch",
                           f"Процент не совпадает с числителем и знаменателем: {events}/{denom} = {expected:.2f}%, указано {pct}%.", rid)
                else:
                    counts["percentages_arithmetically_consistent"] += 1
        elif pct is not None:
            _issue(findings, "high", "percentage_without_denominator",
                   "Процент указан без проверяемых числителя и знаменателя; нельзя установить, к какой группе он относится.", rid)
        elif events is not None and denom is None:
            _issue(findings, "high", "count_without_denominator",
                   "Указано число событий без знаменателя.", rid)

        sample = _number(r.get("sample_size"))
        if denom is not None and sample is not None and denom > sample:
            _issue(findings, "warning", "subgroup_exceeds_total",
                   "Знаменатель исхода больше общей выборки; возможно, перепутан знаменатель или когорта.", rid)
        if denom is not None and sample is not None and denom < sample and not r.get("denominator_definition"):
            _issue(findings, "warning", "subgroup_denominator_unexplained",
                   "Знаменатель меньше общей выборки, но не описана подгруппа (например, только обследованные пациенты).", rid)

        effect = r.get("effect_measure")
        effect_value = _number(r.get("effect_value"))
        ci = r.get("confidence_interval")
        lo = hi = None
        if effect_value is not None and ci in (None, ""):
            _issue(findings, "warning", "effect_without_ci",
                   "Размер эффекта указан без доверительного интервала.", rid)
        if effect_value is not None and _ratio_measure(effect) and effect_value <= 0:
            _issue(findings, "error", "nonpositive_ratio_estimate",
                   f"{effect} должен быть положительным; проверьте значение и тип меры эффекта.", rid)
        if ci not in (None, ""):
            lo, hi = _parse_ci(ci)
            if lo is None or hi is None:
                _issue(findings, "warning", "unreadable_ci",
                       "Доверительный интервал не удалось разобрать; сохраните нижнюю и верхнюю границы отдельно.", rid)
            elif lo > hi:
                _issue(findings, "error", "invalid_ci_order",
                       "Нижняя граница доверительного интервала выше верхней.", rid)
            else:
                if _ratio_measure(effect) and (lo <= 0 or hi <= 0):
                    _issue(findings, "error", "nonpositive_ratio_ci",
                           f"Доверительный интервал для {effect} должен иметь положительные границы.", rid)
                if effect in {"RD", "MD", "SMD", "差"} and lo > hi:
                    _issue(findings, "error", "invalid_difference_ci",
                           "Проверьте границы доверительного интервала для разности.", rid)
                if effect_value is not None and not (lo <= effect_value <= hi):
                    _issue(findings, "warning", "effect_outside_ci",
                           "Точечная оценка не попадает в указанный доверительный интервал; проверьте извлечение.", rid)

        pval, p_operator = _parse_p(r.get("p_value"))
        if r.get("p_value") not in (None, "") and pval is None:
            _issue(findings, "warning", "unreadable_p_value",
                   "Не удалось разобрать p-value; используйте число или формат '<0.001'.", rid)
        if pval is not None and effect_value is None and not effect:
            _issue(findings, "warning", "p_without_effect_size",
                   "Приведено p-value без размера эффекта; статистическая значимость не показывает величину эффекта.", rid)
        if pval is not None and not (0 <= pval <= 1):
            _issue(findings, "error", "invalid_p_value", "p-value должен находиться в диапазоне от 0 до 1.", rid)

        if lo is not None and hi is not None and lo <= hi and effect:
            null_value = 1.0 if _ratio_measure(effect) else (0.0 if str(effect).upper() in {"RD", "MD", "SMD"} else None)
            if null_value is not None and pval is not None:
                ci_excludes_null = not (lo <= null_value <= hi)
                p_significant = (pval < 0.05) if p_operator in {"=", "<"} else (pval <= 0.05)
                if ci_excludes_null and not p_significant:
                    _issue(findings, "warning", "ci_p_value_discordance",
                           "95% ДИ исключает нулевое значение, но p-value не указывает на статистическую значимость; проверьте, относятся ли показатели к одному анализу.", rid)
                elif not ci_excludes_null and p_significant:
                    _issue(findings, "warning", "ci_p_value_discordance",
                           "95% ДИ включает нулевое значение, но p-value указывает на статистическую значимость; проверьте метод, округление и соответствие анализа.", rid)

        if r.get("abstract_effect_value") is not None and r.get("full_text_effect_value") is not None:
            av = _number(r.get("abstract_effect_value"))
            fv = _number(r.get("full_text_effect_value"))
            if av is not None and fv is not None and av != fv:
                _issue(findings, "high", "abstract_full_text_effect_mismatch",
                       f"Значение эффекта в аннотации ({av}) отличается от полного текста ({fv}); сохраните оба значения и проверьте таблицу/исправления.", rid)
        if r.get("abstract_percentage") is not None and r.get("full_text_percentage") is not None:
            av = _number(r.get("abstract_percentage"))
            fv = _number(r.get("full_text_percentage"))
            if av is not None and fv is not None and av != fv:
                _issue(findings, "high", "abstract_full_text_percentage_mismatch",
                       f"Процент в аннотации ({av}%) отличается от полного текста ({fv}%); не выбирайте значение автоматически.", rid)

        for metric, n_key in (("sensitivity", "positive_cases"), ("specificity", "negative_cases")):
            val = _number(r.get(metric))
            n = _number(r.get(n_key))
            if val is not None and not (0 <= val <= 100):
                _issue(findings, "error", "invalid_diagnostic_metric",
                       f"{metric} должен быть выражен в процентах от 0 до 100.", rid)
            elif val is not None and n is not None and n > 0:
                step = 100 / n
                nearest = round(val / step) * step
                if abs(val - nearest) > 0.26:
                    _issue(findings, "high", "diagnostic_metric_increment_mismatch",
                           f"{metric}={val}% не соответствует обычному шагу 100/{int(n)}={step:.2f}% для {int(n)} случаев; проверьте знаменатель, метод ROC или расчёт.", rid)

        if r.get("claim") and not (r.get("source_location") or r.get("page") or r.get("table")):
            _issue(findings, "warning", "claim_without_locator",
                   "Тезис не привязан к конкретному месту в первоисточнике.", rid)

    for label, pairs in (("PMID", pmids), ("DOI", dois)):
        seen = {}
        for value, rid in pairs:
            if value in seen:
                _issue(findings, "warning", "duplicate_identifier",
                       f"Повторяется {label} {value}; проверьте, не учтена ли одна публикация несколько раз.", rid)
            else:
                seen[value] = rid

    severity_counts = Counter(x["severity"] for x in findings)
    return {
        "status": "audit_completed",
        "records_received": counts["records_received"],
        "findings_total": len(findings),
        "severity_counts": dict(severity_counts),
        "checks": {
            "percentage_arithmetic": "checked when numerator, denominator and percentage are supplied",
            "subgroup_denominators": "screened for unexplained subgroup denominators",
            "outcome_classification": "checked against controlled categories; clinical validity still requires human review",
            "effect_estimates": "checks CI order, ratio-scale positivity, estimate inclusion and abstract/full-text discrepancies",
            "p_values": "parses numeric and threshold p-values; screens CI/p-value discordance",
            "diagnostic_metrics": "checked against possible integer increments when positive/negative case counts are supplied",
            "duplicates": "checked within this submitted batch by PMID and DOI",
        },
        "findings": findings,
        "required_fields_for_best_results": [
            "record_id", "pmid", "doi", "sample_size", "events", "denominator",
            "denominator_definition", "percentage", "outcome_class", "effect_measure",
            "effect_value", "confidence_interval", "p_value", "abstract_effect_value", "full_text_effect_value",
            "abstract_percentage", "full_text_percentage", "positive_cases",
            "negative_cases", "sensitivity", "specificity", "extraction_level",
            "source_location", "claim"
        ],
        "limitations": [
            "Проверка арифметическая и структурная; она не подтверждает, что числа верно переписаны из статьи.",
            "Клиническая классификация требует чтения методов и определения исхода в первоисточнике.",
            "Проверка шагов чувствительности/специфичности является сигналом для проверки, а не доказательством ошибки.",
            "Согласованность 95% ДИ и p-value зависит от того, относятся ли они к одной модели, тесту и набору поправок; флаги требуют проверки.",
            "GRADE, RoB 2, ROBINS-I и AMSTAR 2 автоматически не рассчитываются."
        ]
    }


def register_data_audit_tools(mcp):
    @mcp.tool()
    def research_data_audit(records_json: str) -> str:
        """Провести структурированный аудит извлечённых данных из научных публикаций.

        Передайте JSON-массив записей или объект {"records":[...]}. Для каждой записи
        желательно указать PMID/DOI, размер всей выборки, число событий, знаменатель
        именно для данного исхода, определение подгруппы, процент, класс исхода,
        эффект и 95% ДИ, p-value, число положительных/отрицательных случаев для
        чувствительности/специфичности, уровень доступа к тексту и точное место
        в статье (страница/таблица/раздел). Поддерживаются до 500 записей.
        Инструмент выявляет арифметические несоответствия, неясные знаменатели,
        пропуски и подозрительные статистические показатели. Он НЕ подтверждает
        медицинскую достоверность и не заменяет проверку полного текста.
        """
        try:
            payload = json.loads(records_json)
            return json.dumps(audit_records(payload), ensure_ascii=False, indent=2)
        except json.JSONDecodeError as exc:
            return json.dumps({"status": "error", "message": f"Некорректный JSON: {exc}"}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)
