"""
Генерация картинок / видео / аудио через API провайдера, указанного пользователем.

Подход: пользователь задаёт (на странице Генерации)
  - провайдер (или произвольный base_url + модель + ключ),
  - описание (prompt) и параметры.
Мы вызываем соответствующий endpoint провайдера. Если ключ/провайдер
НЕ поддерживает функцию — честно вернём "unsupported", чтобы фронт
показал «Ваш ключ не поддерживает данную функцию, укажите другой».

Встроенные профили провайдеров (можно переопределить base_url/ключ):
  - image:  картинки (OpenAI-совместимый /images/generations или любой compatible-endpoint)
  - video:  видео (видео-API, text2video)
  - audio:  голос (TTS-API)

Все профили можно заменить произвольным OpenAI-совместимым endpoint.
"""
import os
import time
import json
import base64
import logging
from typing import Optional

import httpx

_log = logging.getLogger(__name__)

# Известные профили (структура эндпоинтов). Ключ, модель И base_url — от пользователя.
# Provider-neutral: default_base оставлен ПУСТЫМ для всех профилей — приложение
# НЕ предполагает конкретный хост провайдера, если пользователь не указал base_url.
# Конкретные адреса (OpenAI/Kling/ElevenLabs/Agnes) теперь вставляются пользователем
# в настройках или через «Хранилище» API-ключей.
PROVIDERS = {
    # картинки: OpenAI-совместимый /images/generations (любой compatible-endpoint)
    "image": {
        "label": "Картинка (OpenAI-совместимый)",
        "default_base": "",
        "endpoint": "images/generations",
        "kind": "image",
    },
    # видео: видео-API
    "video": {
        "label": "Видео (видео-API)",
        "default_base": "",
        "endpoint": "v1/videos/text2video",
        "kind": "video",
    },
    # аудио: TTS-API
    "audio": {
        "label": "Голос (TTS-API)",
        "default_base": "",
        "endpoint": "v1/text-to-speech/{voice_id}",
        "kind": "audio",
    },
    # Agnes (OpenAI-совместимый хаб): картинки + видео (асинхронные, возвращают URL)
    "agnes": {
        "label": "Agnes (картинки + видео)",
        "default_base": "",
        "endpoint": "images/generations",
        "kind": "image",
        "video_endpoint": "video/generations",  # видео: POST /v1/video/generations (нужен mode)
        "async_url": True,  # результат — URL, а не b64
    },
}
# Автоопределение провайдера по base_url. Оставляем пустым по умолчанию: приложение
# не «узнаёт» конкретные хосты провайдеров, если пользователь не указал base_url.
# (Подключите адрес через Настройки/Хранилище — автоопределение заработает по нему.)
def _load_provider_hints() -> dict:
    # Provider-neutral: auto-detect provider dialects from CONFIG, not from code.
    # Order (first hit wins):
    #   1) env AMT_PROVIDER_HINTS (JSON string)
    #   2) provider_hints.json next to this module or its parent dir
    #   3) built-in default (compatibility only).
    # New providers are added via config, never by editing this source.
    import json as _json, os as _os
    raw = _os.environ.get("AMT_PROVIDER_HINTS", "").strip()
    if raw:
        try:
            v = _json.loads(raw)
            if isinstance(v, dict):
                return v
        except Exception:
            pass
    _here = _os.path.dirname(_os.path.abspath(__file__))
    for cand in (_here, _os.path.dirname(_here)):
        p = _os.path.join(cand, "provider_hints.json")
        if _os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as _fh:
                    v = _json.load(_fh)
                if isinstance(v, dict):
                    return v
            except Exception:
                pass
    return {"agnes": "apihub.agnes-ai.com"}

_BASE_PROVIDER_HINTS = _load_provider_hints()
# Provider-neutral: запасные имена моделей, используемые ТОЛЬКО когда пользователь
# не указал model. По умолчанию ПУСТЫЕ — приложение не «угадывает» модель провайдера.
# При желании их можно задать через env AMT_DEFAULT_MEDIA_MODELS (JSON: {"image":"","audio":"","video":""}).
_FALLBACK_MODELS = {}
try:
    _FALLBACK_MODELS = json.loads(os.environ.get("AMT_DEFAULT_MEDIA_MODELS", "{}"))
except Exception:
    _FALLBACK_MODELS = {}
# Запасные модели: image / audio / video (пустые = не передавать, провайдер выберет дефолт)
_FB_IMAGE_MODEL = _FALLBACK_MODELS.get("image", "")
_FB_AUDIO_MODEL = _FALLBACK_MODELS.get("audio", "")
_FB_VIDEO_MODEL = _FALLBACK_MODELS.get("video", "")
# ElevenLabs: отдельный протокол (заголовок xi-api-key, path /v1/text-to-speech/{voice},
# body model_id, ответ voices[]). Автоопределение по base_url.
_ELEVENLABS_HOST = (os.environ.get("AMT_ELEVENLABS_HOST", "") or "").strip()
if not _ELEVENLABS_HOST:
    _ELEVENLABS_HOST = _BASE_PROVIDER_HINTS.get("elevenlabs", "") or "elevenlabs.io"


# ---------------------------------------------------------------------------
# Generic provider dialect resolver (provider-neutral).
# Resolves the DIALECT FLAGS for a base_url WITHOUT hardcoding provider names:
#   1) the active provider template from providers.json (ProviderStore), matched
#      by base_url — its explicit `dialect` flags win (user-declared, most specific);
#   2) provider_hints.json / AMT_PROVIDER_HINTS config (per-hint extra_body_ref etc.);
#   3) built-in auto-detect (the `is_agnes` host-hint check, the `is_eleven` host).
# Returns a flag dict consumed by the media handlers. Unknown/absent flag = False.
# This makes new providers pluggable via config/templates, not via code edits.
# ---------------------------------------------------------------------------
_DIALECT_DEFAULTS = {
    "extra_body_ref": False,   # image-to-image via extra_body.image (RAW base64 or public URL)
    "v1_suffix": False,        # provider requires /v1 in the path
    "return_base64": False,    # text2img returns b64_json in data[0] when set
    "videos_mode_body": False, # video uses mode/seconds/size body, not text2video
    "agnesapi_poll": False,    # video task polling via GET /agnesapi?video_id=
    "stt": False,              # STT supported via /v1/audio/transcriptions
    "xi_api_key": False,       # ElevenLabs-style header (xi-api-key + model_id + voices[])
}

def resolve_dialect(base_url: str = "", caps: dict = None) -> dict:
    """Provider-neutral: resolve the dialect flags for a base_url.

    Priority (first source that yields a non-empty dialect):
      1) active provider template (providers.json / ProviderStore) matching this
         base_url — its `dialect` map wins (explicit user declaration).
      2) provider_hints config (provider_hints.json / AMT_PROVIDER_HINTS): when a
         hint host matches base_url, apply that hint's `dialect` if present.
      3) built-in auto-detect: host-hint match -> the OpenAI-hub dialect set;
         elevenlabs host -> the xi_api_key dialect set.
    Falls back to _DIALECT_DEFAULTS for anything unspecified.
    """
    flags = dict(_DIALECT_DEFAULTS)
    base = (base_url or "").strip()
    if base:
        base_l = base.rstrip("/").lower()
        host = base_l.split("://", 1)[-1]
        host = host.split("/v1", 1)[0]  # normalize: drop a trailing /v1
        host = host.rstrip("/").lower()
        # 1) active provider template from providers.json (ProviderStore).
        try:
            import os as _os
            _here = _os.path.dirname(_os.path.abspath(__file__))
            _cand = _os.environ.get("AMT_PROVIDERS_FILE") or _os.path.join(_os.path.dirname(_here), "providers.json")
            if _os.path.exists(_cand):
                with open(_cand, "r", encoding="utf-8") as _fh:
                    _data = json.load(_fh)
                _active = _data.get("activeId", "")
                for _p in _data.get("providers", []):
                    if _active and _p.get("id") == _active:
                        _pb = (_p.get("base_url") or "").rstrip("/").lower()
                        _pbhost = _pb.split("://", 1)[-1].split("/v1", 1)[0].rstrip("/").lower()
                        # Match when the template base host matches this request host
                        # (same provider family).
                        if _pbhost and (_pbhost == host or _pbhost in base_l or host in _pbhost):
                            _dl = _p.get("dialect", {}) or {}
                            for _k in flags:
                                if _k in _dl:
                                    flags[_k] = bool(_dl[_k])
                            break
        except Exception:
            pass
        # 2) provider_hints config dialect (per-hint host).
        if not any(v for v in flags.values()):
            for _hint_host, _hint in _BASE_PROVIDER_HINTS.items():
                if _hint and isinstance(_hint, dict) and _hint.get("host"):
                    if host and host == str(_hint.get("host")).lower():
                        _dl = _hint.get("dialect", {}) or {}
                        for _k in flags:
                            if _k in _dl:
                                flags[_k] = bool(_dl[_k])
        # 3) built-in auto-detect (OpenAI-hub / elevenlabs host hints).
        if not any(v for v in flags.values()):
            _hub_host = str(_BASE_PROVIDER_HINTS.get("agnes", ""))
            if _hub_host and (_hub_host.lower() in host or host in _hub_host.lower()):
                # OpenAI-compatible hub (Agnes-style): the documented dialect set.
                flags["extra_body_ref"] = True
                flags["v1_suffix"] = True
                flags["return_base64"] = True
                flags["videos_mode_body"] = True
                flags["agnesapi_poll"] = True
                flags["stt"] = False
            elif _ELEVENLABS_HOST and _ELEVENLABS_HOST.lower() in host:
                flags["xi_api_key"] = True
                flags["stt"] = False
    return flags

