"""Private iPhone SMS draft bridge using Upstash Redis and Web Push.

The server creates drafts only. iOS Shortcuts / Messages still requires the
user to review the recipient and text and tap Send.
"""
import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from datetime import datetime, timezone

import requests
from starlette.responses import JSONResponse, PlainTextResponse

DRAFT_TTL_SECONDS = 600
PAIR_TTL_SECONDS = 300
PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def _config():
    values = {
        "url": os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/"),
        "token": os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip(),
        "vapid_public": os.environ.get("VAPID_PUBLIC_KEY", "").strip(),
        "vapid_private": os.environ.get("VAPID_PRIVATE_KEY", "").strip(),
        "vapid_subject": os.environ.get("VAPID_SUBJECT", "").strip(),
        "base_url": os.environ.get(
            "PUBLIC_BASE_URL", "https://universal-mcp-assistant.onrender.com"
        ).strip().rstrip("/"),
    }
    missing = [key for key, value in values.items() if not value]
    if missing:
        raise RuntimeError("SMS Bridge не настроен: проверьте переменные окружения Render.")
    return values


def _redis(*command):
    cfg = _config()
    response = requests.post(
        cfg["url"],
        headers={"Authorization": f"Bearer {cfg['token']}"},
        json=list(command),
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError("Redis вернул ошибку.")
    return payload.get("result")


def _send_push(subscription, payload):
    from pywebpush import WebPushException, webpush

    cfg = _config()
    try:
        webpush(
            subscription_info=subscription,
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=cfg["vapid_private"],
            vapid_claims={"sub": cfg["vapid_subject"]},
        )
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (404, 410):
            _redis("DEL", "sms:device")
            raise RuntimeError("Устройство отвязано: push-подписка больше не действует.")
        raise RuntimeError("Не удалось отправить push-уведомление.") from exc


def register_sms_bridge(mcp):
    @mcp.tool()
    def sms_create_pairing_code() -> str:
        """Создаёт одноразовый код на 5 минут для привязки одного iPhone к SMS Bridge."""
        try:
            code = f"{secrets.randbelow(100_000_000):08d}"
            _redis("SET", f"sms:pair:{code}", "1", "EX", PAIR_TTL_SECONDS)
            return (
                f"Код привязки iPhone: {code}. Срок действия — 5 минут. "
                "Введите его только в официальной странице SMS Bridge на своём iPhone."
            )
        except Exception:
            return "Не удалось создать код привязки. Проверьте настройки Redis в Render."

    @mcp.tool()
    def sms_unpair_device() -> str:
        """Отвязывает зарегистрированный iPhone от SMS Bridge по явному запросу пользователя."""
        try:
            _redis("DEL", "sms:device")
            return "iPhone отвязан от SMS Bridge."
        except Exception:
            return "Не удалось отвязать iPhone."

    @mcp.tool()
    def create_sms_draft(phone_number: str, message: str) -> str:
        """Создаёт черновик SMS и уведомляет привязанный iPhone. Не отправляет SMS."""
        phone = (phone_number or "").strip()
        body = (message or "").strip()
        if not PHONE_RE.fullmatch(phone):
            return "Номер должен быть в международном формате E.164, например +79991234567."
        if not body:
            return "Текст SMS не может быть пустым."
        if len(body) > 1600:
            return "Текст слишком длинный: максимум 1600 символов."
        try:
            raw_subscription = _redis("GET", "sms:device")
            if not raw_subscription:
                return "iPhone ещё не привязан. Сначала выполните sms_create_pairing_code и привяжите устройство."
            subscription = json.loads(raw_subscription)
            draft_id = secrets.token_urlsafe(18)
            access_token = secrets.token_urlsafe(32)
            record = {
                "phone": phone,
                "message": body,
                "token_hash": hashlib.sha256(access_token.encode()).hexdigest(),
                "status": "pending",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            _redis("SET", f"sms:draft:{draft_id}", json.dumps(record, ensure_ascii=False), "EX", DRAFT_TTL_SECONDS)
            cfg = _config()
            _send_push(subscription, {
                "title": "Готово SMS-сообщение",
                "body": "Откройте приложение, чтобы проверить черновик.",
                "url": f"{cfg['base_url']}/sms/app#draft={draft_id}&token={access_token}",
            })
            return (
                "Черновик SMS создан, уведомление отправлено на привязанный iPhone. "
                "Сообщение ещё НЕ отправлено. Проверьте номер и текст на iPhone и нажмите «Отправить» в Messages."
            )
        except Exception:
            return "Не удалось создать или передать черновик SMS. Проверьте привязку iPhone и настройки сервера."

    @mcp.custom_route("/sms/api/pair", methods=["POST"])
    async def sms_pair(request):
        try:
            data = await request.json()
            code = str(data.get("code", "")).strip()
            subscription = data.get("subscription")
            if not re.fullmatch(r"\d{8}", code) or not isinstance(subscription, dict):
                return JSONResponse({"ok": False, "error": "Некорректный код или подписка."}, status_code=400)
            endpoint = subscription.get("endpoint", "")
            keys = subscription.get("keys", {})
            if not isinstance(endpoint, str) or not endpoint.startswith("https://") or not isinstance(keys, dict) or not keys.get("p256dh") or not keys.get("auth"):
                return JSONResponse({"ok": False, "error": "Некорректная push-подписка."}, status_code=400)
            if _redis("GET", "sms:device"):
                return JSONResponse({"ok": False, "error": "Устройство уже привязано. Сначала отвяжите его через Алису."}, status_code=409)
            attempts = int(_redis("INCR", "sms:pair:attempts") or 0)
            if attempts == 1:
                _redis("EXPIRE", "sms:pair:attempts", PAIR_TTL_SECONDS)
            if attempts > 10:
                return JSONResponse({"ok": False, "error": "Слишком много попыток. Повторите позже."}, status_code=429)
            key = f"sms:pair:{code}"
            if not _redis("GETDEL", key):
                return JSONResponse({"ok": False, "error": "Код недействителен или истёк."}, status_code=403)
            _redis("SET", "sms:device", json.dumps(subscription))
            return JSONResponse({"ok": True})
        except Exception:
            return JSONResponse({"ok": False, "error": "Не удалось выполнить привязку."}, status_code=500)

    @mcp.custom_route("/sms/api/draft/{draft_id}", methods=["GET"])
    async def sms_get_draft(request):
        try:
            draft_id = request.path_params.get("draft_id", "")
            token = request.headers.get("Authorization", "")
            if not token.startswith("Bearer "):
                return JSONResponse({"ok": False}, status_code=401)
            record_raw = _redis("GET", f"sms:draft:{draft_id}")
            if not record_raw:
                return JSONResponse({"ok": False, "error": "Черновик истёк или не найден."}, status_code=404)
            record = json.loads(record_raw)
            supplied_hash = hashlib.sha256(token[7:].encode()).hexdigest()
            if not secrets.compare_digest(supplied_hash, record.get("token_hash", "")):
                return JSONResponse({"ok": False}, status_code=403)
            return JSONResponse({
                "ok": True,
                "phone": record["phone"],
                "message": record["message"],
                "status": record["status"],
            })
        except Exception:
            return JSONResponse({"ok": False, "error": "Не удалось получить черновик."}, status_code=500)

    @mcp.custom_route("/sms/api/draft/{draft_id}/status", methods=["POST"])
    async def sms_update_draft_status(request):
        try:
            draft_id = request.path_params.get("draft_id", "")
            token = request.headers.get("Authorization", "")
            if not token.startswith("Bearer "):
                return JSONResponse({"ok": False}, status_code=401)
            key = f"sms:draft:{draft_id}"
            record_raw = _redis("GET", key)
            if not record_raw:
                return JSONResponse({"ok": False, "error": "Черновик истёк или не найден."}, status_code=404)
            record = json.loads(record_raw)
            supplied_hash = hashlib.sha256(token[7:].encode()).hexdigest()
            if not secrets.compare_digest(supplied_hash, record.get("token_hash", "")):
                return JSONResponse({"ok": False}, status_code=403)
            data = await request.json()
            status = data.get("status")
            if status not in ("cancelled", "user_confirmed_sent"):
                return JSONResponse({"ok": False, "error": "Недопустимый статус."}, status_code=400)
            record["status"] = status
            _redis("SET", key, json.dumps(record, ensure_ascii=False), "EX", 60)
            return JSONResponse({"ok": True, "status": status})
        except Exception:
            return JSONResponse({"ok": False, "error": "Не удалось обновить статус."}, status_code=500)

    @mcp.custom_route("/sms/api/config", methods=["GET"])
    async def sms_public_config(request):
        try:
            cfg = _config()
            return JSONResponse({"publicKey": cfg["vapid_public"]})
        except Exception:
            return JSONResponse({"error": "SMS Bridge не настроен."}, status_code=503)

    @mcp.custom_route("/sms/app", methods=["GET"])
    async def sms_app(request):
        from starlette.responses import FileResponse
        path = Path(__file__).parent / "static" / "sms" / "index.html"
        return FileResponse(str(path), media_type="text/html; charset=utf-8")

    @mcp.custom_route("/sms/sw.js", methods=["GET"])
    async def sms_service_worker(request):
        from starlette.responses import FileResponse
        path = Path(__file__).parent / "static" / "sms" / "sw.js"
        return FileResponse(str(path), media_type="application/javascript")

    @mcp.custom_route("/sms/manifest.webmanifest", methods=["GET"])
    async def sms_manifest(request):
        from starlette.responses import FileResponse
        path = Path(__file__).parent / "static" / "sms" / "manifest.webmanifest"
        return FileResponse(str(path), media_type="application/manifest+json")


    @mcp.custom_route("/sms/shortcut", methods=["GET"])
    async def sms_download_shortcut(request):
        """Build and sign the ready-to-import iPhone Shortcut; contains no user data."""
        import base64
        import hashlib
        import plistlib
        import uuid
        from urllib.parse import quote
        from starlette.responses import Response

        shortcut_name = "Алиса — отправка сообщений"

        def new_uuid():
            return str(uuid.uuid4()).upper()

        def output_ref(action_uuid, output_name):
            return {
                "Value": {
                    "OutputUUID": action_uuid,
                    "Type": "ActionOutput",
                    "OutputName": output_name,
                },
                "WFSerializationType": "WFTextTokenAttachment",
            }

        def shortcut_input_ref():
            return {
                "Value": {"Type": "ExtensionInput"},
                "WFSerializationType": "WFTextTokenAttachment",
            }

        def text_output_ref(action_uuid, output_name):
            return {
                "Value": {
                    "attachmentsByRange": {
                        "{0, 1}": {
                            "OutputUUID": action_uuid,
                            "Type": "ActionOutput",
                            "OutputName": output_name,
                        }
                    },
                    "string": "\ufffc",
                },
                "WFSerializationType": "WFTextTokenString",
            }

        def make_action(identifier, parameters):
            return {
                "WFWorkflowActionIdentifier": identifier,
                "WFWorkflowActionParameters": parameters,
            }

        dictionary_id = new_uuid()
        phone_text_id = new_uuid()
        phone_numbers_id = new_uuid()
        message_text_id = new_uuid()
        send_message_id = new_uuid()

        workflow = {
            "WFWorkflowActions": [
                make_action("is.workflow.actions.detect.dictionary", {
                    "WFInput": shortcut_input_ref(),
                    "UUID": dictionary_id,
                }),
                make_action("is.workflow.actions.getvalueforkey", {
                    "WFDictionaryKey": "phone",
                    "WFInput": output_ref(dictionary_id, "Dictionary"),
                    "UUID": phone_text_id,
                }),
                make_action("is.workflow.actions.detect.phonenumber", {
                    "WFInput": output_ref(phone_text_id, "Dictionary Value"),
                    "UUID": phone_numbers_id,
                }),
                make_action("is.workflow.actions.getvalueforkey", {
                    "WFDictionaryKey": "message",
                    "WFInput": output_ref(dictionary_id, "Dictionary"),
                    "UUID": message_text_id,
                }),
                make_action("is.workflow.actions.sendmessage", {
                    "IntentAppDefinition": {
                        "BundleIdentifier": "com.apple.MobileSMS",
                        "IntentClassName": "INSendMessageIntent",
                        "Name": "Messages",
                        "TeamIdentifier": "0000000000",
                    },
                    "IntentAppIdentifier": "com.apple.MobileSMS",
                    "ShowWhenRun": True,
                    "WFSendMessageActionRecipients": output_ref(phone_numbers_id, "Phone Numbers"),
                    "WFSendMessageContent": text_output_ref(message_text_id, "Dictionary Value"),
                    "UUID": send_message_id,
                }),
            ],
            "WFWorkflowClientRelease": "2.0",
            "WFWorkflowClientVersion": "700",
            "WFWorkflowHasOutputFallback": False,
            "WFWorkflowHasShortcutInputVariables": True,
            "WFWorkflowIcon": {
                "WFWorkflowIconGlyphNumber": 59511,
                "WFWorkflowIconImageData": b"",
                "WFWorkflowIconStartColor": 431817727,
            },
            "WFWorkflowImportQuestions": [],
            "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
            "WFWorkflowName": shortcut_name,
            "WFWorkflowTypes": ["NCWidget", "WatchKit"],
        }

        stage = "serialize_workflow"
        try:
            unsigned = plistlib.dumps(workflow, fmt=plistlib.FMT_XML, sort_keys=False)
            stage = "contact_signing_service"
            signed_bytes = None
            signed_file = {}
            shortcuty_error = None

            # Primary signer: Shortcuty. Some hosting IPs are challenged by Cloudflare.
            signing = requests.post(
                "https://sign.shortcuty.app/api/v1/sign?response=json",
                files={
                    "file": (
                        shortcut_name + ".shortcut",
                        unsigned,
                        "application/octet-stream",
                    )
                },
                data={"mode": "anyone"},
                timeout=(10, 90),
            )
            if signing.status_code < 400:
                try:
                    stage = "parse_signing_response"
                    signed_payload = signing.json()
                    signed_file = signed_payload.get("file") or {}
                    encoded = signed_file.get("content_base64")
                    if signed_payload.get("success") and encoded:
                        stage = "decode_signed_file"
                        signed_bytes = base64.b64decode(encoded, validate=True)
                    else:
                        shortcuty_error = "Shortcuty не вернул подписанный файл."
                except Exception:
                    shortcuty_error = "Shortcuty вернул ответ неизвестного формата."
            else:
                shortcuty_error = f"Shortcuty HTTP {signing.status_code}"

            # Fallback signer: RoutineHub HubSign. It expects the XML plist in JSON
            # and RoutineHub Origin/Referer headers; response is the AEA1 file itself.
            if not signed_bytes or not signed_bytes.startswith(b"AEA1"):
                stage = "contact_hubsign"
                hubsign = requests.post(
                    "https://hubsign.routinehub.services/sign",
                    json={
                        "shortcutName": shortcut_name,
                        "shortcut": unsigned.decode("utf-8"),
                    },
                    headers={
                        "Content-Type": "application/json",
                        "User-Agent": "cherri/2.3.0 (SMS Bridge)",
                        "Origin": "https://routinehub.co",
                        "Referer": "https://routinehub.co/",
                    },
                    timeout=(10, 90),
                )
                if hubsign.status_code >= 400:
                    return JSONResponse(
                        {
                            "ok": False,
                            "stage": stage,
                            "shortcuty_error": shortcuty_error,
                            "upstream_status": hubsign.status_code,
                            "error": "Оба сервиса подписи отклонили запрос.",
                        },
                        status_code=502,
                    )
                signed_bytes = hubsign.content
                signed_file = {}

            if not signed_bytes or not signed_bytes.startswith(b"AEA1"):
                return JSONResponse(
                    {
                        "ok": False,
                        "stage": "validate_signed_file",
                        "shortcuty_error": shortcuty_error,
                        "error": "Сервис подписи вернул файл неверного формата.",
                    },
                    status_code=502,
                )

            expected_input_sha = signed_file.get("input_sha256")
            expected_signed_sha = signed_file.get("signed_sha256")
            actual_input_sha = hashlib.sha256(unsigned).hexdigest()
            actual_signed_sha = hashlib.sha256(signed_bytes).hexdigest()
            if expected_input_sha and expected_input_sha != actual_input_sha:
                return JSONResponse(
                    {"ok": False, "error": "Не совпала контрольная сумма исходной команды."},
                    status_code=502,
                )
            if expected_signed_sha and expected_signed_sha != actual_signed_sha:
                return JSONResponse(
                    {"ok": False, "error": "Не совпала контрольная сумма подписанной команды."},
                    status_code=502,
                )

            filename = quote(shortcut_name + ".shortcut")
            return Response(
                content=signed_bytes,
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
                    "Cache-Control": "no-store",
                    "X-Shortcut-Format": "AEA1",
                    "X-Shortcut-SHA256": actual_signed_sha,
                },
            )
        except requests.Timeout:
            return JSONResponse(
                {"ok": False, "error": "Сервис подписи не ответил вовремя. Повторите скачивание позже."},
                status_code=504,
            )
        except Exception as exc:
            return JSONResponse(
                {"ok": False, "stage": stage, "error_type": type(exc).__name__,
                 "error": "Сбой при создании или подписании команды iPhone."},
                status_code=502,
            )
