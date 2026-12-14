"""Evidence-quality screening for research reports.

This is a deterministic screening aid, not an automated critical appraisal,
GRADE assessment, or substitute for reading and verifying the cited studies.
"""
import json
import re
from collections import Counter


def _matches(pattern, text, flags=re.I):
    return [m.group(0) for m in re.finditer(pattern, text, flags)]


def _add(items, severity, code, message, evidence=None):
    item = {"severity": severity, "code": code, "message": message}
    if evidence:
        item["text_evidence"] = evidence[:5]
    items.append(item)


def _study_designs(text):
    patterns = {
        "randomized_trial": r"\b(randomi[sz]ed (?:controlled )?trial|RCT|random allocation)\b",
        "observational": r"\b(cohort|case[- ]control|cross[- ]sectional|observational)\b",
        "survey": r"\b(survey|questionnaire|self[- ]report)\b",
        "qualitative": r"\b(interview|focus group|qualitative|thematic analysis)\b",
        "systematic_review": r"\b(systematic review|PRISMA)\b",
        "meta_analysis": r"\b(meta[- ]analysis|pooled effect|I\u00b2|heterogeneity)\b",
        "theoretical": r"\b(theoretical|conceptual|philosophical|perspective article)\b",
        "quasi_experimental": r"\b(quasi[- ]experimental|nonrandomi[sz]ed intervention)\b",
    }
    return {name: _matches(pattern, text) for name, pattern in patterns.items()
            if _matches(pattern, text)}


def _audit_numbers(text, findings):
    randomized = _matches(r"(?:randomi[sz]ed|allocated|assigned)\D{0,35}(\d{2,6})", text)
    completed = _matches(r"(?:completed|completers?|finished the study)\D{0,35}(\d{2,6})", text)
    if randomized and completed:
        try:
            n1, n2 = int(re.search(r"\d{2,6}", randomized[0]).group()), int(re.search(r"\d{2,6}", completed[0]).group())
            if n2 > n1:
                _add(findings, "high", "sample_size_inconsistency",
                     "Число завершивших превышает число рандомизированных/распределённых; проверьте исходные данные.",
                     [randomized[0], completed[0]])
            elif n2 < n1:
                rate = round((n1 - n2) / n1 * 100, 1)
                _add(findings, "high" if rate >= 15 else "medium", "attrition_detected",
                     f"Обнаружено выбытие примерно {rate}% участников ({n1} распределены, {n2} завершили). Проверьте причины, баланс между группами, обработку пропусков и ITT.",
                     [randomized[0], completed[0]])
        except (ValueError, AttributeError):
            pass

    p_values = _matches(r"\bp\s*[<=>]\s*0?\.\d+\b", text)
    effect_sizes = _matches(r"\b(?:Cohen'?s?\s*d|Hedges'?\s*g|eta\s*\^?\s*2|\u03b7\s*\^?\s*2|OR|RR|HR|SMD|MD)\s*[=:]?\s*[-+]?\d+(?:\.\d+)?", text)
    cis = _matches(r"\b(?:95%\s*)?(?:CI|confidence interval)\b", text)
    if p_values and not (effect_sizes or cis):
        _add(findings, "medium", "statistics_incomplete",
             "Найдены p-значения, но не обнаружены показатели размера эффекта или доверительные интервалы. Проверьте полный статистический отчёт.",
             p_values)
    if effect_sizes and not cis:
        _add(findings, "low", "confidence_intervals_not_detected",
             "Обнаружены показатели эффекта, но доверительные интервалы не распознаны. Убедитесь, что они приведены в первоисточнике.",
             effect_sizes)