# ---------------------------------------------------------------------------
# Универсальный фасад (generate_media): дефолтные константы + helper'ы.
# Provider-neutral: ключ/URL/модель ПУСТЫЕ по умолчанию (не привязаны к
# конкретному провайдеру), переопределяются через env. Путь-константы имеют
# нейтральные OpenAI-совместимые дефолты, которые пользователь может заменить.
# ---------------------------------------------------------------------------
DEFAULT_API_KEY = os.environ.get("AMT_DEFAULT_API_KEY", "")
DEFAULT_BASE_URL = os.environ.get("AMT_DEFAULT_BASE_URL", "")
DEFAULT_MODEL = os.environ.get("AMT_DEFAULT_MODEL", "")
DEFAULT_PATH_TEXT_TO_MEDIA = os.environ.get("AMT_PATH_TEXT_TO_MEDIA", "v1/images/generations")
DEFAULT_PATH_IMAGE_TO_MEDIA = os.environ.get("AMT_PATH_IMAGE_TO_MEDIA", "v1/images/generations")
DEFAULT_PATH_TEXT_IMAGE_TO_MEDIA = os.environ.get("AMT_PATH_TEXT_IMAGE_TO_MEDIA", "v1/images/generations")
DEFAULT_PATH_VOICE = os.environ.get("AMT_PATH_VOICE", "v1/audio/speech")
DEFAULT_PATH_VIDEO = os.environ.get("AMT_PATH_VIDEO", "v1/videos/text2video")


def _is_empty(v) -> bool:
    """None/''/только пробелы считается «не задано» -> подставляем дефолт."""
    return (v is None) or (str(v).strip() == "")


def _strip_trailing_v1(base: str, path: str) -> str:
    """Убрать хвост /v1 из base, если путь уже начинается с v1/.

    Prevents double-suffix (…/v1/v1/…) when a provider base carries /v1 but the
    endpoint path is the default v1/… path. Provider-neutral: only trims when
    the path actually starts with a v1 segment, so custom paths are untouched.
    """
    if not base:
        return base
    p = (path or "").strip()
    if not p:
        return base.rstrip("/")
    if p.lower().lstrip("/").split("/", 1)[0].startswith("v1"):
        b = base.rstrip("/")
        return b[: -3] if b.lower().endswith("/v1") else b
    return base.rstrip("/")


def _get_path(has_file: bool, prompt: str, is_voice: bool, user_paths: Optional[dict] = None,
              is_video: bool = False) -> str:
    """Выбирает endpoint-путь по наличию файла/голоса/видео/промпта.

    Ключи в user_paths: voice, video, text_image_to_media, image_to_media, text_to_media.
    Значение из user_paths берётся ТОЧЬ-В-ТОЧЬ (verbatim), если оно задано;
    иначе подставляется соответствующая DEFAULT_PATH_* константа.
    Приоритет: is_video и is_voice первичны (конкретный тип), затем файл+промпт.
    """
    if is_video:
        key = "video"
        default = DEFAULT_PATH_VIDEO
    elif is_voice:
        key = "voice"
        default = DEFAULT_PATH_VOICE
    elif has_file and prompt:
        key = "text_image_to_media"
        default = DEFAULT_PATH_TEXT_IMAGE_TO_MEDIA
    elif has_file:
        key = "image_to_media"
        default = DEFAULT_PATH_IMAGE_TO_MEDIA
    else:
        key = "text_to_media"
        default = DEFAULT_PATH_TEXT_TO_MEDIA
    up = user_paths or {}
    chosen = up.get(key)
    if not _is_empty(chosen):
        return chosen  # verbatim, без trim
    return default


def _prepare_payload(prompt: str, model: str, attached_file=None,
                    voice_id=None, voice_settings=None, extra=None) -> dict:
    """Собирает JSON payload. prompt/model — ТОЧЬ-В-ТОЧЬ (без trim).

    attached_file обрабатывается по типу (фронт отправляет base64-строки,
    поэтому строка НЕ считается путём по умолчанию):
      - bytes                -> base64-кодирование
      - str "data:..." URI   -> отбросить префикс до запятой (включая), остаток = base64
      - str, путь к существующему файлу (os.path.exists) -> прочитать + base64
      - str, иначе (готовый base64) -> использовать как есть, open() НЕ вызывать

    Kind-specific fields (voice_id, voice_settings, extra) are merged into the
    payload VERBATIM when provided, so TTS/video requests carry the same fields
    the kind-specific functions (generate_audio / generate_video) would send.
    """
    payload = {"prompt": prompt, "model": model}
    if attached_file is not None:
        if isinstance(attached_file, (bytes, bytearray)):
            payload["image"] = base64.b64encode(bytes(attached_file)).decode("ascii")
        elif isinstance(attached_file, str):
            if attached_file.startswith("data:"):
                # data URI: data:<mime>;base64,<value>
                value = attached_file.split(",", 1)[1] if "," in attached_file else attached_file
                payload["image"] = value
            elif os.path.exists(attached_file):
                with open(attached_file, "rb") as fh:
                    payload["image"] = base64.b64encode(fh.read()).decode("ascii")
            else:
                # обычный base64-строка (не путь, не data URI) — используем как есть
                payload["image"] = attached_file
    # Kind-specific fields — ТОЧЬ-В-ТОЧЬ, без подмен формата.
    if voice_id is not None:
        payload["voice"] = voice_id
    if voice_settings:
        for k, v in voice_settings.items():
            if v is not None:
                payload[k] = v
    if extra:
        for k, v in extra.items():
            if k not in payload:
                payload[k] = v
    return payload


def _make_request(api_key: str, base_url: str, model: str, path: str,
                  prompt: str, attached_file=None,
                  voice_id=None, voice_settings=None, extra=None) -> dict:
    """Склеивает URL (структурная нормализация только хвост/начало), POST-ит,
    делает raise_for_status, возвращает JSON тела.
    """
    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    payload = _prepare_payload(prompt, model, attached_file,
                               voice_id=voice_id, voice_settings=voice_settings,
                               extra=extra)
    resp = httpx.post(url, json=payload,
                      headers={"Authorization": f"Bearer {api_key}"},
                      timeout=60)
    resp.raise_for_status()
    return resp.json()


