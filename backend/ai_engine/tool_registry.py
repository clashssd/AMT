# backend/ai_engine/tool_registry.py
from __future__ import annotations
import json, logging, os, traceback, time as _time
from dataclasses import dataclass
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)

# --- Tuning constants (from spec) ---
MAX_TOOL_ITERATIONS = 5
TOOL_RESULT_MAX_BYTES = 4096


class ToolExecutionError(Exception):
    pass


@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict      # JSON Schema (OpenAI function-calling format)
    handler: Optional[Callable]  # async fn(**kwargs) -> str (JSON-serializable)
    source: str = "native"  # "native" | "mcp:<server_id>"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDef] = {}

    def register(self, tool, name=None, description=None, parameters=None, handler=None, source="plugin") -> None:
        """Register a tool.

        Two call styles:
          1. register(ToolDef(...))                    — native/programmatic
          2. register(name, desc, params, handler, source=...) — plugin-style positional
        """
        if isinstance(tool, ToolDef):
            td = tool
        elif name is not None:
            td = ToolDef(name=name, description=description or "", parameters=parameters or {}, handler=handler, source=source or "plugin")
        else:
            raise ValueError("register() requires either a ToolDef or (name, ...) positional args")
        if td.name in self._tools:
            raise ToolExecutionError(f"Duplicate tool name: {td.name}")
        self._tools[td.name] = td

    def unregister_prefix(self, prefix: str) -> int:
        to_remove = [k for k in self._tools if k.startswith(prefix)]
        for k in to_remove:
            del self._tools[k]
        return len(to_remove)

    def schemas(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def schemas_for_profile(self, profile) -> list[dict]:
        coding_tools = {"fs_read", "fs_list", "fs_search", "fs_write", "fs_apply_patch", "run_command", "git_status", "git_diff", "git_log", "git_add", "git_commit", "git_branch", "git_push"}
        media_tools = {"generate_image", "generate_video", "generate_audio", "generate_file"}
        result = []
        for name, tool in self._tools.items():
            if profile.chat_mode == "coding":
                if name in coding_tools or tool.source.startswith("mcp:"):
                    result.append(self._schema_for(tool))
            else:
                if name not in coding_tools:
                    result.append(self._schema_for(tool))
        return result

    def _schema_for(self, tool: ToolDef) -> dict:
        return {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }

    def has(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> Optional[ToolDef]:
        return self._tools.get(name)

    async def execute(self, name: str, args: dict) -> str:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolExecutionError(f"Unknown tool: {name}")
        try:
            result = await tool.handler(**self._normalize_args(tool, args or {}))
            if not isinstance(result, str):
                result = json.dumps(result, ensure_ascii=False)
            if len(result) > TOOL_RESULT_MAX_BYTES:
                result = result[:TOOL_RESULT_MAX_BYTES] + "\n...[truncated]"
            return result
        except ToolExecutionError:
            raise
        except Exception as e:
            log.warning("Tool %s failed: %s\n%s", name, e, traceback.format_exc())
            return json.dumps({"error": str(e)}, ensure_ascii=False)

    @staticmethod
    def _normalize_args(tool: ToolDef, args: dict) -> dict:
        """Сделать вызов устойчивым к «слабым» моделям, которые:
        - пропускают опциональные параметры (должен помочь дефолт из схемы);
        - присылают null вместо отсутствия;
        - присылают number как строку или наоборот (duration).
        Значения, не объявленные в схеме, НЕ пробрасываем в handler
        (иначе TypeError: unexpected keyword argument).
        """
        props = (tool.parameters or {}).get("properties", {}) if tool.parameters else {}
        defaults = {k: v.get("default") for k, v in props.items() if "default" in v}
        out = {}
        for k, v in args.items():
            if k not in props:
                # Неизвестный параметр (модель выдумала) — не передаём, чтобы не падать.
                continue
            if v is None:
                # null → дефолт из схемы, иначе опускаем
                if k in defaults:
                    out[k] = defaults[k]
                continue
            # Коэргция: если в схеме integer, а пришло "5" → 5; если string, а пришло 5 → "5"
            typ = props.get(k, {}).get("type")
            if typ == "integer" and isinstance(v, str):
                try:
                    v = int(v)
                except (ValueError, TypeError):
                    pass
            elif typ == "string" and not isinstance(v, str):
                v = str(v)
            elif isinstance(typ, list) and "array" in typ and "string" in typ and not isinstance(v, (list, tuple)):
                # Скоринг типа: одиночное значение → [value], чтобы handler принял list.
                v = [v]
            out[k] = v
        # Дефолты для пропущенных (необязательных) параметров
        for k, d in defaults.items():
            out.setdefault(k, d)
        return out


# --- Native tool handlers ---

def _files_dir() -> str:
    """Каталог для медиа-файлов. Совпадает с FILES_DIR в main.py:
    AMT_FILES_DIR или backend/files (строчные, не заглавные)."""
    return os.environ.get("AMT_FILES_DIR") or os.path.join(os.path.dirname(__file__), "..", "files")


# Активный чат-ключ (api_key/base_url/model, которым модель ШЛЁТ tool-calling).
# Устанавливается main.py перед tool-loop (set_active_chat_media). Используется
# как ПОСЛЕДНИЙ fallback медиа-инструментов, когда ни dedicated (imageKey и др.),
# ни global (apiKey) ключ не задан. Это устраняет ложный no_key: модель уже
# успешно работает с этим ключом, значит и генерация медиа может его использовать.
_active_chat_media: dict = {"base": "", "key": "", "model": ""}


def set_active_chat_media(base: str = "", key: str = "", model: str = "") -> None:
    """Зафиксировать активный чат-ключ как fallback для медиа-инструментов."""
    global _active_chat_media
    _active_chat_media = {"base": base or "", "key": key or "", "model": model or ""}


def _media_cfg(kind: str) -> dict:
    """Ключ/адрес/модель/прокси для kind из глобальных настроек (main.server_settings).

    Точная логика как в main._media_cfg(): image→imageKey/imageBaseUrl/imageModel,
    video→video*, audio→audio* (+STT-модель в приоритете), иначе глобальный.
    Инструменты tool-calling не имеют своего ключа, поэтому читаем из настроек."""
    import sys
    ss = None
    try:
        import main  # локальный импорт, чтобы не тянуть цикл на уровне модуля
        ss = main.server_settings
    except Exception:
        mod = sys.modules.get("main")
        ss = getattr(mod, "server_settings", None) if mod else None

    base = key = model = proxy = ""
    if ss is not None:
        proxy = (getattr(ss, "proxyUrl", "") or "").strip() or (getattr(ss, "httpsProxy", "") or "").strip()
        if kind == "image":
            base = getattr(ss, "imageBaseUrl", "") or getattr(ss, "baseUrl", "")
            key = getattr(ss, "imageKey", "") or getattr(ss, "apiKey", "")
            # ВАЖНО: НЕ наследуем chat-model (ss.model) в медиа-поле.
            # ss.model — это LLM-чат-модель (напр. agnes-3.0-flash); если
            # отправить её в /images/generations, провайдер ответит 400
            # "Model X is a chat model. Use /v1/chat/completions". Когда
            # dedicated imageModel пуст, model остаётся пустым — тогда
            # provider-layer (default_image_model) или media-слой _FB_*
            # подставят реальную медиа-модель.
            model = getattr(ss, "imageModel", "") or ""
        elif kind == "video":
            base = getattr(ss, "videoBaseUrl", "") or getattr(ss, "baseUrl", "")
            key = getattr(ss, "videoKey", "") or getattr(ss, "apiKey", "")
            model = getattr(ss, "videoModel", "") or ""
        elif kind == "audio":
            base = getattr(ss, "audioBaseUrl", "") or getattr(ss, "baseUrl", "")
            key = getattr(ss, "audioKey", "") or getattr(ss, "apiKey", "")
            stt_model = (getattr(ss, "sttModel", "") or "").strip()
            model = stt_model or getattr(ss, "audioModel", "") or ""
        else:
            base = getattr(ss, "baseUrl", "")
            key = getattr(ss, "apiKey", "")
            model = getattr(ss, "model", "")

    # Анти-«no_key»: если ключ пуст, возможно пользователь ввёл/сохранил его в UI,
    # но серверный процесс его ещё не увидел (load_persisted_settings() выполняется
    # один раз при импорте). Перечитываем сохранённые настройки с диска — только
    # когда ключ пуст, чтобы НЕ затирать актуальный в-памяти ключ сессии.
    if not (key or "").strip():
        try:
            import main as _main
            _main.load_persisted_settings()
            _ss2 = _main.server_settings
            if _ss2 is not None:
                if kind == "image":
                    key = getattr(_ss2, "imageKey", "") or getattr(_ss2, "apiKey", "")
                    base = base or getattr(_ss2, "imageBaseUrl", "")
                    model = model or getattr(_ss2, "imageModel", "")
                elif kind == "video":
                    key = getattr(_ss2, "videoKey", "") or getattr(_ss2, "apiKey", "")
                    base = base or getattr(_ss2, "videoBaseUrl", "")
                    model = model or getattr(_ss2, "videoModel", "")
                elif kind == "audio":
                    key = getattr(_ss2, "audioKey", "") or getattr(_ss2, "apiKey", "")
                    _stt = (getattr(_ss2, "sttModel", "") or "").strip()
                    model = model or (_stt or getattr(_ss2, "audioModel", "") or "")
                    base = base or getattr(_ss2, "audioBaseUrl", "")
                else:
                    key = key or getattr(_ss2, "apiKey", "")
                    base = base or getattr(_ss2, "baseUrl", "")
                    model = model or getattr(_ss2, "model", "")
        except Exception:
            pass  # reload не обязан ломать вызов; остаётся no_key, как раньше

    # Fallback: активный медиа-провайдер (шаблон из providers.json / ProviderStore).
    # Если ни dedicated (imageKey/videoKey/audioKey), ни global (apiKey), ни
    # чат-ключ не дали ключа — берём ключ/базу/модель/диалект активного
    # провайдера. Это делает генерацию медиа provider-neutral: пользователь
    # добавляет провайдера (шаблон) в настройках, активирует его — и генерация
    # (нативные tool-calling + MCP-пресет) автоматически использует его, не
    # хардкодя конкретные провайдеры.
    #
    # ВАЖНО: model из default_image_model/default_video_model применяется
    # БЕЗУСЛОВНО (пока model пуст), даже если key уже задан (dedicated/global).
    # Иначе chat-model из ss.model (если user работает через чат-ключ) уйдёт в
    # медиа-запрос → 400 "Model X is a chat model". Key при этом заполняется
    # только когда пуст (dedicated/global побеждают).
    try:
        import main as _main
        _ps = getattr(_main, "providers_store", None)
        if _ps is not None:
            _active = _ps.get_active(kind)  # per-kind active provider (falls back to global)
            if _active:
                _caps = _active.get("capabilities", {}) or {}
                _kind_caps = {"image": _caps.get("image", True),
                              "video": _caps.get("video", True),
                              "audio": _caps.get("audio", True)}
                # Provider applies only if it claims this capability (or caps empty).
                if _kind_caps.get(kind, True):
                    # Key: fill only when still empty (dedicated/global already win above).
                    if not (key or "").strip():
                        key = _active.get("api_key", "")
                    # Media model: per-kind default from the template, else its model.
                    # Fill only when empty so a dedicated model is preserved.
                    _mk = {"image": "default_image_model", "video": "default_video_model",
                           "audio": "default_audio_model"}.get(kind, "")
                    model = model or _active.get(_mk, "") or _active.get("model", "")
                    # Base: preserve the kind's dedicated base if set (mirrors the
                    # chat-key fallback: only the CHAT/provider base wins when the
                    # dedicated base is absent, never clobber it).
                    _dedicated_base = ""
                    if ss is not None:
                        if kind == "image":
                            _dedicated_base = getattr(ss, "imageBaseUrl", "") or ""
                        elif kind == "video":
                            _dedicated_base = getattr(ss, "videoBaseUrl", "") or ""
                        elif kind == "audio":
                            _dedicated_base = getattr(ss, "audioBaseUrl", "") or ""
                    if not _dedicated_base.strip():
                        base = _active.get("base_url", "") or base
    except Exception:
        pass  # не обязан ломать вызов; остаётся нетронуто

    # Последний fallback: активный чат-ключ (которым модель уже успешно делает
    # tool-calling). Если ни dedicated (imageKey/videoKey/audioKey), ни global
    # (apiKey) не задан — используем ключ чата. Это устраняет ложный no_key,
    # когда пользователь работает через мульти-ключ (keys.json), у которого
    # image-ключ не вынесен отдельно.
    #
    # ВАЖНО про base: активный base чата ПРВОСТЕРЕСТВУЕТ generic baseUrl.
    # baseUrl — это адрес LLM-чата, который не обязан поддерживать
    # /images/generations; база чат-ключа (тот же провайдер, которым модель
    # уже работает) скорее поддерживает image-генерацию. Поэтому, когда
    # dedicated base (imageBaseUrl и др.) пуст, берём chat base.
    if not (key or "").strip() and _active_chat_media.get("key"):
        key = _active_chat_media["key"]
        # ВАЖНО: НЕ наследуем chat-model. _active_chat_media["model"] — это модель
        # LLM-чата (например agnes-3.0-flash), а НЕ медиа-модель. Если отправить
        # её в /images/generations как field "model", провайдер ответит 400
        # "Model X is a chat model. Use /v1/chat/completions" (то есть ровно тот
        # баг, который мы чиним). Медиа-модель остаётся тем, что уже было в cfg
        # (dedicated imageModel/videoModel/audioModel или global model), либо
        # пустой — тогда media-слой подставит собственный _FB_* default.
        # base: берём chat base, если dedicated base для данного kind не задан.
        # Определяем, был ли у kind свой dedicated base (из ss), иначе — чат base.
        _dedicated_base = ""
        if ss is not None:
            if kind == "image":
                _dedicated_base = getattr(ss, "imageBaseUrl", "") or ""
            elif kind == "video":
                _dedicated_base = getattr(ss, "videoBaseUrl", "") or ""
            elif kind == "audio":
                _dedicated_base = getattr(ss, "audioBaseUrl", "") or ""
            else:
                _dedicated_base = ""
        if not _dedicated_base.strip():
            base = _active_chat_media.get("base", "") or base

    return {"base": base, "key": key, "model": model, "proxy": proxy}


async def _handle_generate_image(prompt: str = "", size: str = "1:1", model: str = "", ref_image_b64: "str | list[str] | None" = None) -> str:
    """Генерация картинки (tool-calling). Ключ/адрес — из настроек; вызываем
    media.generate_image/generate_image_ref с ИМЕННЫМИ аргументами (не dict!).
    ref_image_b64: одиночный b64 (str) или список (list[str]) для многореференсной i2i."""
    if not (prompt or "").strip():
        # Слабая модель вывезла tool-call без prompt — честный отказ, а не TypeError.
        return json.dumps({"type": "error", "code": "no_prompt",
                           "error": "Нужен текстовый prompt для генерации картинки."}, ensure_ascii=False)
    from ai_engine import media
    cfg = _media_cfg("image")
    # Convert aspect ratio ("1:1", "16:9") to WIDTHxHEIGHT (Pollinations needs pixels).
    _size = size or "1024x1024"
    if "x" not in _size.lower() and ":" in _size:
        _pp = _size.split(":", 1)
        try:
            _wr = float(_pp[0]) / max(1, float(_pp[1]))
            if _wr >= 1:
                _px_w, _px_h = 1024, max(256, min(2048, int(round(1024 / _wr))))
            else:
                _px_h, _px_w = 1024, max(256, min(2048, int(round(1024 * _wr))))
            _size = f"{_px_w}x{_px_h}"
        except Exception:
            _size = "1024x1024"
    _refs = ref_image_b64 if isinstance(ref_image_b64, (list, tuple)) else ([ref_image_b64] if ref_image_b64 else [])
    _refs = [r for r in _refs if isinstance(r, str) and r.strip()]
    if _refs:
        result = media.generate_image_ref(cfg["base"], cfg["key"], (model or cfg["model"] or "").strip(),
                                          prompt, _size, _refs, cfg["proxy"])
    else:
        result = media.generate_image(cfg["base"], cfg["key"], (model or cfg["model"] or "").strip(),
                                       prompt, _size, cfg["proxy"])
    # Фронтенд ожидает {type:'media', kind, data} или {type:'error', error}.
    # media.generate_* возвращает {ok, url|b64, mime} или {ok:false, code, error}.
    if result.get("ok"):
        _url = result.get("url", "")
        _b64 = result.get("b64", "")
        _mime = result.get("mime", "image/png")
        _note = result.get("note", "")  # e.g. i2i not supported, fell back to text2img
        _base = {"type": "media", "kind": "image"}
        if _url:
            # Remote URL — отдаём как есть (фронт рендерит <img src=url>).
            _base.update({"data": _url, "mime": _mime})
        elif _b64:
            # b64 без URL: сохраняем файл в FILES_DIR, возвращаем ИМЯ файла (не 2МБ data-URI).
            # WS-payload ~50 байт вместо 2МБ. Фронт строит /api/files/<имя>.
            import base64 as _b64mod
            import uuid as _uuid
            files_dir = _files_dir()
            os.makedirs(files_dir, exist_ok=True)
            ext = "png"
            if _mime == "image/jpeg":
                ext = "jpg"
            elif _mime == "image/webp":
                ext = "webp"
            stored = f"{_uuid.uuid4().hex[:12]}_gen_image.{ext}"
            with open(os.path.join(files_dir, stored), "wb") as f:
                f.write(_b64mod.b64decode(_b64))
            _base.update({"data": stored, "mime": _mime})
        else:
            # Ни URL, ни b64 — ошибка
            return json.dumps({"type": "error", "error": "нет данных картинки",
                               "code": "no_image_data"}, ensure_ascii=False)
        # Surface the note (e.g. "i2i not supported — generated from text prompt")
        # so the frontend can render a warning under the image card.
        if _note:
            _base["note"] = _note
        return json.dumps(_base, ensure_ascii=False)
    else:
        return json.dumps({"type": "error", "error": result.get("error", "unknown"),
                           "code": result.get("code", "")}, ensure_ascii=False)


async def _handle_generate_video(prompt: str = "", aspect_ratio: str = "9:16", duration: int = 5, model: str = "") -> str:
    if not (prompt or "").strip():
        return json.dumps({"type": "error", "code": "no_prompt",
                           "error": "Нужен текстовый prompt для генерации видео."}, ensure_ascii=False)
    from ai_engine import media
    import asyncio
    cfg = _media_cfg("video")

    def _gen_and_wait():
        # Synchronous: create the video task, then poll until a URL is ready.
        # Runs in a worker thread (asyncio.to_thread) so it never blocks the
        # event loop. Provider-neutral: any provider that returns a task_id is
        # polled; a provider that returns a URL synchronously is returned as-is.
        result = media.generate_video(cfg["base"], cfg["key"], (model or cfg["model"] or "").strip(),
                                      prompt, str(duration), aspect_ratio, cfg["proxy"])
        if not result.get("ok"):
            return result
        _url = result.get("url", "")
        _task = result.get("task_id", "")
        if not _url and _task:
            _model_name = result.get("model_name", "")
            _max_wait = 90       # seconds total bounded wait window
            _poll_interval = 18  # ~5 polls
            _elapsed = 0
            for _ in range(_max_wait // _poll_interval + 1):
                _time.sleep(_poll_interval)
                _elapsed += _poll_interval
                try:
                    _st = media.check_video_task(
                        cfg["base"], cfg["key"], _task, cfg["proxy"],
                        model_name=_model_name)
                except Exception:
                    _st = {"status": "error", "error": "poll failed"}
                _status = _st.get("status", "")
                if _status in ("completed", "succeed", "succeeded"):
                    _url = _st.get("url", "")
                    result["url"] = _url  # write back so the handler sees the polled URL
                    break
                if _status in ("failed", "error"):
                    return {"ok": False, "code": "video_task_failed",
                            "error": _st.get("error", "video task failed")}
            if not _url:
                result["note"] = (f"Видео ещё генерируется (задача {_task}, дождались {_elapsed}s). "
                                  "Повторите запрос или заберите готовый файл позже.")
        return result

    result = await asyncio.to_thread(_gen_and_wait)
    # Фронтенд ожидает {type:'media', kind, data} или {type:'error', error}.
    if result.get("ok"):
        _url = result.get("url", "")
        _task = result.get("task_id", "")
        if _url:
            return json.dumps({"type": "media", "kind": "video", "data": _url,
                               "url": _url, "task_id": _task,
                               "note": result.get("note", "")}, ensure_ascii=False)
        return json.dumps({"type": "media", "kind": "video", "data": "",
                           "task_id": _task, "url": "",
                           "note": result.get("note", "Видео генерируется (задача создана)")},
                          ensure_ascii=False)
    else:
        return json.dumps({"type": "error", "error": result.get("error", "unknown"),
                           "code": result.get("code", "")}, ensure_ascii=False)


async def _handle_generate_audio(text: str = "", voice_id: str = "", model: str = "") -> str:
    if not (text or "").strip():
        return json.dumps({"type": "error", "code": "no_text",
                           "error": "Нужен текст для синтеза/распознавания голоса."}, ensure_ascii=False)
    from ai_engine import media
    cfg = _media_cfg("audio")
    result = media.generate_audio(cfg["base"], cfg["key"], (model or cfg["model"] or "").strip(),
                                  text, voice_id, cfg["proxy"])
    # Фронтенд ожидает {type:'media', kind, data} или {type:'error', error}.
    if result.get("ok"):
        _mime = result.get("mime", "audio/mpeg")
        _b64 = result.get("b64", "")
        _url = result.get("url", "")
        if _url:
            return json.dumps({"type": "media", "kind": "audio", "data": _url,
                               "mime": _mime}, ensure_ascii=False)
        if _b64:
            # Сохраняем в FILES_DIR, возвращаем имя файла (не 2МБ data-URI).
            import base64 as _b64mod
            import uuid as _uuid
            files_dir = _files_dir()
            os.makedirs(files_dir, exist_ok=True)
            ext = "mp3"
            if "wav" in _mime:
                ext = "wav"
            elif "ogg" in _mime:
                ext = "ogg"
            elif "flac" in _mime:
                ext = "flac"
            stored = f"{_uuid.uuid4().hex[:12]}_gen_audio.{ext}"
            with open(os.path.join(files_dir, stored), "wb") as f:
                f.write(_b64mod.b64decode(_b64))
            return json.dumps({"type": "media", "kind": "audio", "data": stored,
                               "mime": _mime}, ensure_ascii=False)
        return json.dumps({"type": "error", "error": "нет данных аудио",
                           "code": "no_audio_data"}, ensure_ascii=False)
    else:
        return json.dumps({"type": "error", "error": result.get("error", "unknown"),
                           "code": result.get("code", "")}, ensure_ascii=False)


async def _handle_generate_file(filetype: str, content: str, title: str = "", lang: str = "") -> str:
    from ai_engine import filegen
    import base64
    import uuid
    data, filename = filegen.generate_file(filetype, content, title, lang)
    files_dir = _files_dir()
    os.makedirs(files_dir, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex[:12]}_{filename}"
    with open(os.path.join(files_dir, stored_name), "wb") as f:
        f.write(data)
    preview = ""
    try:
        preview = filegen.preview_html(data, filetype)[:500]
    except Exception:
        pass
    # Фронтенд ожидает {type:'media', kind:'file', data}. data = ИСХОДНОЕ имя файла:
    # фронт соберёт download-ссылку ${API_BASE}/api/files/<data> (эндпоинт глоссомат
    # *_{safe}). Без этого поля файл не превращался в кликабельную карточку.
    return json.dumps({"type": "media", "kind": "file", "data": filename,
                        "stored_name": stored_name, "filename": filename,
                        "preview": preview}, ensure_ascii=False)


def register_native_tools(registry: ToolRegistry) -> None:
    registry.register(ToolDef(
        name="generate_image",
        description="Generate an image from a text prompt. Returns base64 data or URL.",
        parameters={
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Text prompt for the image"},
                "size": {"type": "string", "description": "Aspect ratio, e.g. 1:1, 16:9", "default": "1:1"},
                "model": {"type": "string", "description": "Optional model override"},
                "ref_image_b64": {"type": ["string", "array"], "items": {"type": "string"}, "description": "Optional reference image(s) (base64). Single string or array of base64 strings for multi-reference style/content transfer."},
            },
            "required": ["prompt"],
        },
        handler=_handle_generate_image,
        source="native",
    ))
    registry.register(ToolDef(
        name="generate_video",
        description="Generate a video from a text prompt. Returns URL or task ID for async polling.",
        parameters={
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Text prompt for the video"},
                "aspect_ratio": {"type": "string", "description": "e.g. 9:16, 16:9", "default": "9:16"},
                "duration": {"type": "integer", "description": "Duration in seconds", "default": 5},
                "model": {"type": "string", "description": "Optional model override"},
            },
            "required": ["prompt"],
        },
        handler=_handle_generate_video,
        source="native",
    ))
    registry.register(ToolDef(
        name="generate_audio",
        description="Generate audio (speech-to-text or text-to-speech) from input. Returns base64 data or URL.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to synthesize"},
                "voice_id": {"type": "string", "description": "Optional voice ID"},
                "model": {"type": "string", "description": "Optional model override"},
            },
            "required": ["text"],
        },
        handler=_handle_generate_audio,
        source="native",
    ))
    registry.register(ToolDef(
        name="generate_file",
        description="Generate a document file (docx, xlsx, pptx, pdf, py, md, html, json, csv, txt, code) from content. Returns stored file reference.",
        parameters={
            "type": "object",
            "properties": {
                "filetype": {"type": "string", "description": "File type: docx, xlsx, pptx, pdf, py, md, html, json, csv, txt, code"},
                "content": {"type": "string", "description": "The document content or structured data"},
                "title": {"type": "string", "description": "Document title"},
                "lang": {"type": "string", "description": "Language code (e.g. ru, en)"},
            },
            "required": ["filetype", "content"],
        },
        handler=_handle_generate_file,
        source="native",
    ))


# Module-level singleton
tool_registry = ToolRegistry()
register_native_tools(tool_registry)