def register_review_tools(mcp):
    @mcp.tool()
    def research_review_audit(report_text: str, domain: str = "general") -> str:
        """Проводи предварительный аудит готового исследовательского отчёта.

        Вызови после поиска и чтения источников, до выдачи итогового отчёта.
        Это автоматический скрининг текста, а не формальная оценка риска
        систематической ошибки и не проверка истинности утверждений.
        После результата обязательно вручную проверь первоисточники и каждое
        ключевое утверждение. Различай дизайн исследования и силу доказательств:
        интервью, опросы и теоретические статьи не доказывают причинность;
        обзор не является первичным экспериментом. Для РКИ проверь
        рандомизацию, сокрытие распределения, ослепление, ITT, выбытие,
        регистрацию протокола и заранее заданные исходы. Для обзоров проверь
        PRISMA, протокол/регистрацию, базы и даты поиска, критерии включения,
        риск смещения, гетерогенность и публикационное смещение.
        Для клинических утверждений оцени определённость доказательств по GRADE;
        AMSTAR 2 применяй к систематическим обзорам, RoB 2 — к РКИ.
        Не присваивай GRADE/RoB 2/AMSTAR 2 баллы автоматически по одному
        тексту. Укажи, какие элементы не удалось проверить.
        """
        text = (report_text or "").strip()
        if not text:
            return json.dumps({"error": "Передайте текст отчёта."}, ensure_ascii=False)
        if len(text) > 40000:
            return json.dumps({"error": "Отчёт слишком длинный для одного аудита; передайте его частями до 40000 символов."}, ensure_ascii=False)

        domain_value = (domain or "general").strip().lower()
        findings = []
        designs = _study_designs(text)

        causal = _matches(r"\b(proves?|demonstrates? that|causes?|leads? to|results? in|эффективность доказана|доказывает|приводит к|вызывает|обусловливает|подтверждает причинн\w*)\b", text)
        noncausal = designs.get("survey", []) + designs.get("qualitative", []) + designs.get("theoretical", []) + designs.get("observational", [])
        if causal and noncausal:
            _add(findings, "high", "causal_overclaim_possible",
                 "В отчёте найдены причинно-следственные формулировки и одновременно упоминания неэкспериментальных дизайнов. Проверьте каждое утверждение: опросы, интервью, теоретические статьи и наблюдательные исследования сами по себе не устанавливают причинность.",
                 causal)

        if designs.get("qualitative"):
            _add(findings, "medium", "qualitative_generalizability",
                 "Есть качественные исследования/интервью. Представляйте их как опыт участников и генерацию гипотез, а не как оценку распространённости эффекта.",
                 designs["qualitative"])
        if designs.get("theoretical"):
            _add(findings, "medium", "theoretical_source_used_as_empirical",
                 "Есть теоретические/концептуальные публикации. Они могут обосновывать механизмы и риски, но не должны подаваться как самостоятельное эмпирическое доказательство.",
                 designs["theoretical"])
        if designs.get("survey"):
            _add(findings, "medium", "survey_causality",
                 "Есть опросные данные. Разделяйте самоотчёт, установки/восприятие и объективные клинические или образовательные исходы.",
                 designs["survey"])

        _audit_numbers(text, findings)

        source_status = {
            "full_text": _matches(r"полный текст|full[- ]text|read in full|прочитан полностью", text),
            "abstract_only": _matches(r"только аннотац\w*|abstract only|по аннотации", text),
            "snippet_only": _matches(r"сниппет\w*|snippet only|search snippet", text),
            "blocked": _matches(r"403|paywall|заблокирован|недоступен", text),
        }
        if source_status["abstract_only"] or source_status["snippet_only"] or source_status["blocked"]:
            _add(findings, "medium", "incomplete_source_access",
                 "Часть источников доступна не полностью или заблокирована. Не переносите результаты, численные данные и выводы из аннотации/сниппета как проверенные по полному тексту.",
                 (source_status["abstract_only"] + source_status["snippet_only"] + source_status["blocked"]))

        dois = _matches(r"\b10\.\d{4,9}/[^\s)\]>]+", text)
        normalized_dois = [d.rstrip(".,;") .lower() for d in dois]
        duplicates = [doi for doi, count in Counter(normalized_dois).items() if count > 1]
        if duplicates:
            _add(findings, "low", "duplicate_doi_mentions",
                 "Повторяются DOI. Проверьте, не посчитана ли одна публикация несколько раз в разных базах.",
                 duplicates)

        if designs.get("randomized_trial"):
            required = {
                "randomization": r"рандомизац|randomi[sz]",
                "allocation_concealment": r"сокрыти\w* распределен|allocation concealment",
                "blinding": r"ослеплен|blinding|masked",
                "intention_to_treat": r"intention[- ]to[- ]treat|ITT|по принципу назначенн",
                "attrition": r"выбыл|выбыв|dropout|attrition|потер\w* наблюден",
                "registration": r"регистрац\w* протокол|trial registration|clinicaltrials.gov|ISRCTN",
                "primary_outcome": r"первичн\w* исход|primary outcome",
            }
            missing = [label for label, pattern in required.items() if not re.search(pattern, text, re.I)]
            if missing:
                _add(findings, "medium", "rct_reporting_items_not_found",
                     "Для упомянутых РКИ в тексте отчёта не обнаружены следующие элементы (это не доказывает, что их нет в статье): " + ", ".join(missing) + ". Проверьте CONSORT и полный текст.")

        if designs.get("systematic_review") or designs.get("meta_analysis"):
            required = {
                "protocol_or_registration": r"PROSPERO|регистрац\w* протокол|registered protocol",
                "search_dates_and_databases": r"дата\w* поиск|search date|searched .*database|баз\w* данных",
                "inclusion_criteria": r"критери\w* включен|inclusion criteria",
                "risk_of_bias": r"risk of bias|риск\w* смещен|ROB 2|RoB 2",
                "heterogeneity": r"heterogeneity|гетерогенност|I\u00b2",
            }
            missing = [label for label, pattern in required.items() if not re.search(pattern, text, re.I)]
            if missing:
                _add(findings, "medium", "review_reporting_items_not_found",
                     "Для систематических обзоров/метаанализов в представленном тексте не обнаружены элементы: " + ", ".join(missing) + ". Проверьте PRISMA и полный текст; отсутствие в отчёте не доказывает отсутствие в публикации.")

        if domain_value in ("medical", "clinical", "medicine", "медицина", "клинический"):
            _add(findings, "high", "clinical_evidence_framework_required",
                 "Для клинических выводов требуется отдельная оценка определённости доказательств по GRADE; для систематических обзоров — AMSTAR 2, для РКИ — RoB 2. Этот инструмент не рассчитывает эти оценки автоматически. Проверьте применимость популяции, вмешательства, компаратора, исходов, вреда и длительности наблюдения.")
        elif domain_value not in ("general", "education", "education_research", "образование", "общий"):
            _add(findings, "low", "unknown_domain",
                 "Домен не распознан. Использован общий аудит; специализированные стандарты оценки не применялись.")

        severity_counts = Counter(item["severity"] for item in findings)
        result = {
            "domain": domain_value,
            "screening_only": True,
            "not_a_formal_risk_of_bias_or_GRADE_assessment": True,
            "detected_study_design_mentions": {k: len(v) for k, v in designs.items()},
            "source_access_mentions": {k: len(v) for k, v in source_status.items()},
            "doi_mentions": len(normalized_dois),
            "findings": findings,
            "severity_counts": dict(severity_counts),
            "mandatory_human_review": [
                "Сверить каждое числовое значение с таблицей/результатами первоисточника.",
                "Проверить, соответствует ли сила формулировки дизайну исследования.",
                "Проверить популяцию, компаратор, исходы, длительность и применимость результатов.",
                "Не считать совпадение DOI/аннотации подтверждением того, что полный текст прочитан.",
                "Явно перечислить непроверенные элементы и недоступные источники."
            ],
            "interpretation": "Автоматические флаги указывают, что проверить; они не устанавливают наличие ошибки. Отсутствие флага не означает отсутствие методологической проблемы."
        }
        return json.dumps(result, ensure_ascii=False, indent=2)