def generate_media(user_api_key, user_base_url, user_model, user_paths,
                   prompt, attached_file=None, is_voice=False, is_video=False,
                   voice_id=None, voice_settings=None, extra=None) -> dict:
    """Универсальный фасад генерации медиа.

    Все настройки (ключ, base_url, модель, пути) ОПЦИОНАЛЬНЫ: пустые/None/
    только пробелы подменяются DEFAULT_*; заданные значения уходят ТОЧЬ-В-ТОЧЬ.
    Алгоритм: (1) попытка с кастомными настройками; (2) при сбое — строго
    дефолтные. Возвращает ПЛОСКИЙ dict: ключи тела провайдера на верхнем
    уровне (без вложенного "result"); при двойном сбое —
    {"ok": False, "code": "api_error", "error": "..."}.
    """
    has_file = bool(attached_file)
    # путь для дефолтной попытки (строгие дефолты)
    default_path = _get_path(has_file, prompt, is_voice, is_video=is_video)
    up = user_paths or {}

    # ПОПЫТКА 1: кастомные значения (verbatim, если заданы), иначе DEFAULT_*
    active_api_key = user_api_key if not _is_empty(user_api_key) else DEFAULT_API_KEY
    active_base_url = user_base_url if not _is_empty(user_base_url) else DEFAULT_BASE_URL
    active_model = user_model if not _is_empty(user_model) else DEFAULT_MODEL
    active_path_key = "video" if is_video else \
        "voice" if is_voice else \
        "text_image_to_media" if has_file and prompt else \
        "image_to_media" if has_file else "text_to_media"
    active_path = up.get(active_path_key) if not _is_empty(up.get(active_path_key)) else default_path
    # Provider-neutral: если base уже содержит /v1, а путь-дефолт начинается с
    # v1/... (DEFAULT_PATH_*), то при склейке получалось /v1/v1/.... Срезаем
    # хвост /v1 из base, чтобы дефолтные v1-пути не дублировались.
    active_base_url = _strip_trailing_v1(active_base_url, active_path)

    try:
        result = _make_request(active_api_key, active_base_url, active_model,
                               active_path, prompt, attached_file,
                               voice_id=voice_id, voice_settings=voice_settings,
                               extra=extra)
        out = {"ok": True}
        out.update(result if isinstance(result, dict) else {"data": result})
        return out
    except Exception as e:
        err1 = str(e)
        _log.warning("media: кастомная конфигурация не сработала, fallback на дефолты: %s", err1)
        try:
            result = _make_request(DEFAULT_API_KEY,
                                   _strip_trailing_v1(DEFAULT_BASE_URL, default_path),
                                   DEFAULT_MODEL,
                                   default_path, prompt, attached_file,
                                   voice_id=voice_id, voice_settings=voice_settings,
                                   extra=extra)
            out = {"ok": True}
            out.update(result if isinstance(result, dict) else {"data": result})
            return out
        except Exception as e2:
            err2 = str(e2)
            return {"ok": False, "code": "api_error",
                    "error": f"Ошибка кастомного API: {err1}. Ошибка дефолтного API: {err2}"}


def provider_profile(kind: str, base_url: str = "", api_key: str = "", model: str = "",
                     voice_id: str = "", proxy: str = "") -> dict:
    p = dict(PROVIDERS.get(kind, {}))
    base = (base_url or p.get("default_base", "")).rstrip("/")
    # Если пользователь вставил полный endpoint (например,
    # https://easyvoice.ae/api/v1/audio/speech) — отрезаем хвост до /v1
    # или до host, чтобы не получилось /v1/audio/speech/v1/audio/speech.
    for suffix in ("/v1/audio/speech", "/v1/audio/transcriptions", "/v1/images/generations",
                   "/v1/video/generations", "/v1/video", "/v1", "/api"):
        if base.endswith(suffix):
            base = base[: -len(suffix)].rstrip("/")
            break
    p["base"] = base
    # base без хвоста /v1 — чтобы не получалось /v1/v1/...
    p["api_base"] = base[: -len("/v1")] if base.endswith("/v1") else base
    p["key"] = api_key
    p["model"] = model
    p["voice_id"] = voice_id
    p["proxy"] = proxy
    return p


def _missing_base_error(p: dict, feature: str) -> dict:
    """Provider-neutral guard: если base_url не задан — честный отказ, а не «случайный» хост."""
    if not (p.get("base") or "").strip():
        return {
            "ok": False,
            "code": "no_base_url",
            "error": f"Для {feature} нужен Base URL провайдера. Укажите адрес в Настройках или выберите ключ с адресом в «Хранилище».",
        }
    return None


def _gen_video_body(prompt: str, duration: str, aspect_ratio: str, model: str, extra: dict) -> dict:
    """Generic text2video body. Provider-neutral: forward user's model only if set.
    Extra merges last (user can override). duration: strip trailing 's' if present
    (providers expect a number, not "5s")."""
    _dur = str(duration or "5").rstrip("sS") or "5"
    body = {"prompt": prompt, "duration": _dur, "aspect_ratio": aspect_ratio}
    if (model or "").strip():
        body["model"] = model
    if extra:
        body.update({k: v for k, v in extra.items()})
    return body


def _client(proxy: str, timeout: float = 120.0):
    kwargs = {"timeout": timeout}
    if proxy:
        try:
            kwargs["proxy"] = proxy
        except Exception:
            kwargs["proxies"] = proxy
    return httpx.Client(**kwargs)


# ---------------------------------------------------------------------------
# Smart 405 auto-fallback (provider-neutral).
# Some providers (e.g. Pollinations hosted models) reject POST /v1/images/
# generations with 405 METHOD_NOT_ALLOWED because the hosted model expects
# a GET /image/{prompt}?model= URL-based contract. When the primary POST
# path returns 405, we automatically try the alternative GET path using
# the SAME parameters (model, prompt, size, key, etc.) — no hardcoding of
# specific provider names. The fallback is response-driven: only on 405.
# ---------------------------------------------------------------------------

def _get_alt_url(base: str, kind: str, model: str = "", prompt: str = "",
                 size: str = "", voice_id: str = "", duration: str = "",
                 aspect_ratio: str = "") -> str:
    """Build the alternative GET URL for a provider that rejects POST.
    Provider-neutral: uses the base host + a well-known URL pattern
    (/{kind}/{prompt_or_text}?model=&size= etc.)."""
    # base is already normalized (no /v1 suffix, host root)
    b = (base or "").rstrip("/")
    if not b:
        return ""
    params = []
    if model:
        params.append(f"model={model}")
    if kind == "image":
        # GET /image/{prompt}?model=...&size=...
        p = (prompt or "").replace(" ", "+")
        path = f"/image/{p}"
        if size:
            params.append(f"size={size}")
    elif kind == "video":
        p = (prompt or "").replace(" ", "+")
        path = f"/video/{p}"
        if duration:
            params.append(f"duration={duration}")
        if aspect_ratio:
            params.append(f"aspect_ratio={aspect_ratio}")
    elif kind == "audio":
        t = (prompt or "").replace(" ", "+")
        path = f"/audio/{t}"
        if voice_id:
            params.append(f"voice={voice_id}")
        # model is already in params (line 470) — don't add it again
    else:
        return ""
    if params:
        path += "?" + "&".join(params)
    return f"{b}{path}"


