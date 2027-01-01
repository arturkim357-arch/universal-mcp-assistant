"""Persistent, feedback-driven learning memory for the Alice MCP assistant.

Memory is stored on a dedicated Git branch so feedback updates do not trigger
Render deployments of the main branch. Requires GITHUB_TOKEN with Contents
read/write access and GITHUB_REPOSITORY (owner/name).
"""
import base64
import json
import os
from datetime import datetime, timezone
from urllib.parse import quote

import requests

API = "https://api.github.com"
MEMORY_BRANCH = "learning-memory"
MEMORY_PATH = "learning/knowledge.json"
MAX_ENTRIES = 150
MAX_FIELD = 3000


def _config():
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "arturkim357-arch/universal-mcp-assistant").strip()
    if not token:
        raise RuntimeError("Не настроен GITHUB_TOKEN в Render Environment. Нужен GitHub token с Contents: Read and write.")
    if "/" not in repo:
        raise RuntimeError("GITHUB_REPOSITORY должен иметь формат owner/repository.")
    return token, repo


def _headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _request(method, url, token, **kwargs):
    response = requests.request(method, url, headers=_headers(token), timeout=20, **kwargs)
    if response.status_code >= 400:
        try:
            detail = response.json().get("message", response.text[:300])
        except Exception:
            detail = response.text[:300]
        raise RuntimeError(f"GitHub API HTTP {response.status_code}: {detail}")
    return response.json() if response.content else {}


def _ensure_branch(token, repo):
    ref_url = f"{API}/repos/{repo}/git/ref/heads/{MEMORY_BRANCH}"
    check = requests.get(ref_url, headers=_headers(token), timeout=20)
    if check.status_code == 200:
        return
    if check.status_code != 404:
        raise RuntimeError(f"Не удалось проверить ветку памяти: HTTP {check.status_code}")
    main = _request("GET", f"{API}/repos/{repo}/git/ref/heads/main", token)
    _request("POST", f"{API}/repos/{repo}/git/refs", token,
             json={"ref": f"refs/heads/{MEMORY_BRANCH}", "sha": main["object"]["sha"]})


def _read_memory(token, repo):
    url = f"{API}/repos/{repo}/contents/{quote(MEMORY_PATH, safe='/')}?ref={MEMORY_BRANCH}"
    response = requests.get(url, headers=_headers(token), timeout=20)
    if response.status_code == 404:
        _ensure_branch(token, repo)
        return {"version": 1, "updated_at": None, "preferences": [], "lessons": []}, None
    if response.status_code >= 400:
        raise RuntimeError(f"Не удалось прочитать память: HTTP {response.status_code}")
    item = response.json()
    raw = base64.b64decode(item["content"]).decode("utf-8")
    return json.loads(raw), item["sha"]


def _write_memory(token, repo, memory, sha):
    url = f"{API}/repos/{repo}/contents/{quote(MEMORY_PATH, safe='/')}"
    body = json.dumps(memory, ensure_ascii=False, indent=2).encode("utf-8")
    payload = {
        "message": "Update Alice learning memory",
        "content": base64.b64encode(body).decode("ascii"),
        "branch": MEMORY_BRANCH,
    }
    if sha:
        payload["sha"] = sha
    _request("PUT", url, token, json=payload)


def register_learning_tools(mcp):
    @mcp.tool()
    def get_learning_profile() -> str:
        """Показывает накопленные предпочтения и уроки Алисы по общим задачам, дизайну и менеджменту."""
        try:
            token, repo = _config()
            memory, _ = _read_memory(token, repo)
            return json.dumps(memory, ensure_ascii=False, indent=2)
        except Exception as exc:
            return f"Не удалось получить профиль обучения: {type(exc).__name__}: {exc}"

    @mcp.tool()
    def record_learning_feedback(
        domain: str,
        context: str,
        feedback: str,
        successful_result: str = "",
    ) -> str:
        """Сохраняет подтверждённую обратную связь пользователя для будущих задач.
        domain: design, management или general. Записывай только конкретные замечания,
        предпочтения и проверенные удачные решения; не выдумывай пользовательскую оценку.
        """
        domain = (domain or "").strip().lower()
        if domain not in ("design", "management", "general"):
            return "domain должен быть design, management или general."
        context = (context or "").strip()[:MAX_FIELD]
        feedback = (feedback or "").strip()[:MAX_FIELD]
        successful_result = (successful_result or "").strip()[:MAX_FIELD]
        if not context or not feedback:
            return "Нужны context и feedback: укажи задачу и конкретное замечание."
        try:
            token, repo = _config()
            memory, sha = _read_memory(token, repo)
            memory.setdefault("lessons", []).append({
                "domain": domain,
                "context": context,
                "feedback": feedback,
                "successful_result": successful_result,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
            memory["lessons"] = memory["lessons"][-MAX_ENTRIES:]
            memory["updated_at"] = datetime.now(timezone.utc).isoformat()
            _write_memory(token, repo, memory, sha)
            return "Обратная связь сохранена в постоянной памяти. Она будет доступна в следующих сессиях."
        except Exception as exc:
            return f"Не удалось сохранить обратную связь: {type(exc).__name__}: {exc}"

    @mcp.tool()
    def save_working_preference(domain: str, preference: str) -> str:
        """Сохраняет явно указанное пользователем устойчивое предпочтение по дизайну или менеджменту."""
        domain = (domain or "").strip().lower()
        preference = (preference or "").strip()[:MAX_FIELD]
        if domain not in ("design", "management", "general"):
            return "domain должен быть design, management или general."
        if not preference:
            return "Укажите конкретное предпочтение."
        try:
            token, repo = _config()
            memory, sha = _read_memory(token, repo)
            prefs = memory.setdefault("preferences", [])
            entry = {"domain": domain, "preference": preference,
                     "updated_at": datetime.now(timezone.utc).isoformat()}
            # Replace an identical preference rather than accumulating duplicates.
            prefs = [p for p in prefs if not (
                p.get("domain") == domain and p.get("preference", "").lower() == preference.lower()
            )]
            prefs.append(entry)
            memory["preferences"] = prefs[-MAX_ENTRIES:]
            memory["updated_at"] = datetime.now(timezone.utc).isoformat()
            _write_memory(token, repo, memory, sha)
            return "Предпочтение сохранено в постоянной памяти."
        except Exception as exc:
            return f"Не удалось сохранить предпочтение: {type(exc).__name__}: {exc}"
