"""Zero-cost-first multi-model router.

OpenRouter's free router is the default: it selects an available $0 model.
Explicit OpenRouter model IDs are accepted only when the catalog reports
zero prompt and completion prices (or the ID ends in :free).
Groq and Gemini are optional free-tier fallbacks; provider quotas/terms apply.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import time
from urllib.parse import quote

import requests

TIMEOUT = 90
_COMPARE_POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="compare")
MAX_PROMPT_CHARS = 30000
MAX_SYSTEM_CHARS = 8000
MAX_OUTPUT_TOKENS = 4096
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"

PROVIDERS = {
    "openrouter": {
        "key_env": "OPENROUTER_API_KEY",
        "model_env": "OPENROUTER_MODEL",
        "default_model": "openrouter/free",
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "kind": "openai",
    },
    "groq": {
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
        "default_model": "openai/gpt-oss-120b",
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "kind": "openai",
    },
    "gemini": {
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-2.5-flash",
        "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        "kind": "gemini",
    },
}


def _provider_config(name):
    config = PROVIDERS[name]
    key = os.environ.get(config["key_env"], "").strip()
    model = os.environ.get(config["model_env"], config["default_model"]).strip()
    return key, model


def _available_providers():
    return [name for name in PROVIDERS if _provider_config(name)[0]]


def _safe_error(response):
    try:
        payload = response.json()
        error = payload.get("error", {})
        message = error.get("message") or error.get("status") or "provider_error" if isinstance(error, dict) else str(error)
    except Exception:
        message = response.text[:300]
    return f"HTTP {response.status_code}: {str(message).replace(chr(10), ' ')[:500]}"


def _openrouter_headers(key):
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/arturkim357-arch/universal-mcp-assistant",
        "X-Title": "Universal MCP Assistant",
    }


def _free_openrouter_models(key, refresh=False):
    """Fetch current catalog and retain models with exactly $0 input and output."""
    response = requests.get(
        OPENROUTER_MODELS_URL,
        headers=_openrouter_headers(key),
        timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(_safe_error(response))
    items = response.json().get("data") or []
    free = []
    for item in items:
        pricing = item.get("pricing") or {}
        try:
            is_zero = float(pricing.get("prompt", -1)) == 0 and float(pricing.get("completion", -1)) == 0
        except (TypeError, ValueError):
            is_zero = False
        if is_zero:
            free.append({
                "id": item.get("id"),
                "name": item.get("name") or item.get("id"),
                "context_length": item.get("context_length"),
                "description": (item.get("description") or "")[:240],
            })
    return [item for item in free if item["id"]]


def _assert_free_openrouter_model(model, key):
    if model == "openrouter/free":
        return
    if model.endswith(":free"):
        return
    free_ids = {item["id"] for item in _free_openrouter_models(key)}
    if model not in free_ids:
        raise ValueError(
            "Модель не подтверждена как бесплатная по текущему каталогу OpenRouter. "
            "Выберите openrouter/free или модель с тарифом $0."
        )


def _openai_request(name, prompt, system, model, max_tokens, temperature):
    config = PROVIDERS[name]
    key, configured_model = _provider_config(name)
    selected_model = model or configured_model
    if name == "openrouter":
        _assert_free_openrouter_model(selected_model, key)
    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    response = requests.post(
        config["url"], headers=_openrouter_headers(key) if name == "openrouter" else {
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"
        }, json=payload, timeout=TIMEOUT,
    )
    if response.status_code >= 400:
        raise RuntimeError(_safe_error(response))
    data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Провайдер вернул ответ без choices.")
    message = choices[0].get("message") or {}
    text = message.get("content", "")
    if isinstance(text, list):
        text = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in text)
    if not str(text).strip():
        raise RuntimeError("Провайдер вернул пустой текст.")
    return {"provider": name, "model": data.get("model") or selected_model, "text": str(text), "usage": data.get("usage") or {}}


def _gemini_request(prompt, system, model, max_tokens, temperature):
    key, configured_model = _provider_config("gemini")
    selected_model = model or configured_model
    url = PROVIDERS["gemini"]["url"].format(model=quote(selected_model, safe=""))
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
    }
    response = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=payload, timeout=TIMEOUT)
    if response.status_code >= 400:
        raise RuntimeError(_safe_error(response))
    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        feedback = data.get("promptFeedback") or {}
        raise RuntimeError("Gemini не вернул кандидатов: " + str(feedback.get("blockReason") or "пустой ответ"))
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    if not text.strip():
        raise RuntimeError("Gemini вернул пустой текст.")
    return {"provider": "gemini", "model": selected_model, "text": text, "usage": data.get("usageMetadata") or {}}


def _call_provider(name, prompt, system, model, max_tokens, temperature):
    if name not in PROVIDERS:
        raise ValueError("Допустимые провайдеры: openrouter, groq, gemini.")
    key, _ = _provider_config(name)
    if not key:
        raise RuntimeError(f"Не настроен {PROVIDERS[name]['key_env']} в переменных окружения сервера.")
    if name == "gemini":
        return _gemini_request(prompt, system, model, max_tokens, temperature)
    return _openai_request(name, prompt, system, model, max_tokens, temperature)


def register_model_router_tools(mcp):
    @mcp.tool()
    def model_router_status() -> str:
        """Показывает подключённые API и безопасный режим маршрутизации; ключи не раскрываются."""
        rows = []
        for name, config in PROVIDERS.items():
            key, model = _provider_config(name)
            rows.append({"provider": name, "configured": bool(key), "model": model if key else None, "key_variable": config["key_env"]})
        return json.dumps({
            "status": "ok",
            "configured_providers": [row["provider"] for row in rows if row["configured"]],
            "providers": rows,
            "default_policy": "zero-cost-first; OpenRouter openrouter/free; explicit OpenRouter models must be verified $0",
            "warning": "Бесплатные квоты ограничены и меняются. Для Groq/Gemini бесплатность зависит от тарифа аккаунта.",
        }, ensure_ascii=False, indent=2)

    @mcp.tool()
    def list_free_ai_models(limit: int = 60) -> str:
        """Возвращает актуальный список моделей OpenRouter с нулевой ценой входа и выхода."""
        key, _ = _provider_config("openrouter")
        if not key:
            return "Для каталога бесплатных моделей добавьте OPENROUTER_API_KEY в Render Environment."
        try:
            models = _free_openrouter_models(key)
            return json.dumps({"count": len(models), "models": models[:max(1, min(int(limit), 100))],
                               "note": "Список получен из текущего каталога OpenRouter; наличие модели не гарантирует её доступность в каждый момент."},
                              ensure_ascii=False, indent=2)
        except Exception as exc:
            return json.dumps({"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}"}, ensure_ascii=False)

    @mcp.tool()
    def ask_ai_model(
        prompt: str,
        provider: str = "auto",
        system_instruction: str = "Отвечай точно. Не выдумывай факты и прямо обозначай неопределённость.",
        model: str = "",
        max_output_tokens: int = 1200,
        temperature: float = 0.2,
    ) -> str:
        """Строгий бесплатный режим: auto использует только OpenRouter openrouter/free. Groq/Gemini доступны только при явном выборе provider; их бесплатные квоты зависят от тарифа аккаунта. Не передавайте персональные или конфиденциальные медицинские данные."""
        prompt = (prompt or "").strip()
        system_instruction = (system_instruction or "").strip()
        if not prompt:
            return "Введите текст запроса."
        if len(prompt) > MAX_PROMPT_CHARS:
            return f"Запрос слишком длинный: максимум {MAX_PROMPT_CHARS} символов."
        if len(system_instruction) > MAX_SYSTEM_CHARS:
            return f"Системная инструкция слишком длинная: максимум {MAX_SYSTEM_CHARS} символов."
        try:
            token_limit = max(64, min(int(max_output_tokens), MAX_OUTPUT_TOKENS))
            temp = max(0.0, min(float(temperature), 1.0))
            if provider == "auto":
                # Strict zero-spend mode: only OpenRouter's $0 router is eligible.
                candidates = ["openrouter"] if _provider_config("openrouter")[0] else []
                if not candidates:
                    return "Для автоматического режима без риска платного вызова добавьте OPENROUTER_API_KEY в Render Environment."
            elif provider in PROVIDERS:
                candidates = [provider]
            else:
                return "Допустимые provider: auto, openrouter, groq, gemini."
            errors = []
            for name in candidates:
                started = time.monotonic()
                try:
                    selected = model.strip() or None
                    if name == "openrouter" and not selected:
                        selected = "openrouter/free"
                    result = _call_provider(name, prompt, system_instruction, selected, token_limit, temp)
                    result["latency_seconds"] = round(time.monotonic() - started, 2)
                    result["cost_policy"] = "OpenRouter model verified $0; other provider free-tier quota applies" if name == "openrouter" else "Provider free-tier terms and quota apply"
                    return json.dumps(result, ensure_ascii=False, indent=2)
                except Exception as exc:
                    errors.append(f"{name}: {type(exc).__name__}: {str(exc)[:400]}")
                    if provider != "auto":
                        break
            return json.dumps({"status": "all_providers_failed" if provider == "auto" else "provider_failed", "errors": errors,
                               "note": "Автоматический режим не переключается на платную модель. Проверьте ключи, квоты и доступность бесплатной модели."},
                              ensure_ascii=False, indent=2)
        except Exception as exc:
            return f"Некорректные параметры запроса: {type(exc).__name__}: {str(exc)[:300]}"

    @mcp.tool()
    def compare_ai_models(prompt: str, models: str = "", providers: str = "openrouter,groq",
                          system_instruction: str = "Отвечай точно. Не выдумывай факты и обозначай неопределённость.",
                          max_output_tokens: int = 900) -> str:
        """Сравнивает до трёх моделей. Для OpenRouter принимает только модели с подтверждённой нулевой ценой; каждый вызов расходует квоту."""
        prompt = (prompt or "").strip()
        if not prompt:
            return "Введите текст запроса."
        if len(prompt) > MAX_PROMPT_CHARS:
            return f"Запрос слишком длинный: максимум {MAX_PROMPT_CHARS} символов."
        results = []
        if models.strip():
            key, _ = _provider_config("openrouter")
            if not key:
                return "Для сравнения конкретных моделей нужен OPENROUTER_API_KEY."
            selected_models = list(dict.fromkeys(x.strip() for x in models.split(",") if x.strip()))
            if not 2 <= len(selected_models) <= 3:
                return "Укажите две или три модели через запятую."
            for selected_model in selected_models:
                try:
                    result = _call_provider("openrouter", prompt, system_instruction[:MAX_SYSTEM_CHARS],
                                            selected_model, max(64, min(int(max_output_tokens), MAX_OUTPUT_TOKENS)), 0.2)
                    results.append({"status": "ok", **result})
                except Exception as exc:
                    results.append({"status": "error", "model": selected_model, "error": f"{type(exc).__name__}: {str(exc)[:400]}"})
        else:
            selected = list(dict.fromkeys(x.strip().lower() for x in (providers or "").split(",") if x.strip()))
            if not 2 <= len(selected) <= 3 or any(x not in PROVIDERS for x in selected):
                return "Укажите два или три провайдера: openrouter, groq, gemini; либо передайте 2–3 бесплатные модели в models."

            def query_provider(name):
                try:
                    result = _call_provider(name, prompt, system_instruction[:MAX_SYSTEM_CHARS], None,
                                            max(64, min(int(max_output_tokens), MAX_OUTPUT_TOKENS)), 0.2)
                    return {"status": "ok", **result}
                except Exception as exc:
                    return {"status": "error", "provider": name, "error": f"{type(exc).__name__}: {str(exc)[:400]}"}

            results = list(_COMPARE_POOL.map(query_provider, selected))
        return json.dumps({"results": results, "cost_policy": "OpenRouter models are checked for $0 pricing; external provider free-tier limits apply."},
                          ensure_ascii=False, indent=2)