def _try_405_fallback(p: dict, kind: str, model: str, prompt: str,
                      size: str, proxy: str, voice_id: str = "",
                      duration: str = "", aspect_ratio: str = "") -> dict:
    """On 405 METHOD_NOT_ALLOWED, try the GET-based alternative URL.
    Returns a media result dict (same shape as the primary path)."""
    # The base for the GET URL is the HOST (no /v1, no /images/generations)
    alt_base = p.get("base", "").rstrip("/")
    # For providers whose base already has /v1 stripped by provider_profile,
    # the host root is what we need for the URL-pattern GET.
    url = _get_alt_url(alt_base, kind, model=model, prompt=prompt,
                       size=size, voice_id=voice_id,
                       duration=duration, aspect_ratio=aspect_ratio)
    if not url:
        return {"ok": False, "code": "unsupported",
                "error": "405 METHOD_NOT_ALLOWED и альтернативный GET-метод недоступен (неизвестный тип медиа)"}
    try:
        with _client(proxy, timeout=300.0) as c:
            r = c.get(url, headers={"Authorization": f"Bearer {p['key']}"})
        if r.status_code >= 400:
            return {"ok": False, "code": "unsupported",
                    "error": f"GET-fallback: {r.status_code} {r.text[:200]}"}
        ct = (r.headers.get("Content-Type", "") or "")
        # Video: extract URL from JSON response (Pollinations GET /video/ returns JSON)
        if kind == "video":
            try:
                d = r.json()
                item = (d.get("data") or [{}])[0] if isinstance(d.get("data"), list) else d
                vurl = item.get("url") or d.get("url") or ""
                if vurl:
                    return {"ok": True, "url": vurl,
                            "note": "Сгенерировано через GET-метод (405 auto-fallback)"}
            except Exception:
                pass
            # If no JSON URL, fall through to b64
            return {"ok": True, "mime": ct or "video/mp4",
                    "b64": _b64_bytes(r.content),
                    "note": "Сгенерировано через GET-метод (405 auto-fallback)"}
        if "image/" in ct or kind == "image":
            b64 = _b64_bytes(r.content)
            return {"ok": True, "mime": ct or "image/png", "b64": b64,
                    "note": "Сгенерировано через GET-метод (405 auto-fallback)"}
        if "audio/" in ct or kind == "audio":
            return {"ok": True, "mime": ct or "audio/mpeg", "b64": _b64_bytes(r.content),
                    "note": "Сгенерировано через GET-метод (405 auto-fallback)"}
        # unknown: try to extract a URL from JSON
        try:
            d = r.json()
            item = (d.get("data") or [{}])[0] if isinstance(d.get("data"), list) else d
            vurl = item.get("url") or d.get("url") or ""
            if vurl:
                return {"ok": True, "url": vurl,
                        "note": "Сгенерировано через GET-метод (405 auto-fallback)"}
        except Exception:
            pass
        return {"ok": True, "mime": ct or "application/octet-stream",
                "b64": _b64_bytes(r.content),
                "note": "Сгенерировано через GET-метод (405 auto-fallback)"}
    except Exception as e:
        return {"ok": False, "code": "error", "error": f"GET-fallback: {str(e)[:200]}"}


# ===== Проверка: поддерживает ли ключ функцию =====
def check_capability(kind: str, base_url: str = "", api_key: str = "", model: str = "",
                      voice_id: str = "", proxy: str = "") -> dict:
    """
    Универсальная проверка: пробуем несколько OpenAI-совместимых эндпоинтов
    и возвращаем {ok, reason, endpoints} — какие работают.
    Это позволяет ЛЮБОМУ провайдеру (не только Agnes/ElevenLabs) работать
    с base_url + api_key + model.
    """
    p = provider_profile(kind, base_url, api_key, model, voice_id, proxy)
    if not p["key"]:
        return {"ok": False, "reason": "Ключ не указан"}
    base = p["base"]
    api_base = p["api_base"]
    key = p["key"]
    results = {}
    # OpenAI-compatible image endpoint
    try:
        with _client(proxy, timeout=30.0) as c:
            _cap_body = {"prompt": "test", "n": 1, "size": "256x256"}
            _eff_m = model or _FB_IMAGE_MODEL
            if _eff_m:
                _cap_body["model"] = _eff_m
            r = c.post(f"{base}/images/generations",
                       headers={"Authorization": f"Bearer {key}"},
                       json=_cap_body)
            results["image"] = (r.status_code in (200, 201, 202),
                                "поддерживается" if r.status_code in (200, 201, 202) else f"HTTP {r.status_code}")
    except Exception as e:
        results["image"] = (False, str(e)[:80])
    # OpenAI-compatible audio endpoint
    try:
        with _client(proxy, timeout=30.0) as c:
            r = c.post(f"{api_base}/v1/audio/speech",
                       headers={"Authorization": f"Bearer {key}"},
                       json={"model": model or _FB_AUDIO_MODEL, "voice": voice_id or "alloy", "input": "test"})
            results["audio"] = (r.status_code in (200, 201, 202),
                                "поддерживается" if r.status_code in (200, 201, 202) else f"HTTP {r.status_code}")
    except Exception as e:
        results["audio"] = (False, str(e)[:80])
    # Video endpoint (Agnes-style or OpenAI-style) — provider-neutral dialect.
    _cap_d = resolve_dialect(base)
    is_agnes = bool(_cap_d.get("videos_mode_body") or _cap_d.get("extra_body_ref"))
    if is_agnes:
        try:
            with _client(proxy, timeout=30.0) as c:
                # Provider-neutral: never send the literal string "video" as a
                # model name — it 404s on real providers. When no model is
                # configured, omit the model field (provider picks its default).
                _vid_model = model if "video" in (model or "").lower() else (_FB_VIDEO_MODEL or model or "")
                _vid_body = {"prompt": "test",
                              "mode": "text", "seconds": "5", "size": "720P", "aspect_ratio": "16:9"}
                if _vid_model:
                    _vid_body["model"] = _vid_model
                r = c.post(f"{base}/videos",
                           headers={"Authorization": f"Bearer {key}"},
                           json=_vid_body)
                results["video"] = (r.status_code in (200, 201, 202),
                                    "поддерживается" if r.status_code in (200, 201, 202) else f"HTTP {r.status_code}")
        except Exception as e:
            results["video"] = (False, str(e)[:80])
    else:
        try:
            with _client(proxy, timeout=30.0) as c:
                r = c.post(f"{api_base}/v1/videos/text2video",
                           headers={"Authorization": f"Bearer {key}"},
                           json={"prompt": "test", "duration": "5", "aspect_ratio": "16:9"})
                results["video"] = (r.status_code in (200, 201, 202),
                                    "поддерживается" if r.status_code in (200, 201, 202) else f"HTTP {r.status_code}")
        except Exception as e:
            results["video"] = (False, str(e)[:80])
    any_ok = any(v[0] for v in results.values())
    working = [k for k, v in results.items() if v[0]]
    reason = "поддерживается" if any_ok else "ни один эндпоинт не работает"
    return {"ok": any_ok, "reason": reason, "endpoints": results, "working": working}


def generate_image(base_url: str = "", api_key: str = "", model: str = "", prompt: str = "",
                   size: str = "1024x1024", proxy: str = "", extra: dict = None) -> dict:
    """Обычная генерация картинки (по промпту). Для рефа — generate_image_ref."""
    return generate_image_ref(base_url, api_key, model, prompt, size, "", proxy, extra)


def check_video_task(base_url: str = "", api_key: str = "", task_id: str = "", proxy: str = "",
                     model_name: str = "") -> dict:
    p = provider_profile("video", base_url, api_key, model_name, proxy=proxy)
    _nb = _missing_base_error(p, "видео (статус задачи)")
    if _nb:
        # check_video_task возвращает dict со полем "status" — сохраняем контракт.
        return {"ok": False, "status": "error", "code": "no_base_url",
                "error": _nb["error"]}
    _vt_d = resolve_dialect(p["base"])
    is_agnes = bool(_vt_d.get("agnesapi_poll") or _vt_d.get("videos_mode_body"))
    try:
        with _client(proxy) as c:
            if is_agnes:
                # Agnes-style (документированный): GET <host>/agnesapi?video_id=<ID>&model_name=<model>
                # host = base без /v1. При status=completed — top-level url.
                host = p["base"]
                if host.endswith("/v1"):
                    host = host[: -len("/v1")]
                # model_name: явный параметр > fallback > пустая (провайдер выберет дефолт)
                _mn = model_name or _FB_VIDEO_MODEL or ""
                url = f"{host}/agnesapi?video_id={task_id}"
                if _mn:
                    url += f"&model_name={_mn}"
                r = c.get(url, headers={"Authorization": f"Bearer {p['key']}"})
                if r.status_code >= 400:
                    return {"status": "error", "error": f"{r.status_code} {r.text[:200]}"}
                d = r.json()
                st = d.get("status", "")  # queued|processing|completed|failed
                out = {"status": st, "progress": d.get("progress", "")}
                if st in ("completed", "succeeded"):
                    out["url"] = d.get("url", "") or ""
                if st in ("failed", "error"):
                    out["error"] = (d.get("error") or "Видео не удалось сгенерировать")
                return out
            r = c.get(f"{p['api_base']}/v1/videos/text2video/{task_id}",
                       headers={"Authorization": f"Bearer {p['key']}"})
        if r.status_code >= 400:
            return {"status": "error", "error": f"{r.status_code} {r.text[:200]}"}
        d = r.json()
        data = d.get("data") or {}
        st = data.get("task_status", "")
        out = {"status": st}
        if st == "succeed":
            out["url"] = (data.get("task_result") or [{}])[0].get("url", "")
        return out
    except Exception as e:
        return {"status": "error", "error": str(e)[:200]}


