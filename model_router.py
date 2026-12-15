"""Free-tier multi-provider LLM router for the Universal MCP Assistant.

Provider credentials are read only from environment variables. Never commit API keys.
Supported providers:
- OpenRouter (OpenAI-compatible; use a model ID ending in :free or openrouter/free)
- Groq (OpenAI-compatible; account-specific free limits)
- Google Gemini API (native generateContent endpoint; only models available on the account's free tier)
"""
import json
import os
import time
from urllib.parse import quote

import requests

TIMEOUT = 90
MAX_PROMPT_CHARS = 30000
MAX_SYSTEM_CHARS = 8000
MAX_OUTPUT_TOKENS = 4096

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
        "default_model": "gemini-3.5-flash-lite",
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
    """Return a short provider error without exposing headers or credentials."""
    try:
        payload = response.json()
        error = payload.get("error", {})
        if isinstance(error, dict):
            message = error.get("message") or error.get("status") or "provider_error"
        else:
            message = str(error)
    except Exception:
        message = response.text[:300]
    message = str(message).replace("\n", " ").replace("\r", " ")
    return f"HTTP {response.status_code}: {message[:500]}"


def _openai_request(name, prompt, system, model, max_tokens, temperature):
    config = PROVIDERS[name]
    key, configured_model = _provider_config(name)
    selected_model = model or configured_model
    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if name == "openrouter":
        headers["HTTP-Referer"] = "https://github.com/arturkim357-arch/universal-mcp-assistant"
        headers["X-Title"] = "Universal MCP Assistant"
    response = requests.post(
        config["url"], headers=headers, json=payload, timeout=TIMEOUT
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
        text = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in text
        )
    if not str(text).strip():
        raise RuntimeError("Провайдер вернул пустой текст.")
    usage = data.get("usage") or {}
    return {
        "provider": name,
        "model": data.get("model") or selected_model,
        "text": str(text),
        "usage": usage,
    }


def _gemini_request(prompt, system, model, max_tokens, temperature):
    key, configured_model = _provider_config("gemini")
    selected_model = model or configured_model
    url = PROVIDERS["gemini"]["url"].format(model=quote(selected_model, safe=""))
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": temperature,
        },
    }
    response = requests.post(
        url,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json=payload,
        timeout=TIMEOUT,
    )
    if response.status_code >= 400:
        raise RuntimeError(_safe_error(response))
    data = response.json()
    candidates = data.get("candidates") or []
    if not candidates:
        feedback = data.get("promptFeedback") or {}
        raise RuntimeError(
            "Gemini не вернул кандидатов: "
            + str(feedback.get("blockReason") or "пустой ответ")
        )
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    if not text.strip():
        raise RuntimeError("Gemini вернул пустой текст.")
    return {
        "provider": "gemini",
        "model": selected_model,
        "text": text,
        "usage": data.get("usageMetadata") or {},
    }


def _call_provider(name, prompt, system, model, max_tokens, temperature):
    if name not in PROVIDERS:
        raise ValueError("Неизвестный провайдер. Допустимо: openrouter, groq, gemini.")
    key, _ = _provider_config(name)
    if not key:
        raise RuntimeError(
            f"Не настроен {PROVIDERS[name]['key_env']} в переменных окружения сервера."
        )
    if name == "gemini":
        return _gemini_request(prompt, system, model, max_tokens, temperature)
    return _openai_request(name, prompt, system, model, max_tokens, temperature)


def register_model_router_tools(mcp):
    @mcp.tool()
    def model_router_status() -> str:
        """Показывает настроенные бесплатные API-провайдеры и модели. Секретные ключи не выводятся."""
        rows = []
        for name, config in PROVIDERS.items():
            key, model = _provider_config(name)
            rows.append({
                "provider": name,
                "configured": bool(key),
                "model": model if key else None,
                "key_variable": config["key_env"],
            })
        return json.dumps({
            "status": "ok",
            "configured_providers": [row["provider"] for row in rows if row["configured"]],
            "providers": rows,
            "note": "Наличие ключа не гарантирует доступность модели или бесплатную квоту. Проверяйте лимиты в кабинете провайдера.",
        }, ensure_ascii=False, indent=2)

    @mcp.tool()
    def ask_ai_model(
        prompt: str,
        provider: str = "auto",
        system_instruction: str = "Отвечай точно. Не выдумывай факты и прямо обозначай неопределённость.",
        model: str = "",
        max_output_tokens: int = 1200,
        temperature: float = 0.2,
    ) -> str:
        """Отправляет запрос одной из подключённых моделей. provider=auto выбирает первый настроенный бесплатный провайдер; либо openrouter, groq, gemini. Не передавайте персональные или конфиденциальные медицинские данные."""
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
                candidates = _available_providers()
                if not candidates:
                    return (
                        "Не настроен ни один провайдер. Добавьте хотя бы один API-ключ "
                        "в Render Environment: OPENROUTER_API_KEY, GROQ_API_KEY или GEMINI_API_KEY."
                    )
            else:
                if provider not in PROVIDERS:
                    return "Допустимые provider: auto, openrouter, groq, gemini."
                candidates = [provider]
            errors = []
            for name in candidates:
                started = time.monotonic()
                try:
                    result = _call_provider(
                        name, prompt, system_instruction, model.strip() or None,
                        token_limit, temp,
                    )
                    result["latency_seconds"] = round(time.monotonic() - started, 2)
                    return json.dumps(result, ensure_ascii=False, indent=2)
                except Exception as exc:
                    errors.append(f"{name}: {type(exc).__name__}: {str(exc)[:400]}")
                    if provider != "auto":
                        break
            return json.dumps({
                "status": "all_providers_failed" if provider == "auto" else "provider_failed",
                "errors": errors,
                "note": "Проверьте API-ключ, модель и лимиты провайдера. Секретные ключи не включаются в ответ.",
            }, ensure_ascii=False, indent=2)
        except Exception as exc:
            return f"Некорректные параметры запроса: {type(exc).__name__}: {str(exc)[:300]}"

    @mcp.tool()
    def compare_ai_models(
        prompt: str,
        providers: str = "openrouter,groq",
        system_instruction: str = "Отвечай точно. Не выдумывай факты и обозначай неопределённость.",
        max_output_tokens: int = 900,
    ) -> str:
        """Сравнивает ответы двух или трёх подключённых моделей. providers — список через запятую: openrouter,groq,gemini. Каждый вызов расходует квоту провайдера."""
        prompt = (prompt or "").strip()
        if not prompt:
            return "Введите текст запроса."
        if len(prompt) > MAX_PROMPT_CHARS:
            return f"Запрос слишком длинный: максимум {MAX_PROMPT_CHARS} символов."
        selected = list(dict.fromkeys(
            item.strip().lower() for item in (providers or "").split(",") if item.strip()
        ))
        if not 2 <= len(selected) <= 3 or any(item not in PROVIDERS for item in selected):
            return "Укажите два или три провайдера из списка: openrouter, groq, gemini."
        results = []
        for name in selected:
            try:
                result = _call_provider(
                    name, prompt, system_instruction[:MAX_SYSTEM_CHARS], None,
                    max(64, min(int(max_output_tokens), MAX_OUTPUT_TOKENS)), 0.2,
                )
                results.append({"status": "ok", **result})
            except Exception as exc:
                results.append({
                    "status": "error",
                    "provider": name,
                    "error": f"{type(exc).__name__}: {str(exc)[:400]}",
                })
        return json.dumps({"results": results}, ensure_ascii=False, indent=2)