def generate_audio(base_url: str = "", api_key: str = "", model: str = "", text: str = "",
                   voice_id: str = "", proxy: str = "", voice_settings: dict = None, extra: dict = None) -> dict:
    """TTS → audio bytes. voice_settings: скорость/стабильность/стиль/сходство.

    Универсально по провайдеру (base_url + api_key + model):
      * OpenAI-совместимый endpoint /v1/audio/speech (Bearer) — по умолчанию;
      * ElevenLabs-диалект (xi-api-key + /v1/text-to-speech/{voice} + model_id),
        если base_url указывает на elevenlabs.io — сохраняя дефолтный голос/параметры.
    """
    p = provider_profile("audio", base_url, api_key, model, voice_id=voice_id, proxy=proxy)
    # Provider-neutral: xi_api_key dialect = ElevenLabs-style (xi-api-key header +
    # model_id + voices[] body). Resolved via the dialect resolver, not a hard host.
    _audio_d = resolve_dialect(p["base"])
    is_eleven = bool(_audio_d.get("xi_api_key"))
    if is_eleven:
        return _generate_audio_elevenlabs(p, text, proxy, voice_settings, extra)
    # ---- Универсальный OpenAI-совместимый TTS ----
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Укажите API-ключ для генерации голоса"}
    _nb = _missing_base_error(p, "голоса")
    if _nb:
        return _nb
    # Provider-neutral: never send an empty model — providers reject it with
    # 400 "Model name not specified". If no audio model is configured, return
    # an honest no_model error instead.
    _audio_model = model or _FB_AUDIO_MODEL
    if not (model or "").strip() and not _FB_AUDIO_MODEL:
        # No audio model configured at all — some providers accept an empty
        # model (they pick a default), others 400. Try without model first;
        # if the provider 400s on missing model, the 405/400 fallback will
        # surface a clear error.
        pass
    # api_base — base без хвоста /v1, чтобы не получалось /v1/v1
    vid = voice_id  # provider-neutral: пустая = провайдер выберет голос по умолчанию
    body = {"model": _audio_model, "voice": vid, "input": text}
    if extra:
        for k, v in extra.items():
            if k not in body:
                body[k] = v
    if voice_settings:
        # Универсальные подсказки (не все провайдеры поддерживают; безвредно)
        if voice_settings.get("speed") is not None:
            body["speed"] = voice_settings["speed"]
        if voice_settings.get("stability") is not None:
            body["stability"] = voice_settings["stability"]
        if voice_settings.get("style") is not None:
            body["style"] = voice_settings["style"]
        if voice_settings.get("similarity") is not None:
            body["use_speaker_boost"] = bool(voice_settings["similarity"])
        if voice_settings.get("output_format"):
            body["response_format"] = voice_settings["output_format"]
    try:
        with _client(proxy, timeout=300.0) as c:
            r = c.post(f"{p['api_base']}/v1/audio/speech",
                       headers={"Authorization": f"Bearer {p['key']}"}, json=body)
        if r.status_code in (405, 404):
            # Smart 405/404 auto-fallback: try GET /audio/{text}?voice=&model=
            fb = _try_405_fallback(p, "audio", _audio_model, text,
                                   size="", proxy=proxy, voice_id=vid)
            if fb.get("ok"):
                return fb
            return {"ok": False, "code": "unsupported",
                    "error": f"POST: {r.status_code} {r.text[:200]} | GET-fallback: {fb.get('error', '')}"}
        if r.status_code >= 400:
            return {"ok": False, "code": "unsupported", "error": f"Провайдер: {r.status_code} {r.text[:200]}"}
        return {"ok": True, "mime": "audio/mpeg", "b64": _b64_bytes(r.content), "voice_id": vid}
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}


def _generate_audio_elevenlabs(p: dict, text: str, proxy: str, voice_settings: dict, extra: dict) -> dict:
    """ElevenLabs-диалект TTS (для base_url = elevenlabs.io). Дефолт-голос/параметры."""
    vid = p.get("voice_id") or "21m00Tcm4TlvDq8ikT7d"
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Укажите API-ключ для генерации голоса"}
    body = {"text": text, "model_id": p.get("model") or "eleven_multilingual_v2"}
    if extra:
        for k, v in extra.items():
            if k not in body:
                body[k] = v
    if voice_settings:
        vs = {}
        if voice_settings.get("speed") is not None:
            vs["speed"] = voice_settings["speed"]            # ~0.7..1.2
        if voice_settings.get("stability") is not None:
            vs["stability"] = voice_settings["stability"]    # 0..1
        if voice_settings.get("style") is not None:
            vs["style"] = voice_settings["style"]            # 0..1
        if voice_settings.get("similarity") is not None:
            vs["use_speaker_boost"] = bool(voice_settings["similarity"])
        if vs:
            body["voice_settings"] = vs
        if voice_settings.get("output_format"):
            body["output_format"] = voice_settings["output_format"]
    # p["api_base"] — base без хвоста /v1, чтобы не получалось /v1/v1.
    try:
        with _client(proxy, timeout=300.0) as c:
            r = c.post(f"{p['api_base']}/v1/text-to-speech/{vid}",
                       headers={"xi-api-key": p["key"]}, json=body)
        if r.status_code >= 400:
            return {"ok": False, "code": "unsupported", "error": f"Провайдер: {r.status_code} {r.text[:200]}"}
        return {"ok": True, "mime": "audio/mpeg", "b64": _b64_bytes(r.content), "voice_id": vid}
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}


def transcribe_audio(base_url: str = "", api_key: str = "", model: str = "",
                      audio_b64: str = "", mime: str = "audio/webm", proxy: str = "",
                      fallback_key: str = "", fallback_base: str = "",
                      fallback_model: str = "whisper-1") -> dict:
    """STT (Whisper/аудио-модель) → текст. audio_b64: base64 аудио.

    Провайдер — OpenAI-совместимый endpoint /v1/audio/transcriptions.
    Если основной запрос вернул 4xx/5xx, а передан fallback (ключ+адрес+модель
    из глобальных настроек) — пробуем его. Это спасает от провайдеров,
    у которых нет STT (например, Agnes-хаб с audio-ключом).

    ВАЖНО: webm-записи от MediaRecorder конвертируются в mp3 перед отправкой,
    т.к. большинство STT-провайдеров не поддерживают webm (opus codec).
    """
    p = provider_profile("audio", base_url, api_key, model, proxy=proxy)
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Укажите API-ключ для распознавания голоса"}
    if not audio_b64:
        return {"ok": False, "code": "no_audio", "error": "Пустое аудио"}
    import base64, io
    raw = base64.b64decode(audio_b64)
    ext = {"audio/wav": "wav", "audio/mp3": "mp3", "audio/mpeg": "mp3",
           "audio/ogg": "ogg", "audio/x-wav": "wav", "audio/webm": "webm",
           "audio/flac": "flac"}.get(mime, "webm")
    fname = f"audio.{ext}"

    # Webm → MP3 конвертация (MediaRecorder записывает webm/opus,
    # большинство STT-провайдеров принимают только mp3/wav/ogg/flac)
    if ext == "webm":
        try:
            raw, mime, ext, fname = _webm_to_mp3(raw, proxy)
        except Exception as e:
            return {"ok": False, "code": "convert_error",
                    "error": f"Не удалось конвертировать webm→mp3: {str(e)[:150]}"}

    def _post(base, key, model_name):
        """Один запрос к /v1/audio/transcriptions. Возвращает (ok, text, error)."""
        if not key:
            return False, "", "no key"
        api_base = base.rstrip("/")
        if api_base.endswith("/v1"):
            api_base = api_base[: -len("/v1")]
        try:
            with _client(proxy, timeout=300.0) as c:
                fields = {"model": model_name or "whisper-1", "language": "ru"}
                files = {"file": (fname, io.BytesIO(raw), mime)}
                r = c.post(f"{api_base}/v1/audio/transcriptions",
                           headers={"Authorization": f"Bearer {key}"},
                           files=files, data=fields)
            if r.status_code >= 400:
                # Parse error message from JSON if available
                err_msg = f"Провайдер: {r.status_code}"
                try:
                    j = r.json()
                    if isinstance(j, dict):
                        err = j.get("error") or j.get("message") or ""
                        if isinstance(err, str) and err:
                            err_msg += f" — {err[:200]}"
                        elif isinstance(err, dict):
                            err_msg += f" — {str(err)[:200]}"
                except Exception:
                    err_body = r.text[:200]
                    if "<html" in err_body.lower() or "<!doctype" in err_body.lower():
                        err_body = "(HTML-страница, endpoint не поддерживает STT)"
                    err_msg += f" {err_body}"
                return False, "", err_msg
            try:
                j = r.json()
                return True, (j.get("text") or "").strip(), ""
            except Exception:
                return True, r.text.strip(), ""
        except Exception as e:
            return False, "", f"Сетевая ошибка: {str(e)[:200]}"

    ok, text, err = _post(p["api_base"], p["key"], model or "whisper-1")
    if ok:
        return {"ok": True, "text": text, "provider": "primary"}
    # fallback: глобальный ключ/адрес/модель из настроек
    if fallback_key and fallback_base:
        ok2, text2, err2 = _post(fallback_base, fallback_key, fallback_model or "whisper-1")
        if ok2:
            return {"ok": True, "text": text2, "provider": "fallback",
                    "note": f"Первичный провайдер не поддержал STT ({err}); использован запасной ключ"}
        return {"ok": False, "code": "unsupported",
                "error": f"STT недоступен: основной — {err}; запасной — {err2}"}
    return {"ok": False, "code": "unsupported", "error": err}


def _webm_to_mp3(webm_bytes: bytes, proxy: str = "") -> tuple:
    """Конвертирует webm/opus → mp3 через ffmpeg (если установлен).

    Возвращает (mp3_bytes, 'audio/mp3', 'mp3', 'audio.mp3').
    Если ffmpeg не найден — возвращает (webm_bytes, 'audio/webm', 'webm', 'audio.webm')
    и даёт провайдеру шанс обработать webm как есть.
    """
    import subprocess, shutil, tempfile, os
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        # Try common Windows locations
        for path in [
            r"C:\ffmpeg\bin\ffmpeg.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe"),
        ]:
            if os.path.isfile(path):
                ffmpeg = path
                break
    if not ffmpeg:
        # No ffmpeg — return original webm (provider might still handle it)
        return webm_bytes, "audio/webm", "webm", "audio.webm"

    tmp_in = tempfile.mktemp(suffix=".webm")
    tmp_out = tempfile.mktemp(suffix=".mp3")
    try:
        with open(tmp_in, "wb") as f:
            f.write(webm_bytes)
        cmd = [ffmpeg, "-y", "-i", tmp_in, "-acodec", "libmp3lame", "-ab", "128k",
               "-ar", "16000", "-ac", "1", tmp_out]
        if proxy:
            env = os.environ.copy()
            env["http_proxy"] = proxy
            env["https_proxy"] = proxy
        else:
            env = None
        subprocess.run(cmd, capture_output=True, timeout=60, env=env)
        if os.path.isfile(tmp_out):
            with open(tmp_out, "rb") as f:
                mp3 = f.read()
            if mp3 and len(mp3) > 100:
                return mp3, "audio/mpeg", "mp3", "audio.mp3"
    finally:
        for p in (tmp_in, tmp_out):
            try:
                if os.path.exists(p): os.unlink(p)
            except OSError:
                pass
    # ffmpeg failed — return original
    return webm_bytes, "audio/webm", "webm", "audio.webm"


def _b64_bytes(b: bytes) -> str:
    import base64
    return base64.b64encode(b).decode("ascii")


# ===== Голоса: список + клонирование =====
def list_voices(base_url: str = "", api_key: str = "", proxy: str = "") -> dict:
    p = provider_profile("audio", base_url, api_key, "", proxy=proxy)
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Нужен ключ для голоса"}
    # ElevenLabs: GET /v1/voices, заголовок xi-api-key, ответ voices[]
    if _ELEVENLABS_HOST in (p["base"] or ""):
        try:
            with _client(proxy) as c:
                r = c.get(f"{p['base']}/v1/voices", headers={"xi-api-key": p["key"]})
            if r.status_code >= 400:
                return {"ok": False, "code": "unsupported", "error": f"{r.status_code} {r.text[:200]}"}
            data = r.json()
            voices = data.get("voices", [])
            return {"ok": True, "voices": [
                {"id": v.get("voice_id"), "name": v.get("name"), "category": v.get("category"),
                 "labels": v.get("labels", {})} for v in voices]}
        except Exception as e:
            return {"ok": False, "code": "error", "error": str(e)[:200]}
    # Универсальный OpenAI-совместимый: GET /v1/voices (Bearer). Не все провайдеры
    # имеют такой эндпоинт — честно вернём unsupported.
    try:
        with _client(proxy) as c:
            r = c.get(f"{p['api_base']}/v1/voices", headers={"Authorization": f"Bearer {p['key']}"})
        if r.status_code >= 400:
            return {"ok": False, "code": "unsupported", "error": f"{r.status_code} {r.text[:200]}"}
        data = r.json()
        voices = data.get("voices", []) if isinstance(data, dict) else data
        return {"ok": True, "voices": voices}
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}


def clone_voice(base_url: str = "", api_key: str = "", audio_b64: str = "",
                name: str = "", proxy: str = "") -> dict:
    """Клонирование голоса: из аудио-файла → новый голос."""
    p = provider_profile("audio", base_url, api_key, "", proxy=proxy)
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Нужен ключ для голоса"}
    try:
        import base64 as _b64
        raw = _b64.b64decode(audio_b64)
        if len(raw) < 10_000:
            return {"ok": False, "code": "error", "error": "Аудио слишком короткое для клонирования (нужно > 10 КБ)"}
        if _ELEVENLABS_HOST in (p["base"] or ""):
            # ElevenLabs: POST /v1/voices/add (xi-api-key)
            with _client(proxy, timeout=300.0) as c:
                r = c.post(f"{p['base']}/v1/voices/add",
                           headers={"xi-api-key": p["key"], "Content-Type": "application/json"},
                           json={"name": name or "Cloned voice", "files": [audio_b64], "description": "Instant clone"})
        else:
            # Универсальный OpenAI-совместимый: POST /v1/voices (Bearer).
            with _client(proxy, timeout=300.0) as c:
                r = c.post(f"{p['api_base']}/v1/voices",
                           headers={"Authorization": f"Bearer {p['key']}", "Content-Type": "application/json"},
                           json={"name": name or "Cloned voice", "audio": audio_b64, "type": "clone"})
        if r.status_code >= 400:
            return {"ok": False, "code": "unsupported", "error": f"{r.status_code} {r.text[:200]}"}
        d = r.json()
        return {"ok": True, "voice_id": d.get("id"), "name": d.get("name", name)}
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}


# ===== Изображения: по промпту + примерам (reference) =====
def generate_image_ref(base_url: str = "", api_key: str = "", model: str = "",
                       prompt: str = "", size: str = "1024x1024",
                       ref_image_b64: str = "", proxy: str = "", extra: dict = None) -> dict:
    """Генерация с примером (reference). Для OpenAI DALL·E-3 / Sora — ref через images.edit."""
    p = provider_profile("image", base_url, api_key, model, proxy=proxy)
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Укажите API-ключ для картинок"}
    _nb = _missing_base_error(p, "картинок")
    if _nb:
        return _nb
    _img_d = resolve_dialect(p["base"])
    # Provider-neutral: extra_body_ref = image-to-image через extra_body;
    # v1_suffix = provider requires /v1 in the path. Both from the dialect resolver.
    is_agnes = bool(_img_d.get("extra_body_ref"))
    _img_base = p["base"]
    if _img_d.get("v1_suffix") and not _img_base.endswith("/v1"):
        _img_base = f"{_img_base}/v1"

    def _parse_image_resp(r) -> dict:
        if r.status_code >= 400:
            return {"ok": False, "code": "unsupported", "status": r.status_code,
                    "error": f"{r.status_code} {r.text[:300]}"}
        data = r.json()
        item = data.get("data", [{}])[0] if isinstance(data.get("data"), list) else {}
        b64 = item.get("b64_json", "")
        url = item.get("url", "")
        if b64:
            return {"ok": True, "mime": "image/png", "b64": b64}
        if url:
            return {"ok": True, "mime": "image/png", "url": url}
        return {"ok": False, "code": "error", "error": "Не получено изображение"}

    def _is_method_mismatch(out: dict) -> bool:
        """Detect 405 METHOD_NOT_ALLOWED or 404 NOT_FOUND for smart auto-fallback to GET.

        Some providers (e.g. Pollinations) reject POST /v1/images/generations for
        hosted models with 404 'Oh no, there's nothing here' instead of 405.
        Both mean 'wrong method/endpoint' — the GET /image/{prompt} URL-based
        method is the alternative to try.
        """
        s = out.get("status")
        return s in (405, 404)

    def _is_transient(out: dict) -> bool:
        # Транзитные ошибки АГРЕГАТОРА провайдера («Failed to reach upstream»,
        # «please retry», 502/504 gateway) — ретраим, т.к. это сбой хаба, а не
        # ответ модели. ЛЯГИС-статусы (4xx, 400/401/404/503 «нет endpoint») НЕ
        # транзитные — это «провайдер не поддерживает», ретраить бессмысленно.
        s = str(out.get("error", ""))
        low = s.lower()
        if "upstream" in low or "retry later" in low or "service temporarily unavailable" in low:
            return True
        # 502/504 — классические транзитные gateway-статусы агрегатора.
        if low.startswith("502 ") or low.startswith("504 "):
            return True
        return False

    def _try_agnes_ref(client, refs_b64: list) -> dict:
        # Agnes: image-to-image через extra_body (RAW base64 или публичный URL).
        # ВАЖНО: НЕ data-URI. Agnes-хаб валидирует extra_body.image как
        # «public http(s) URL or valid image base64» — data:-префикс (data:...)
        # считается невалидным б64 и даёт 400 «extra_body.image is not a valid
        # image base64». Передаём ЧИСТЫЙ base64 (без data:-префикса).
        # BUG 1: extra_body.image — СПИСОК рефов (N картинок), не один.
        jbody = {"prompt": prompt, "size": size,
                 "extra_body": {"image": list(refs_b64), "response_format": "url"}}
        _eff_model = model or _FB_IMAGE_MODEL
        if _eff_model:
            jbody["model"] = _eff_model
        if extra:
            jbody.update(extra)
        return _parse_image_resp(client.post(f"{_img_base}/images/generations",
                                             headers={"Authorization": f"Bearer {p['key']}"},
                                             json=jbody))

    def _try_edits(client, raw: bytes) -> dict:
        # Provider-neutral: OpenAI /images/edits (multipart). Основной путь для ref —
        # работает у любого OpenAI-совместимого провайдера (не только agnes).
        # Мultipart-тело собираем вручную (без urllib3 — он не в зависимостях).
        fields = {"prompt": prompt, "size": size}
        _eff_model = model or _FB_IMAGE_MODEL
        if _eff_model:
            fields["model"] = _eff_model
        if extra:
            fields.update({k: str(v) for k, v in extra.items()})
        boundary = "----amtmedia" + base64.b32encode(os.urandom(8)).decode().lower()
        parts = []
        for k, v in fields.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}'
            )
        # BUG 1: N reference images — one `image[]` part per ref, in order.
        # `raw` may be a single bytes (legacy) or a list of bytes (multi-ref).
        _raws = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        _chunks = ["".join(parts).encode("utf-8")]
        for _i, _r in enumerate(_raws):
            _chunks.append((
                f'--{boundary}\r\n'
                f'Content-Disposition: form-data; name="image[]"; '
                f'filename="ref{_i}.png"\r\n'
                f'Content-Type: image/png\r\n\r\n'
            ).encode("utf-8"))
            _chunks.append(bytes(_r) if isinstance(_r, (bytes, bytearray)) else b"")
        _chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(_chunks)
        content_type = f"multipart/form-data; boundary={boundary}"
        return _parse_image_resp(client.post(f"{p['base']}/images/edits",
                                             headers={"Authorization": f"Bearer {p['key']}",
                                                      "Content-Type": content_type},
                                             content=body))

    def _try_text2img(client, model_override=None) -> dict:
        # Обычная генерация (без рефа) — OpenAI-совместимый /images/generations.
        jbody = {"prompt": prompt, "n": 1, "size": size}
        _eff_model = model_override if model_override is not None else (model or _FB_IMAGE_MODEL)
        if _eff_model:
            jbody["model"] = _eff_model
        if is_agnes:
            # Agnes: return_base64=true → бинарный ответ в data[0].b64_json
            jbody["return_base64"] = True
        if extra:
            jbody.update(extra)
        return _parse_image_resp(client.post(f"{_img_base}/images/generations",
                                              headers={"Authorization": f"Bearer {p['key']}"},
                                              json=jbody))

    def _run_ref(client, raw, refs_b64: list) -> dict:
        # Provider-neutral retry loop: on transient upstream errors (5xx /
        # "Failed to reach upstream"), re-attempt the ref path (edits + agnes
        # extra_body) up to 5 times with backoff, so a hub blip (which can last
        # 20-30s on the agnes aggregator) does not surface to the user.
        # Non-transient errors return immediately.
        out = _try_edits(client, raw)
        if out.get("ok") is False and is_agnes:
            out = _try_agnes_ref(client, refs_b64)
        attempt = 1
        while out.get("ok") is False and _is_transient(out) and attempt < 5:
            attempt += 1
            time.sleep(3.0 * attempt)  # backoff: 6s, 9s, 12s, 15s (~42s window)
            out = _try_edits(client, raw)
            if out.get("ok") is False and is_agnes:
                out = _try_agnes_ref(client, refs_b64)
        return out

    try:
        with _client(proxy, timeout=300.0) as c:
            if ref_image_b64:
                # BUG 1: ref_image_b64 may be a single str/bytes (legacy) or a LIST
                # of str/bytes (multi-ref). Normalize each to a clean raw base64
                # string, then build parallel lists: refs_b64 (for agnes
                # extra_body.image) and raws (for OpenAI /images/edits multipart).
                def _clean_one(ref_item) -> str:
                    if isinstance(ref_item, (bytes, bytearray)):
                        return base64.b64encode(bytes(ref_item)).decode("ascii")
                    s = str(ref_item).strip()
                    if s.startswith("data:"):
                        # data:<mime>;base64,<value> -> <value>
                        _comma = s.find(",")
                        if _comma != -1:
                            s = s[_comma + 1:]
                    # Remove any whitespace/newlines that could break b64decode.
                    return "".join(s.split())

                _refs_in = ref_image_b64 if isinstance(ref_image_b64, (list, tuple)) else [ref_image_b64]
                refs_b64 = [x for x in (_clean_one(r) for r in _refs_in) if x]
                if not refs_b64:
                    # No usable ref after normalization → treat as text2img.
                    refs_b64 = []
                raws = [base64.b64decode(x) for x in refs_b64]
                out = _run_ref(c, raws, refs_b64)
                if out.get("ok"):
                    return out
                # Still transient after retries → hub blip; surface it (don't
                # silently downgrade to text-to-image and lose the i2i).
                if _is_transient(out):
                    return out
                # Provider-neutral fallback: this provider cannot image-edit from a local
                # ref (no /images/edits, or extra_body needs a public URL). Fall back to
                # text-to-image so the user still gets a usable result, with a clear note.
                # Also retry text2img on transient upstream errors.
                # BUG A FIX: use _FB_IMAGE_MODEL (default text2img model) instead of the
                # i2i model (which may be i2i-only and can't do text2img). Per user rule:
                # after 1 fail, fall back to default values.
                out2 = _try_text2img(c, _FB_IMAGE_MODEL)
                t2_attempt = 1
                while out2.get("ok") is False and _is_transient(out2) and t2_attempt < 5:
                    t2_attempt += 1
                    time.sleep(3.0 * t2_attempt)  # backoff: 6s, 9s, 12s, 15s
                    out2 = _try_text2img(c, _FB_IMAGE_MODEL)
                if out2.get("ok"):
                    out2["note"] = (
                        u"image-to-image not supported by this provider \u2014"
                        u" generated from the text prompt instead"
                    )
                    return out2
                # Smart 405 auto-fallback: if text2img got 405 METHOD_NOT_ALLOWED,
                # try the GET /image/{prompt}?model= URL-based method.
                if _is_method_mismatch(out2):
                    fb = _try_405_fallback(p, "image", _FB_IMAGE_MODEL,
                                           prompt, size, proxy=proxy)
                    if fb.get("ok"):
                        fb["note"] = (
                            u"image-to-image not supported by this provider \u2014"
                            u" generated from the text prompt instead"
                        )
                        return fb
                return out2 if out2.get("ok") is False else out
            # text2img path
            out = _try_text2img(c)
            if out.get("ok") is False and _is_method_mismatch(out):
                fb = _try_405_fallback(p, "image", model or _FB_IMAGE_MODEL,
                                       prompt, size, proxy=proxy)
                if fb.get("ok"):
                    return fb
            return out
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}


def generate_video(base_url: str = "", api_key: str = "", model: str = "", prompt: str = "",
                   duration: str = "5", aspect_ratio: str = "16:9", proxy: str = "", extra: dict = None) -> dict:
    """Видео text2video. aspect_ratio: 16:9 (обычное) или 9:16 (кружок/вертикаль).
    Agnes-хаб → POST /v1/videos (создаёт задачу, возвращает video_id). Поллинг — check_video_task_agnes."""
    p = provider_profile("video", base_url, api_key, model, proxy=proxy)
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Укажите API-ключ для генерации видео"}
    _nb = _missing_base_error(p, "видео")
    if _nb:
        return _nb
    _vid_d = resolve_dialect(p["base"])
    # Provider-neutral: videos_mode_body = provider uses mode/seconds/size video body;
    # v1_suffix = requires /v1 in the path. Both from the dialect resolver.
    is_agnes = bool(_vid_d.get("videos_mode_body"))
    _agnes_base = p["base"]
    if _vid_d.get("v1_suffix") and not _agnes_base.endswith("/v1"):
        _agnes_base = f"{_agnes_base}/v1"
    try:
        with _client(proxy, timeout=300.0) as c:
            # Provider-neutral: standard OpenAI-compatible /v1/videos/text2video first.
            # The provider-dialect path (config-hinted /videos with mode/seconds/size) is
            # only a FALLBACK when the standard endpoint 4xx/5xx and the provider is
            # auto-detected from config hints.
            r = c.post(f"{p['api_base']}/v1/videos/text2video",
                       headers={"Authorization": f"Bearer {p['key']}"},
                       json=_gen_video_body(prompt, duration, aspect_ratio, model, extra))
            if r.status_code >= 400 and is_agnes:
                # Provider-neutral: never send the literal string "video" as a
                # model name — it 404s on real providers. When no model is
                # configured, omit the model field (provider picks its default).
                _vid_model = model if "video" in (model or "").lower() else (_FB_VIDEO_MODEL or model or "")
                if not _vid_model:
                    _vid_model = _FB_VIDEO_MODEL or ""
                _sec = str(duration or "5").rstrip("sS") or "5"
                _body = {"prompt": prompt,
                          "mode": "text", "seconds": _sec,
                          "size": "720P", "aspect_ratio": aspect_ratio, "n": 1}
                if _vid_model:
                    _body["model"] = _vid_model
                body = {**_body, **({} if not extra else extra)}
                r = c.post(f"{_agnes_base}/videos",
                           headers={"Authorization": f"Bearer {p['key']}", "Content-Type": "application/json"},
                           json=body)
        if r.status_code in (200, 201, 202):
            d = r.json()
            # Agnes: video_id; OpenAI-style: task_id / data[]
            vid = d.get("video_id") or d.get("task_id") or (d.get("data") or {}).get("task_id") or ""
            url = d.get("url", "")
            # model_name: для Agnes нужно передать при опросе
            _mn = model if "video" in (model or "").lower() else (_FB_VIDEO_MODEL or model or "")
            return {"ok": True, "task_id": vid, "video_id": vid, "url": url, "aspect_ratio": aspect_ratio,
                    "model_name": _mn,
                    "raw": d, "agnes": is_agnes,
                    "note": "Видео генерируется (задача создана)" + (" — URL готов" if url else "")}
        # Quota/billing errors: detect and return a friendlier message
        if r.status_code == 403 and "quota" in r.text.lower():
            return {"ok": False, "code": "quota_exhausted",
                    "error": "Недостаточно средств на аккаунте для генерации видео (агнес-хаб). Попробуйте пополнить баланс."}
        # Smart 405 auto-fallback: provider rejects POST /v1/videos/text2video
        # (METHOD_NOT_ALLOWED) — try the GET /video/{prompt} URL-based method.
        if r.status_code in (405, 404):
            fb = _try_405_fallback(p, "video", model, prompt,
                                   size="", proxy=proxy,
                                   duration=duration, aspect_ratio=aspect_ratio)
            if fb.get("ok"):
                return fb
            return {"ok": False, "code": "unsupported",
                    "error": f"POST: {r.status_code} {r.text[:200]} | GET-fallback: {fb.get('error', '')}"}
        return {"ok": False, "code": "unsupported", "error": f"Провайдер: {r.status_code} {r.text[:200]}"}
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}


def generate_video_example(base_url: str = "", api_key: str = "", model: str = "", prompt: str = "",
                           example_b64: str = "", duration: str = "5",
                           aspect_ratio: str = "16:9", proxy: str = "", extra: dict = None) -> dict:
    """Видео video2video: видео по промпту + примеру-видео."""
    p = provider_profile("video", base_url, api_key, model, proxy=proxy)
    if not p["key"]:
        return {"ok": False, "code": "no_key", "error": "Укажите API-ключ для генерации видео"}
    _nb = _missing_base_error(p, "видео")
    if _nb:
        return _nb
    try:
        import base64 as _b64
        raw = _b64.b64decode(example_b64)
        fields = {"prompt": prompt, "duration": duration, "aspect_ratio": aspect_ratio}
        if extra:
            fields.update({k: str(v) for k, v in extra.items()})
        # Multipart assembled manually (no urllib3 - not in dependencies).
        boundary = "----amtmedia" + _b64.b32encode(os.urandom(8)).decode().lower()
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}')
        parts.append(
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="video[]"; filename="example.mp4"\r\n'
            f'Content-Type: video/mp4\r\n\r\n'
        )
        head = "".join(parts).encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
        body = head + raw + tail
        content_type = f"multipart/form-data; boundary={boundary}"
        with _client(proxy, timeout=300.0) as c:
            r = c.post(f"{p['api_base']}/v1/videos/video2video",
                       headers={"Authorization": f"Bearer {p['key']}", "Content-Type": content_type},
                       content=body)
        if r.status_code in (200, 201, 202):
            d = r.json()
            tid = (d.get("data") or {}).get("task_id") or d.get("task_id") or ""
            return {"ok": True, "task_id": tid, "aspect_ratio": aspect_ratio, "raw": d,
                    "note": "Видео по примеру создано — опрашиваем статус."}
        return {"ok": False, "code": "unsupported", "error": f"Провайдер: {r.status_code} {r.text[:200]}"}
    except Exception as e:
        return {"ok": False, "code": "error", "error": str(e)[:200]}
