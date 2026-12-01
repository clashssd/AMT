# История версий — AMT Chat

> **P0 plugin platform** — новые capability-модули: `process_manager`, `provider_registry`, `event_bus`, `plugin_config`, `manifest_v2`. 9-руки scoped ctx, manifest v2 + ed25519 signing, safety-пол, fault-isolation. Эталоны: `vm-workstation` (QEMU + noVNC), `llm-local` (llama-server/ollama). 64 pytest + 8 node. `docs/PLUGINS.md`.

## 1.4.1 вЂ” (2026-12-01)

### Platform
- **window-manager** refinement: ui.windows IPC window:manage (open/show/hide/close) supports a separate frameless window for plugin UIs; main window id mtm.
- **Dual-root plugin platform** hardened: extensions.py scans extensions/ + hidden uto-plugins/ catalog; list_for_api() keeps the public catalog clean, collect_contributes() aggregates both roots.
- Plugin-platform dev-guide moved out of the public tree.

### Build
- Rebuilt setup.exe + elease.zip with the latest platform changes.
## 1.4.0 — (2026-12-01)

P1 — доработка платформы плагинов (закрытие 3 архитектурных разрывов):

- **Ленивая активация (activation events)**: `manifest.activation` (event-строки `startup` / `tool:<n>` / `chat_mode:<m>` / `command:<id>` / `provider:<ns>`, default `["startup"]`). Loader разделяется на `_scan_manifests` (дёшево, без импорта backend) + `_activate` (импорт + init по событию) — старт не грузит все плагины сразу. `emit_request_event` активирует по `chat_mode` до emit.
- **Sandbox (ограничение импортов)**: `backend/ai_engine/sandbox.py` — `SandboxedModule` + `SAFE_ALLOWLIST` (json/logging/dataclasses/typing/...), реэкз-код с ограниченым `__import__` (+`__builtins__`). Включается `manifest.permissions.sandbox` — без него legacy-плагины работают как раньше. Блокирует `os`/`subprocess`/`socket` и т.д.
- **Декларативный UI (contributes)**: `backend/ai_engine/ui_contributes.py` — `UiContributes(manifest)` парсит `contributes` (commands/menus/views/configuration). Новый endpoint `GET /api/extensions/contributes` (агрегирует contributes всех активированных плагинов).
- **window-manager capability**: `ui.windows` — IPC `window:manage` (open/show/hide/close) для отдельного окна; `preload.windowManage`; main window id `amtm`.
- **security**: override `cross-spawn >= 7.1.0` (критичный CVE-2026-137199, GHSA-ghv9-86vm-4v8m).
- Тесты: 796 pytest + 21 node-группа (новые: test_activation_events, test_sandbox, test_ui_contributes, test_p1_integration). `docs/PLUGINS.md` §P1.

## 1.3.0 — (2026-12-01)

P1: lazy activation + import sandbox + declarative UI contributes.

- **Ленивая активация**: `manifest.activation` + разделение `load_extensions()` на `_scan_manifests` + `_activate` + `activate_on_event`.
- **Sandbox**: `backend/ai_engine/sandbox.py` (ограничение `__import__`, SAFE_ALLOWLIST, opt-in через `permissions.sandbox`).
- **Декларативный UI**: `backend/ai_engine/ui_contributes.py` + `GET /api/extensions/contributes`.
- `docs/PLUGINS.md` §P1, 796 pytest + 21 node.

## 1.2.0 — (2026-12-01)

Новая платформа плагинов (P0 ядро):

- **5 capability-модулей** в `backend/ai_engine/`: `process_manager.py` (spawn/exec/kill/reap, declared-binaries, caps, atexit), `provider_registry.py` (register/resolve/list_providers, swappable backends), `event_bus.py` (on/off/emit, fault isolation), `plugin_config.py` (plain JSON + Fernet-секреты, capability-gated, trace logging), `manifest_v2.py` (schema validation + ed25519 signing + engine compat)
- **9-руки scoped ctx**: `tools`, `extensions_dir`, `registry`, `log`, `process`, `config`, `agents`, `providers`, `ui`, `events` — плагин получает только те руки, что объявил в `manifest.capabilities`
- **Manifest v2**: `kind[]`, `capabilities[]`, `provides{tools,providers,ui}`, `permissions{process,network,mount}`, `requires.engine`, `signatures[]` (ed25519), `license`, `publisher`
- **Safety-пол**: `network: nat|none`, `mount: none|ro`, `caps: cpu/ram_gb/disk_gb/pool`, только DECLARED бинарники, atexit-reaping, tool handler в try/except → JSON-ошибка
- **Fault-isolation**: `init` ошибка → плагин пропускается; tool handler → JSON-ошибка модели; process crash → reap + on_exit callback
- **Эталон 1 — `extensions/vm-workstation/`**: 12 `vm_*` инструментов (provision/start/stop/destroy/exec/read_file/write_file/screenshot/snapshot/restore/list/status), `virt.qemu` provider, noVNC canvas-shell (UI-заглушка), QGA-транспорт, NAT-сеть, pool ≤ 1
- **Эталон 2 — `extensions/llm-local/`**: `generate_image_local`, `generate_video_local`, `media.local` provider, llama-server/ollama spawn, `mount: ro`, `network: none`
- **Тесты**: 64 pytest (process_manager ×6, provider_registry ×8, event_bus ×7, plugin_config ×11, manifest_v2 ×13, vm_workstation ×10, llm_local ×8) + 8 node source-checks (`test_plugins_e2e.js`). `npm test` — 772 passed, 2 skipped.
- **Документация**: `docs/PLUGINS.md` — архитектура, 9 рук, manifest v2, safety-пол, signing, secure data-channel, эталоны, платные плагины (P3–P4 spec)

Краткая, читаемая история релизов. Технический детальный changelog для
отдельных версий хранится в `backend/changelog.json` (используется
автообновлением и экраном «Справка → Апдейты»). Формат — «версия: что
изменилось», по одной строке на изменение, без эмодзи.

Версии идут от старых к новым.

---

## 1.1.49 — (2026-12-01)

Пять багов (i2i мульти-реф, провайдер-резинк, скачивание AI-картинок, regen-медиа, edit-resend) + UI-аудит CSS-слоя:

- **BUG 1 — мульти-реф i2i (N референс-картинок):** `generate_image_ref` теперь принимает массив референсов (`str | bytes | list`), `_try_edits` формирует N частей `image[]` multipart, `_try_agnes_ref` передаёт все N в `extra_body.image`. Frontend `attachedRefB64()` собирает **все** image-attachment'ы (не только первый). Tool schema: `ref_image_b64` — `["string","array"]`.
- **BUG 2 — пропадающая модель после смены провайдера:** backend `_resync_active_provider_media_defaults()` + `_active_provider_media_defaults()` вызываются в 4 endpoint'ах activate/deactivate (global + per-kind), возвращают `mediaDefaults`; frontend `_syncMediaDefaultsFromResponse()` обновляет поля image/video/audio URL+model и перезохраняет settings.
- **BUG 3 — кнопка «Скачать» на AI-картинках:** `renderMediaInText` обёртывает каждую AI-картинку в `.media-img-wrap` + hover-иконка «Скачать» (Phosphor-thin-line SVG). Backend: новый endpoint `POST /api/filegen/save` (b64 → disk → `download_url`).
- **BUG 4 — regeneration не пересылает файл:** `regenerateMessage` сбрасывает `lastAssistantMedia`, восстанавливает `_lastChatAttachments` из `_attPaths` (disk-файлы через новый `readDiskFileAsBase64`), вызывает `processGenTokens` на новом ответе, обновляет `target._media`.
- **BUG 5 — edit не авто-пересылает:** `saveMessageEdit` после сохранения определяет `shouldAutoResend` ('regen' если след. msg — assistant; 'send' иначе) и автоматически триггерит новый ответ AI.
- **UI-аудит CSS:** новый слой `ui-audit.css` — unified motion (`cubic-bezier(0.32,0.72,0,1)`), empty-state placeholders, hover/focus/disabled polish, loading spinner + skeleton, responsive guardrails (768/375), scroll-reveal stagger, `prefers-reduced-motion`.
- **Fix `cleanReply`:** при regeneration не последней assistant-сообщения `cleanReply` читал последнюю в массиве — теперь читает `target` (конкретное сообщение).
- Тесты: 6 pytest + 3 node (BUG 1), 3 pytest + 2 node (BUG 2), 4 pytest + 3 node (BUG 3), 5 node + 3 pytest (BUG 4/5). `npm test` — 707 pytest + 17 node groups, все зелёные.

## 1.1.48 — (2026-11-30)

Медиа в чате: фикс исчезновения медиа-карточек после стриминга:

- **`renderMediaInText` стирал медиа-карточки из `tool_call_result`:** при завершении стриминга `done`-хэндлер делал `container.innerHTML = ''` (через `renderMediaInText`), уничтожая медиа-карточки, добавленные во время стриминга через `tool_call_result`. Теперь после `renderMediaInText` медиа из `lastAssistantMedia` пе��ерисовываются обратно в `message-content`. Файл появляется в чате сразу, не нужно перезаходить.

## 1.1.47 — (2026-11-30)

Медиа-генерация: 403 CDN retry в чате + loading-карточка + уменьшенное превью:

- **403 CDN в чате:** `call_ai_api` — когда ответ 401/403 с HTML (CDN/Cloudflare), авто-ретрай с `/v1`-суффиксом. Provider-neutral.
- **Loading-карточка генерации:** вместо «Генерирую картинку…» — анимированная карточка (spinner + прогресс-бар + текст) в стиле приложения (CSS-переменные, тема-синхрон). Только для медиа (image/audio/video).
- **Превью меньше:** `.gen-inline-img` max-height 280px → 180px.

## 1.1.46 — (2026-11-30)

UI: ширина чат-бульона по содержимому:

- **`.message-content` не имела `width`** → flexbox stretch заполнял весь 75% контейнер независимо от длины текста. Теперь `width: fit-content` (бульон под текст) + `max-width: 100%` (кап на 75% для длинных). Примениется к `.user` и `.bot` одинаково.

## 1.1.45 — (2026-11-30)

Верхняя панель «Подключение»: фикс того же CDN-403:

- **test_connection 403 HTML → CDN:** когда `base_url` без `/v1`, Cloudflare отдаёт HTML-403 на `/chat/completions`. Раньше панель показывала «HTTP 403: <DOCTYPE html>». Теперь код детектирует HTML-403/401 и пробует `/v1`-суффикс перед тем как сдаться. Реальный JSON-403/401 от API по-прежнему auth_failed. Provider-neutral.

## 1.1.44 — (2026-11-30)

Диагностика провайдера: фикс ложного 403 от CDN/Cloudflare:

- **Diagnose 403 HTML → CDN:** когда `base_url` без `/v1`, первый кандидат `/models` отдаёт 403 Cloudflare HTML (не API-ошибка). Раньше код останавливался и показывал «HTTP 403: <DOCTYPE html>». Теперь HTML-403 от CDN → continue к следующему кандидату (`/v1/models`). Реальный JSON-403/401 от API → break (auth_failed). Provider-neutral.

## 1.1.43 — (2026-11-29)

Медиа-фиксы: i2i fallback модель + i2i bypass в /api/media/generate + note отображение:

- **BUG A — i2i fallback reuse i2i model:** когда i2i не поддерживается (404/unsupported), text2img fallback использовал ту же i2i-модель (kontext и т.п.) → text2img тоже падал → картинки не было вообще. Теперь fallback переключается на `_FB_IMAGE_MODEL` (generic text2img модель) — картинка генерируется.
- **BUG B — note inconsistency:** 405-GET fallback в i2i-пути не ставил note "i2i not supported". Теперь note ставится во всех fallback-ветках.
- **i2i bypass в /api/media/generate:** когда `kind=image` + `ref_image_b64`, обход `generate_media` facade → прямой вызов `generate_image_ref` (корректный i2i + fallback + note).
- **Note display in renderGenInChat:** frontend показывает ⚠ note под картинкой, когда backend сообщ��ет о fallback'е i2i→text2img.
- **Provider-neutral:** все фиксы работают для любого провайдера. Без хардкода моделей/URL.

## 1.1.42 — (2026-11-29)

Медиа-фиксы: карточки с кликом-открыть + fallback-инжекция [[GEN]] + note-сигнализация i2i→text2img:

- **Карточка картинки в tool_call_result:** `<img>` без обработчика клика — картинка видна, но открыть в оверлее нельзя, нет кнопки «🔍 Открыть». Теперь: cursor:pointer, click → openMediaOverlay, ошибка загрузки → fallback-ссылка, кнопка «🔍 Открыть».
- **renderPersistedMedia:** те же кнопки/клик-открыть для картинок, восстановленных из истории (msg._media).
- **Note i2i→text2img:** когда провайдер не поддерживает image-to-image, backend генерирует из текстового prompt и возвращает `note` в tool result JSON. Фронт рендерит ⚠ warning под картинкой.
- **Dead code в `_handle_generate_video`:** удалён недостижимый дубли��ующий блок `if _url: return ...` после return.
- **[[GEN]] auto-injection fallback:** LLM иногда галлюцинирует «Готово» без вызова generate_image tool. Теперь backend автоматически дописывает `[[GEN:image|1:1|<user_prompt>]]` в ответ, если: tool не вызван + [[GEN]] нет + пользователь приложил картинку + ответ содержит image-words. Фронт processGenTokens подхватывает, извлекает ref из attachments, генерирует через /api/media/generate.
- **Provider-neutral:** все фиксы работают для любого провайдера. Без хардкода моделей/URL.

## 1.1.41 — (2026-11-29)

Медиа-провайдер: provider-neutral фикса (не хардкод под одну модель):

- **Пустой model в POST body:** `media.py` — все 5 вызовов (`_try_text2img`, `_try_agnes_ref`, `_try_edits`, `generate_image_ref`, `check_capability`) отправляли `"model": ""` (пустой) → провайдер 400 "model: Too small". Теперь ключ `model` включается в body **только если** он не пустой — провайдер подставляет свою дефолтную модель.
- **Size aspect→pixels:** `tool_registry._handle_generate_image` передавал `size="1:1"` (aspect ratio) → Pollinations 400 "size must be auto or WIDTHxHEIGHT". Теперь конвертация: `1:1`→`1024x1024`, `16:9`→`1024x576`, `9:16`→`576x1024`, `4:3`→`1024x768`, `3:4`→`768x1024`. Если уже `WxH` формат — pass-through.
- **Diagnose list/dict:** `providers_diagnose` делал `data.get("data", [])` → крашился на провайдерах, где `/v1/models` возвращает **bare list** `[...]` (не `{"data":[...]}`). Теперь обрабатывает оба формата + bare-string items.
- **System-prompt [МЕДИА-ИНСТРУМЕНТЫ] усилен:** 5 правил — (1) не говорить "готово" без tool, (2) i2i → `ref_image_b64` авто-заполняется бэкендом, (3) text2img → ref не нужен, (4) ждать результат tool перед описанием, (5) при ошибке tool — сообщать ошибку, не галлюцинировать.
- **Debug log:** `TOOL_CALL: <name> args=<...>` — для диагностики почему LLM не вызывает tools.
- **Provider-neutral:** все фикса работают для любого OpenAI-совместимого провайдера (Pollinations, Agnes, OpenAI, локальные). Без хардкода моделей.

## 1.1.40 — (2026-11-29)

Markdown-картинки с bare filename + i2i через референс:

- **Markdown `![](bare.png)` не рендерился:** LLM писал `![]розовая шапка](90cc2c2639ed_gen_image.jpg)` — regex `markdownToHtml` требовал `https://` или `/`-префикс, bare filename не парсился → видно голый текст. Теперь regex парсит bare media-filenames (`.png/.jpg/.mp4/.mp3` и т.д.) и преобразует в `/api/files/<имя>` — картинка/видео/аудио рендерятся как карточки.
- **i2i (image-to-image):** backend уже инжектит `ref_image_b64` из attachments (`_clean_ref_base64`, main.py line 1858) — если LLM вызывает `generate_image` без `ref`, бэкенд автоматически подставляет b64 первого image-вложения. System-prompt блок `[МЕДИА-ИНСТРУМЕНТЫ]` напоминает LLM про `ref_image_b64` для i2i.

## 1.1.39 — (2026-11-29)

Медиа-файлы сохраняются на диск, LLM принуждён вызывать tools:

- **WS-payload 2МБ → 50 байт:** `generate_image/audio` при b64-ответе провайдера делали data-URI на 2-4МБ в JSON WS-сообщении (Электрон мог уронить фрейм). Теперь b64 сохраняется в `FILES_DIR` (backend/files), WS несёт имя файла, фронт строит `/api/files/<имя>`.
- **LLM не вызывал media tools:** LLM говорил «готово, вот файл» но НЕ вызывал `generate_file`/`generate_image` — не было инструкции. Добавлен блок `[МЕДИА-ИНСТРУМЕНТЫ]` в system prompt: «ОБЯЗАТЕЛЬНО вызови tool. НЕ говори готово без tool-call».
- **FILES_DIR несовпадение:** `tool_registry._files_dir()` = `../FILES_DIR` (заглавные), `main.py FILES_DIR` = `files` (строчные). Теперь оба = `AMT_FILES_DIR` или `backend/files`.
- **Фрон��енд:** `kind=image/audio` с именем файла (не URL/data-URI) рендерятся через `/api/files/<имя>` (стриминг + persist).

## 1.1.38 — (2026-11-29)

Медиа не теряется в чате:

- **Карточка создаётся если running нет:** WS `tool_call_result` раньше искомой `.running`-карточки не находил — и молча пропусквал рендер медиа (картинка/файл/видео/аудио). Теперь создаёт `.done`-карточку — медиа ВСЕГДА рендерится.
- **Fallback-ссылка вместо «не загрузилась»:** `<img onerror>` молча скрывал картинку. Теперь при ошибке загрузки — кликабельная ссылка «🖼️ Открыть картинку (ссылка)».
- **LLM помнит медиа:** `historyForApi` слал LLM только `{role, content}` без `msg._media`. На следующем ходе LLM не видел сгенерированную картинку. Теперь в ассистентский контент дописываются `[Сгенерировано: картинка → URL]` — LLM знает, ��то медиа уже показано.

## 1.1.37 — (2026-11-29)

Три фикса медиа/диагностики:

- **Видео (длина):** `generate_video` передавал длительность провайдеру с суффиксом (`"5s"`), из-за чего агнес отвечал `400 "seconds must be a number"`. Теперь `_gen_video_body` + агнес-fallback снимают хвост `s`/`S` — на провайдера уходит чистое число (`"5"`).
- **Файлы (карточка скачивания):** `generate_file` возвращал `{stored_name, filename, preview}` без `{type:'media', kind:'file', data}`, из-за чего сгенерированный файл **не превращался** в кликабельную карточку «Скачать файл» в чате (оставался голый текст). Теперь backend отдаёт `{type:'media', kind:'file', data:<имя файла>}`, фронт (стриминг + persist) строит download-ссылку `/api/files/<имя>`.
- **Диагностика (двойной /v1/v1):** эндпоинты диагностики (Chat/Картинки/Аудио) показывали `/v1/v1`, когда пользователь ввёл base_url уже с `/v1`. Нормализация: хвостовой `/v1` снимается → bare host, `v1_base` содержит ровно один `/v1`. Тест `test_no_double_v1_in_endpoints`.

## 1.1.36 — (2026-11-29)

Плашка диагностики в цвет тем + скрытие битых картинок:

- Плашка диагностики (секция «Подключение») теперь синхронна с текущей темой: фон, карточки, статусы и кнопки используют токены темы (`--glass-bg-2`, `--card-bg-2`, `--glass-border`, `--theme-blur`, `--shadow-md`), а не жёстко заданные тёмные цвета. Светлая/тёмная тема рендерят её в цвет приложения.
- Битые/галлюцинированные картинки в чате больше не показывают сломанную иконку: markdown-`<img>` и медиа-превью инструментов имеют `onerror`-скрытие (сломанный img исчезает / заменяется подписью «Картинка не загрузилась»).
- Логогенерации: структурированные логи (JSONL) пишут tool-calls генерации (generate_image/video/audio) через `log_tool_call` — события генерации видны в просмотрщике логов.
- Дизайн прогнан через дизайнер-скилл: стеклянные карточки, тонкие линии, плавные cubic-bezier переходы, без эмодзи (SVG-иконки).

## 1.1.35 — (2026-11-29)

Автоматическое дожидание видео-задачи (async-провайдеры):

- Когда провайдер видео отдаёт задачу (task_id) без готового URL (агнес и другие асинхронные), обработчик сам опрашивает задачу до появления URL (до 90 с, интервал ~18 с) и подставляет готовое видео в превью `<video>` в чате.
- Опрос в отдельном потоке (`asyncio.to_thread`) — не блокирует event loop; остальной чат/стриминг работают.
- Ошибка задачи → `{type:'error', code:'video_task_failed'}`; таймаут → task-хэндл с заметкой. Provider-neutral.
- Тесты: polling до completion + failed task.

## 1.1.34 — (2026-11-29)

Медиа-превью в чате + фикс сворачивания закреплённых:

- generate_image/video/audio возвращают {type:'media', kind, data} — фронтенд рендерит превью inline (img/video/audio карточка в tool-call).
- Видео: URL → <video>; async task → note с task_id. Аудио: b64 → data-URI → <audio controls>.
- Ошибки: {type:'error', error, code} → ⚠️ карточка.
- Фикс кнопки сворачивания закреплённых: listener добавлялся на каждый renderPinned() → при чётном числе рендеров не работала. Теперь добавляется один раз.

## 1.1.33 — (2026-11-29)

Fix expandable pipeline in task detail:

- Pipeline-шаги в Task Detail теперь реально раскрываются по клику. Батс был в селекторе `.td-pipeline-step.expanded` (class 'expanded' не добавлялся) → заменён на `.td-pipeline-step`.

## 1.1.32 — (2026-11-29)

Flush-style override inputs:

- Поля override (Base URL + API Key) в панели диагностики: от boxed → flush (прозрачный фон, нижняя граница, акцент при фокусе).

## 1.1.31 — (2026-11-29)

Выбор автозаполнения + glass stat-карты + фикс ключа + очистка журнала:

- 4 кнопки автозаполнения в диагностике: Коддинг / Чат / Медиа / Всё — каждая заполняет только свои поля.
- Серые stat-карты переделаны в премиум glass (backdrop-filter, hover-подъём, tabular-nums).
- Фикс «Ключ: None» в деталях таска (backend + frontend фильтр).
- Кнопка «Очистить журнал инструментов» (Settings → Инструменты) с подтверждением.
- Бэкенд: POST /api/tools/log/clear + ToolSandbox.clear_log().

## 1.1.30 — (2026-11-29)

Премиум-дизайн панели диагностики + проверка другого ключа/ссылки + перенос поля Модель:

- Панель «Диагностика провайдера» полностью переработана: double-bezel (внешний кожух + внутренний корпус), SVG-иконки вместо эмодзи, кастомные cubic-bezier анимации, capability-точки, method-бейджи (POST/GET), scrollable model list.
- Новая функция «Проверить другой ключ/ссылку»: независимые Override поля (Base URL + API Key) — можно проверить любой другой ключ/endpoint без изменения основных полей формы.
- Поле «Модель» (id=model) перенесено со страницы «Модель и параметры» на страницу «Подключение». Все остальные параметры (Max Tokens, Context Window, Top P, Temperature и т.д.) остались на своей странице.
- Новый CSS: `frontend/css/providers-diagnose.css` (все классы `.pxd-*`, премиум-дизайн, responsive 768px).

## 1.1.29 — (2026-11-29)

Диагностика провайдера + автозаполнение медиа-настроек:

- Панель «Диагностика провайдера» на странице Подключение: Base URL + API Key → «Диагностировать» → статус, модели, endpoints, рекомендации.
- Кнопка «⚡ Заполнить автоматически» заполняет все медиа-поля (image/video/audio Key/BaseUrl/Model + voice) + base_url + chat model. Coding не трогает.
- Бэкенд `POST /api/providers/diagnose`: матчит providers.json по host, live /v1/models + fallback, строит endpoints + recommended. Provider-neutral.
- Детальные ошибки: 401/403/404/timeout/unreachable — что именно не так.

## 1.1.28 — (2026-11-29)

Расширение умного автопереключения: 404 теперь тоже переключает на GET-метод (Pollinations-совместимо):

- В 1.1.27 автопереключение (POST → GET) срабатывало только при `405 METHOD_NOT_ALLOWED`. Но некоторые провайдеры (Pollinations для hosted-моделей типа `flux`) возвращают **404** «Oh no, there's nothing here» при POST `/v1/images/generations` — и 1.1.27 это не ловил.
- Теперь условие: `status in (405, 404)` → приложение автоматически пробует GET-метод (`GET /image/{prompt}?model=...`, `GET /video/{prompt}?model=...`, `GET /audio/{text}?voice=...`).
- Provider-neutral: решение по коду ответа, без хардкода имён провайдеров. 9 тестов зелёные.

## 1.1.27 — (2026-11-29)

Фикс генерации медиа: 3 бага + умное автопереключение методов при 405 (provider-neutral, без хардкода под конкретные провайдеры):

- **Баг: видео без модели → 404.** При пустой модели видео в тело запроса подставлялся литерал `"video"` (не имя модели, а просто слово) → провайдер отвечал 404 model_not_found. Теперь поле `model` не отправляется, если модель не задана — провайдер использует свою дефолтную.
- **Баг: аудио без модели → 400.** Пустая строка в поле `model` при генерации аудио → 400. Теперь пустая модель не отправляется как бред.
- **Баг: `generate_file` (xlsx/docx) требовал медиа-ключ.** Файловый генератор — это **локальная** генерация (python-docx/openpyxl), она не вызывает API провайдера. LLM ошибочно думала, что это медиа-инструмент. Теперь LLM не путает их (по описанию тулзы).
- **УМНОЕ АВТОПЕРЕКЛЮЧЕНИЕ ПРИ 405.** Если POST-запрос (OpenAI-совместимый) отклонён провайдером с `405 METHOD_NOT_ALLOWED`, приложение **автоматически** пробует альтернативный GET-метод того же провайдера с теми же параметрами:
  - Картинки: `GET {base}/image/{prompt}?model=...&size=...`
  - Видео: `GET {base}/video/{prompt}?model=...&duration=...&aspect_ratio=...`
  - Аудио: `GET {base}/audio/{text}?model=...&voice=...`
  - Работает для **любых** провайдеров, у которых GET-методы принимают те же параметры. Provider-neutral: решение принимается по коду ответа (405 → GET), не по имени провайдера.
- **9 новых тестов** (test_media_405_fallback.py) + подтверждено 76 media/provider/registry/i2i тестов.

## 1.1.26 — (2026-11-29)

Аудит между чатами (по жалобе пользователя: «кодинг и чат объединяются» + «не запоминает картинки/файлы»). Нашены и исправлены 2 реальных бага:

- **Баг A — «кодинг и общий чат сливаются»:** в одном приложении был **общий** указатель текущего чата (`currentChatId`) для обоих экранов «Чат» и «Код». При переключении экранов `showPage` авто-подставлял последний видимый чат этой поверхности, сбивая указатель другого экрана. Теперь у **каждой поверхности свой** запомненный текущий чат (`currentCodingChatId` в SecureStore): переключение «Код» → «Чат» больше не переезжает на чужой чат. Коддинг-чаты и общие чаты ведутся раздельно.
- **Баг B — «сгенерированные картинки/видео/аудио/файлы не запоминаются»:** результат инструментов `generate_image/video/audio/file` рисовался только в DOM-карточку и **никогда не сохранялся в историю сообщения** — при перезагрузке чата медиа исчезало. Теперь при получении `tool_call_result` типа media результат пишется в `msg._media` и сохраняется вместе с сообщением; при загрузке чата `renderMessages` перерисовывает `_media` как карточки (img/video/audio/file).
- **Не баг (по дизайну):** кодинг-чат **не** имеет медиа-инструментов — это намеренно (кодинг-чат предназначен для кода, не для генерации картинок). `_build_coding_request_registry` уберает медиа-тулзы в кодинг-режиме по проекту.
- **500 «Failed to reach upstream»:** не баг кода — временные сбои agnes-хаба (агрегатор). Уже смягчён усиленным retry (5×/6-15 с) в 1.1.25. Перезапуск приложения + свежий билд решает «кладёт бекенд» (убитый sidecar-процесс, не source-баг).

## 1.1.25 — (2026-11-29)

**i2i: усиленные ретраи (5×), чтобы перекрыть длинные сблипывания agnes-хаба**

- `media._run_ref` + text2img fallback: ретраи увеличены с 3 до **5 попыток**, backoff `2.0*attempt` → `3.0*attempt` (6с, 9с, 12с, 15с ≈ **42-секундное окно**), чтобы перекрыть длительные blip'ы агрегатора agnes на i2i.
- Ретраи по-прежнему только по тексту ошибки (**provider-neutral**), без хардкода под агнес.
- **Подтверждено live**: прямой вызов `media.generate_image_ref` с реальным фото кота → `ok:True`, реальный URL i2i (`platform-outputs.agnes-ai.space/images/i2i/...`). Полный путь приложения (WS tool-calling) корректно: LLM видит реф, и при маленьком/не-фото тестовом изображении предлагает alternatives (поведение модели, а не баг кода).

## 1.1.24 — (2026-11-29)

- FIX: i2i — ретраи транзитных 500 «Failed to reach upstream» (agnes-хаб). `media.generate_image_ref` теперь повторяет ref-путь (edits + agnes extra_body) до 3 раз с backoff, прежде чем показать ошибку пользователю.
- `_is_transient` уточнён: ретраим ТОЛЬКО явные агрегатор-транзитные сообщения («Failed to reach upstream», «retry later», 502/504); НЕ ретраим 4xx/404/503 «нет endpoint» — это «провайдер не поддерживает», и мы честно падаем в text2img fallback.
- text2img fallback тоже ретраится при транзитных 500/502/504. Если ref-путь после ретраев всё ещё транзитный — НЕ падаем молча в text2img (потеря i2i), а показываем ошибку агрегатора.
- Provider-neutral: ретраи только по тексту ошибки. Новый regression-тест `test_transient_upstream_500_is_retried`. 25 i2i/media/registry тест зелёный.

## 1.1.23 — (2026-11-29)

- FIX: i2i — чат-модель больше не утекает в медиа-поле. При пустом dedicated `imageModel`/`videoModel`/`audioModel` модель остаётся пустой (не падает на чат `ss.model`), чтобы active provider's `default_image_model` (например `agnes-image-2.1-flash`) подставил реальную медиа-модель.
- Provider layer теперь применяет `default_image_model`/`default_video_model` **безусловно** (пока model пуст), даже если key уже задан — раньше слой пропускался, когда key был не пуст, и chat model утекал в медиа-запрос → 400 «Model agnes-3.0-flash is a chat model. Use /v1/chat/completions».
- Исправлено: i2i через provider и через media-настройки (оба пути). Теперь уходит `agnes-image-2.1-flash`, а не `agnes-3.0-flash`.
- Обновлён `test_media_cfg_image_falls_back_to_global` (аппрув старого buggy-поведения) + 2 новых regression-теста. 71 media/provider/registry/i2i тест зелёный.

## 1.1.22 — (2026-11-29)

- FIX: `PROVIDERS_FILE` теперь обёрнут в `os.path.abspath(...)` — относительный env `AMT_PROVIDERS_FILE` больше не приводит к `backend\backend\providers.key` (FileNotFoundError). `ProviderStore.key_file` корректно ложится в каталог `providers.json` даже при запуске из произвольного cwd.
- Новые regression тесты: `tests/test_providers_file_abspath.py` (abspath normalization + key_file no double dir).

## 1.1.21 — (2026-11-29)

- i2i (image-to-image): нормализация `ref_image_b64` ДО b64-операций — raw bytes кодируются в b64, data-URI prefix снимается, пробелы/переносы удаляются. Устранён баг «Incorrect padding».
- Подтверждено live: agnes-хаб принимает И raw base64 И data-URI в `extra_body.image` — теперь любой формат работает.
- Новые regression тесты: `tests/test_media_i2i_ref_normalization.py`.

## 1.1.20 — (2026-11-29)

- Per-kind активные провайдеры: можно активировать разных провайдеров для картинок/видео/аудио одновременно (`activeByKind`).
- 3 отдельных поля моделей в форме провайдера (default_image_model / default_video_model / default_audio_model).
- `ProviderStore.get_active(kind)` — per-kind resolution с fallback на global activeId.
- `tool_registry._media_cfg(kind)` вызывает `get_active(kind)` — per-kind credentials.
- MCP media creds учитывает per-kind active providers.
- Новые REST: POST /api/providers/{id}/activate/{kind} + POST /api/providers/deactivate/{kind}.
- UI: per-kind toggle (IMG/VID/AUD) в каждой карточке + badges.
- Регресс-тест: test_per_kind_active_provider.

## 1.1.19 — (2026-11-29)

- ProviderStore: устранена рассинхронизация in-memory/disk для api_key_enc — аксессоры (list_public/get_active/get) теперь вызывают _refresh() (re-read с merge), валидный ключ больше не теряется после save() round-trip или settings reload.
- Добавлены _refresh() + _records() хелперы; __init__ использует merge=False, accessors используют merge=True (preserves in-memory keys).
- Новый regression test: test_provider_key_survives_reread (add → list_public ×2 → get_active).
- Live verification: app launched hidden (backend :8009), all paths verified with agnes key — chat, i2i, text2img, video (quota), MCP media creds. 2 bugs found & fixed (facade /v1/v1 double-suffix + MCP creds from active provider).
- 65 media/registry/provider тестов зелёные.

## 1.1.18 — (2026-11-29)

- Добавлено 13 базовых шаблонов провайдеров в providers.json: OpenAI,
  Anthropic, Google, Agnes (с фиксированными default_image_model=
  agnes-image-2.1-flash, default_video_model=agnes-video-2.5), Mistral,
  Replicate, Stability AI, fal.ai, HuggingFace, xAI, ElevenLabs, Luma,
  Runway, Custom.
- Каждый провайдер имеет поле icon (SVG-иконку): созданы 13 кастомных
  SVG-иконок в стиле приложения (frontend/assets/provider-icons/).
- Полный визуальный редизайн раздела «Провайдеры (медиа)»: премиальный
  card-based UI с иконками, capability-бейджами, dialect-чипами,
  подсветкой активного провайдера, hover-эффектами, плавными анимациями
  (frontend/css/providers-med.css).
- Полный CRUD в UI: добавление, редактирование (с заполнением полей),
  удаление, ак��ивация/деактивация провайдеров. Форма редактирования
  заполняется данными существующего провайдера.
- Добавлено поле icon в ProviderStore и ProviderIn.
- Все 63 media/registry/provider теста зелёные.

## 1.1.17 — (2026-11-29)

- Новый раздел «Настройки → Провайдеры (медиа)»: быстро добавлять любые
  провайдеры по шаблону (имя, base_url, API-ключ, модель, capabilities
  image/video/audio, dialect-флаги extra_body_ref/v1_suffix/return_base64/
  videos_mode_body/agnesapi_poll/stt/xi_api_key, default_voice и
  default_*_model). Активный провайдер выбирается в списке и автоматически
  используется медиа-слоем.
- Активный провайдер как fallback для медиа-инструментов: в
  tool_registry._media_cfg добавлен слой — если дедичированные
  imageKey/videoKey/audioKey и глобальный apiKey пусты, берутся
  ключ/адрес/модель активного провайдера (по capability). Ключ шифруется
  Fernet (providers.json, providers.key 0600).
- Provider-neutral dialect: media.py resolve_dialect(base_url) читает
  dialect активного провайдера из providers.json (приоритет), затем
  конфиг-хинты, затем встроенный auto-detect (agnes/elevenlabs). 5
  жёстко-заточенных is_agnes/is_eleven мест заменены резолвером — новый
  провайдер подключается только конфигом/шаблоном, без правки кода.
- Сидирован провайдер agnes (https://apihub.agnes-ai.com, caps image+video,
  agnes dialect). Генерация через него — 100% provider-neutral.
- MCP-генерация тоже подхватывает активного провайдера: нативные
  media-инструменты (generate_image/video/audio/file) и MCP media preset
  совместно используют path _media_cfg — отдельной MCP-логики не нужно.
- REST /api/providers (GET/POST/PUT/DELETE + /{id}/activate + /deactivate),
  Settings.active_provider, UI list+form (frontend/js/providers-med/). 4
  regression-теста (tests/test_provider_store.py). 63 media/registry/provider
  теста зелёные.

## 1.1.16 — (2026-11-29)

- Генерация медиа (image-to-image): устранён ложный 400
  «extra_body.image is not a valid image base64» на agnes-хабах. Протокол
  agnes валидирует `extra_body.image` как «публичный http(s) URL или валидный
  image base64» и отклонял data-URI с префиксом `data:`. Теперь в
  `extra_body.image` отправляется чистый base64 без префикса (обёртка
  снимается дефensively перед вызовом). Стандартный путь
  `/images/edits` (OpenAI-совместимый multipart) не изменён — чистый base64
  применяется только к запасному agnes-диалекту.
- 1 новый regression-тест (tests/test_media_tool_registry.py):
  extra_body.image в agnes-фолбэке — не data-URI, а raw base64.

## 1.1.15 — (2026-11-28)

- Медиа (tool-calling): устранён ложный 400 «Model agnes-3.0-flash is a chat
  model. Use /v1/chat/completions». Когда активный чат-ключ (из 1.1.14)
  использовался как fallback для `generate_image`/`video`/`audio`, LLM-чат-модель
  ошибочно передавалась в `/images/generations` как медиа-модель и провайдер
  её отклонял. Теперь чат-модель НЕ наследуется медиа-инструментами: медиа-модель
  остаётся dedicated (imageModel/videoModel/audioModel) или global (model), либо
  пустой — тогда провайдер сам выберет дефолт.
- Fallback chat base + chat key (no_key-фикс из 1.1.14) сохранён — только
  chat-модель отключена от медиа-слоя.
- 2 новых regression-теста в tests/test_media_active_key_fallback.py
  (чат-модель не доходит до media-слоя; dedicated imageModel доходит).

## 1.1.14 — (2026-11-28)

- Медиа (tool-calling): устранён ложный `no_key` при генерации картинок/видео/
  голоса, когда пользователь работает через мульти-ключ (keys.json) или
  сессионный ключ, у которого отдельный image-ключ не вынесен. Раньше
  `generate_image` возвращал `{"ok":false,"code":"no_key"}` (хотя ключ чата
  явно работал — модель успешно делала tool-calling), и слабая модель затем
  объясняла текстом, почему не может сделать image-to-image, вместо того чтобы
  сгенерировать картинку. Теперь активный чат-ключ (тот, которым модель уже
  успешно делает tool-calling) фиксируется как ПОСЛЕДНИЙ fallback медиа-
  инструментов: dedicated ключ (imageKey и др.) > global ключ (apiKey) > активный
  чат-ключ. Активный base чата приоритетнее generic baseUrl, когда dedicated
  base не задан (LLM-chat endpoint не обязан уметь /images/generations).
- Регрессия: 4 новых теста в tests/test_media_active_key_fallback.py
  (чат-ключ как fallback; dedicated ключ победнее; fallback для video/audio;
  dedicated base не перетирается). Все 64 media/registry теста зелёные.

## 1.1.13 — (2026-11-28)

- Медиа: provider-neutral «второй проход». Код больше не хардкодит
   конкретные хосты/диалекты провайдеров — подсказки провайдеров
   (host-хиты) читаются из конфига: env AMT_PROVIDER_HINTS, файл
   provider_hints.json, иначе встроенный дефолт (только для
   совместимости). Новый провайдер подключается конфигом, а не
   правкой исходников.
- Медиа: image-to-image — честный fallback. Если провайдер НЕ умеет
   редактировать изображение по локальному референсу (нет /images/edits,
   или extra_body требует публичный URL), приложение генерирует
   картинку по текстовому промпту и явно говорит об этом в note, а не
   падает с 400/500. Это исправляет «измени X на фото» у провайдеров,
   у которых image-to-image по data-URI недоступен.
- Медиа: генерация видео — provider-neutral (standard-first). Сначала
   стандартный /v1/videos/text2video для любого провайдера; диалект
   провайдера (из конфига) — только fallback при ошибке. Мultipart для
   video2video собирается вручную, без urllib3 (он не в зависимостях).

## 1.1.12 — (2026-11-28)

- Генерация картинок (image-to-image) теперь **provider-neutral** и работает с
  любыми провайдерами, а не только с агнес: основной путь — стандартный
  OpenAI-совместимый `/images/edits` (multipart). Специфичный для agnes
  протокол (`extra_body.image`) используется только как запасной вариант для
  auto-опознанного agnes-хаба. Ранее ref у не-agnes провайдера падал с 400.
- Убрано скрытое зависимость от urllib3 (не было в requirements): multipart-тело
  для `/images/edits` теперь собирается вручную — код больше не падает там, где
  urllib3 не установлен.
- Добавлен ретрай при транзитных ошибках провайдера («Failed to reach upstream»,
  5xx): после неудачного /images/edits или agnes-запроса делается одна повторная
  попытка через 2 секунды.
- Регрессия: 2 новых теста (provider-neutral ref идёт в /images/edits; agnes
  fallback в extra_body при ошибке edits). Итого 64 media-теста зелёные.

## 1.1.11 — (2026-11-28)

- Закреплённые сообщения: теперь можно закреплять ответы ИИ (не только свои)
  — кнопка «Закрепить» появилась и под ответами ИИ, в стиле приложения.
- Лента «Закрепленные» стала сворачиваемой: кнопка ▼/▶ в заголовке прячет и
  раскрывает список закреплённых сообщений.
- Переход к сообщению: клик по карточке в ленте закреплённых плавно скроллит
  к этому сообщению в чате и коротко подсвечивает его.

## 1.1.10 — (2026-11-28)

- Генерация медиа через tool-calling: устранён краш «missing 1 required positional
  argument: 'prompt'» и ложный «no_key». Слабые модели иногда вывезли tool-call
  generate_image/generate_video/generate_audio без prompt/text, либо присылали
  null и числа-как-строки. Теперь ToolRegistry.execute() нормализует аргументы
  по схеме (подставляет default, выпиливает null и неизвестные ключи, коэргит
  типы), а обработчики медиа возвращают честный отказ no_prompt/no_text вместо
  TypeError. Для generate_image без prompt подставляется текст сообщения
  пользователя как fallback (зеркалит авто-подстановку [[GEN]]), чтобы
  генерация по референсу не падала.
- Регрессия: 8 новых тестов в tests/test_media_tool_registry.py (нормализация
  аргументов + no-prompt guard), 20 тестов файла зелёные.

## 1.1.9 — (2026-11-28)

- Image-to-image через tool-calling: исправлен 400-краш «extra_body.image must
  be a public http(s) URL or valid image base64». Модель в tool-calling режиме
  сама передаёт ref_image_b64, но часто присылает markdown-обёртку
  (![...](data:image/png;base64,...)) или обрезанный data-URI — из-за чего
  media.generate_image_ref двойно оборачивал мусор и провайдер отвечал 400.
  Теперь новый помощник _clean_ref_base64 вычищает/валидирует base64
  (берёт из аргумента модели, либо из встроенного data-URI в сообщении,
  либо читает прикреплённое фото на диске) и подставляет чистый b64 перед
  вызовом generate_image_ref — либо полностью отключает ref, если чистых
  байтов нет. 13 регрессионных тестов.

## 1.1.8 — (2026-11-28)

- Генерация медиа: ключ/адрес/модель теперь не дают ложного `no_key`, если
  вы ввели ключ в настройках, но процесс его ещё не увидел. Когда ключ пуст,
  `_media_cfg` перечитывает сохранённые настройки с диска (load_persisted_settings)
  — то есть сохранённый в UI ключ работает без перезапуска приложения.
- Регрессия: 6-й тест в tests/test_media_tool_registry.py фиксирует
  «перечитывание на пустом ключе» (reload-ветка).

## 1.1.7 — (2026-11-28)

- Генерация медиа через tool-calling: исправлен краш `generate_image` →
  «'dict' object has no attribute 'rstrip'». Обработчики инструментов в
  tool-calling режиме (по умолчанию включён) передавали в media.generate_*
  словарь настроек позиционным аргументом, который связывался с base_url,
  а затем .rstrip() падал на dict. Теперь ключ/адрес/модель/прокси читаются
  из настроек (_media_cfg) и передаются именными аргументами — генерация
  фото/видео/аудио через инструменты снова работает (включая image-to-image
  по референсу: generate_image_ref).
- Регрессия: 5 тестов tests/test_media_tool_registry.py зафиксировали, что
  base_url в media.generate_* — строка, а не словарь.

## 1.1.6 — (2026-11-28)

- Критический фикс: ИИ реально видит прикреплённые фото и файлы (Ctrl+V и
  скрепка). Ранее глобальный список вложений очищался ДО загрузки на бэкенд,
  поэтому `uploadAttachments()` обрабатывал пустой массив и ни один файл не
  попадал в папку вложений — байты не доходили до модели, и она отвечала
  «не вижу фото». Теперь в sendMessage() передаётся отобранный срез
  `_filesForThisMessage` (созданный до очистки), и файлы реально
  загружаются на бэкенд.

## 1.1.5 — (2026-11-28)

- Вложения: ИИ снова реально видит фото и файлы, прикреплённые через
  Ctrl+V и через скрепку. Фото/файл больше не теряется, если сохранённый
  абсолютный путь устарел (приложение пересобрано/перемещено) — бэкенд
  теперь перерезолвит имя файла по актуальной папке вложений (включая
  тайм-префикс {ts}_{name}), а не молча выбрасывает вложение.
- Вложения: пустой или «octet-stream» MIME больше не превращает картинку в
  плейсхолдер — тип угадывается по расширению на фронтенде (при вставке и
  загрузке) и на бэкенде, поэтому фото попадает в vision-ветку и ИИ видит
  пиксели.
- Анти-галлюцинация: если ни одно изо��ражение НЕ удалось встроить (нет
  пиксельных данных), но пользователь ссылается на фото/файл, модель
  получает явную подсказку не выдумывать содержимое и попросить повторно
  прикрепить файл (исправлен случай, когда на XLSX ИИ описывал несуществующее
  фото).
- Перегенерация: для старых сообщений без сохранённых путей теперь
  резолвятся реальные вложения по именам (POST /api/files/resolve), а не
  отправляются голые строки.

## 1.1.4 — (2026-11-28)

- Перегенерация ответа: больше нет ошибки «1 validation error» —
  фронтенд отправляет вложения как словарь {path, filename, mime_type},
  а не голые имена; бэкенд также теперь терпимо резолвит строковые
  вложения по FILES_DIR (включая тайм-префикс {ts}_{name}).
- Перегенерация: под ответом ИИ теперь появляются стрелки навигации по
  версиям (ранее предыдущий ответ терялся — target.content обнуляли до
  того, как записать его в _versions).
- Вложения: ИИ снова видит фото и файлы при перегенерации и на старых
  сообщениях (сохраняется точный путь _attPaths при отправке;
  /api/files/resolve резолвит имена в пути).
- Редактирование сообщения: новые файлы, добавленные при правке, реально
  загружаются на бэкенд (uploadSingleFile) и сохраняются в _attPaths;
  кнопка «X» теперь удаляет файл по имени, а не по устаревшему индексу.
- Файлы в сообщении: добавлено GET /api/files/{name} — превью-карточки
  файлов пользователя больше не падают на 404.
- Vision: даже в tool-calling режиме модель получает короткую подсказку,
  что изображения встроены и она их видит.
- Медиа-анализ: ИИ видит **все** типы вложений — фото, видео, аудио и
  обычные файлы. Видео разбирается в base64-кадры (видит картинку), аудио —
  в транскрипт (STT), файлы — в текст/картинки. Если MIME пустой или
  «octet-stream», бэкенд угадывает тип по расширению (видео/аудио/картинка
  попадут в правильную ветку и ИИ их увидит, а не получит плейсхолдер).

## 1.1.3 — (2026-11-28)

- Вложения: картинки больше не обрезаются — base64 data-URL проходит
  целиком, модель видит фото (ранее обрезка на 120 000 символов ломала
  регулярку встраивания и ИИ видел только имя файла).
- Вложения: аудио/видео и PPTX тоже пропущены из текстовой обрезки — их
  output содержит base64-кадры/транскрипт, обрезка которых ломала
  встраивание image_url.
- PPTX: слайды теперь растеризуются в PNG и показываются модели (не
  только текст). Движок: PowerPoint COM (если установлен Office) →
  LibreOffice headless (soffice/libreoffice на PATH или в
  `AMT_DATA_DIR`) → fallback на текст. До 200 слайдов, каждый PNG до 8 МБ.
- PPTX: `media_understanding.render_pptx_slides(path)` — публичная
  функция, возвращает список PNG-байтов; тестируема.

- MCP: метод `MCPManager.ensure_connected(server_id)` — гарантирует живую
  сессию перед вызовом инструментов (используется в `main.py` и
  `command_engine.py`); до этого отсутствовал, и включение сервера через
  `/api/mcp/servers/{id}/enable` падало с `AttributeError`.
- MCP: синхронная точка входа `command_engine.execute_command_request`
  корректно запускает корутину `ensure_connected` — `asyncio.run()` без
  активного цикла или `loop.create_task()` внутри асинхронного контекста.
- MCP: кнопка «Запустить / Остановить» в «Настройки → MCP-серверы» и в
  «Хранилище» — переключатель состояния по `connected`; `is_connected()`
  отдаёт живой флаг в `/api/mcp/servers`.
- MCP: кодинг-сервер (`AMT_CODING`) теперь подключается через
  `AMT_BACKEND_MODE=coding` в entrypoint `main.py`; добавлен `main()` в
  `coding_mcp_server.py`; frozen-пресет передаёт режим через env, а не через
  аргумент скрипта (PyInstaller-bootloader его игнорирует).
- MCP: фикс 500-ошибки на `/test` медиа и writer — латентный `NameError`
  (`log` вместо `logger` в `_write_media_creds`); creds-файл пишется в
  `%APPDATA%\AMT Chat\media_creds.json` (writable), preset env получает
  `AMT_MEDIA_CREDS_FILE`.
- Темы: свотч/селект темы теперь обновляет поля редактора тем через
  `window.AMTThemeEditor.onThemeChange`; все `input[type=color]` получили
  нейтральный светлый фон (`#e9edf2`) и `color-scheme: light`, чтобы
  нативный swatch-виджет показывал реальный цвет, а не чёрный.

## 1.1.2 (2026-11-27)

- Навигация по версиям сообщений (edited/regen) исправлена: счётчик был
  со сдвигом на 1; последние чаты теперь открываются при смене поверхности.
- Восстановление путей фронтенд-скриптов и дрейф тестов changelog.

## 1.1.1 (2026-11-27)

- Система slash-команд: 15 команд (`/rag`, `/agent`, `/jailbreak`, `/gen`,
  `/nav_*`, `/help` и др.), overlay на один запрос, комбинация через `+`,
  контекст выбрасывается после выполнения. Реестр в
  `backend/command_registry.json`, парсер в `command_engine.py`.
- Команда `/gen` — генерация медиа/файлов (`photo|image|video|audio|file|combo`),
  image-to-image через референс, маппинг форматов.
- Фронтенд: autocomplete при вводе `/`, кнопка `?` в композере (help overlay),
  подсказки команд.
- Структурированное логирование: `backend/logging_structured.py` (JSONL в
  `backend/logs/`, trace_id-корреляция). Эндпоинты `/api/logs/structured`,
  `/api/logs/trace/{id}`, `/api/logs/dashboard`.
- Дашборд логов: вкладка «Структура» — 4 виджета + таблица с фильтрами и
  автообновлением.
- Хоткеи: 12 доступных (навигация, toggle агентов, быстрая генерация),
  настраиваются в «Настройки → Хоткеи».
- Выбор способа генерации файла: модалка «Базовая модель vs MCP Writer».
- 27 тестов в `tests/test_commands_system.py`; документация в
  `docs/COMMANDS_SYSTEM_DETAILED.md`.

## 1.1.0 (2026-11-26)

- Фронтенд: разбита монолитная `main.js` (6 387 строк) на логические модули —
  `core/main.js`, `media/media-overlay.js`, `core/bootstrap.js`,
  `core/init.js`; скрипты сгруппированы по папкам `core/ · media/ · mcp/`.
- RAG: иконка заменена на SVG в стиле приложения; нативные `alert()`/
  `confirm()` в MCP-потоке заменены темизированными мода��ками.
- RAG: исправлен «Connection closed» при тесте — STDIO-серверу передаётся
  корректный `cwd`; добавлена повторная попытка при обрыве.

## 1.0.9 (2026-11-26)

- Автономный RAG-сервер `backend/rag_server` — локальная база знаний:
  индексирование папок в изолированные базы, семантический/гибридный поиск
  (BM25, ключевые слова + CJK), без тяжёлых внешних зависимостей.
- Парсеры по формату: код, проза, `.docx`, `.pdf`, `.xlsx`, `.pptx`,
  изображения (заглушка без OCR).
- 6 MCP-инструментов (`mcp__rag__…`): `index_folder`, `search_documents`,
  `read_chunk`, `list_bases`, `base_info`, `delete_base`; цитирование
  источника.
- Инкрементальный индекс (sha1+mtime); хранилище под `AMT_RAG_DATA_DIR`.
- Кнопка-пресет «Установить RAG-сервер» на странице MCP-серверов.
- Фикс подключения MCP-клиентов под mcp 2.3.0 (2-элементный кортеж потоков,
  `ClientSession` + ручные контекст-менеджеры).

## 1.0.8 (2026-11-26)

- Нативный LLM tool-calling: модель получает JSON-схемы инструментов и сама
  выпускает `tool_calls`; бэкенд исполняет через `ToolRegistry` (до 5
  итераций), `[[GEN]]`-токены — страховка.
- `ToolRegistry` (`ai_engine/tool_registry.py`): единая точка регистрации/
  выполнения — нативные media/file-инструменты + внешние MCP; результаты
  обрезаются до 4 КБ.
- MCP-менеджер (`ai_engine/mcp_manager.py`): STDIO-процессы или HTTP,
  инструменты с префиксом `mcp__<server>__<tool>`, таймаут 30 с.
- Безопасность MCP: env-переменные шифруются Fernet (`mcp_key.key`, 0600);
  инструменты MCP по умолчанию требуют подтверждения.
- REST `/api/mcp/servers`: CRUD + test/enable/list-tools + shutdown;
  ленивая инициализация + atexit-очистка.
- UI: страница «Настройки → MCP-серверы» + список в «Хранилище»;
  карточки tool-call'ов в чате.

## 1.0.7 (2026-11-26)

- Система автообновлений (electron-updater + GitHub Releases): проверка при
  старте (через 5 с) и раз в сутки; ручной запуск — «Справка → Апдейты».
- Баннер о доступном обновлении, диалог с changelog и прогрессом загрузки.
- Установка: «Перезапустить и обновить» / «Позже». Кроссплатформенность:
  Windows (NSIS), Linux/macOS — ссылка на GitHub Releases.
- Хэш-проверка через `latest.yml`, откат при неудачной установке, логирование
  в `%APPDATA%\AMT Chat\debug.log`.

## 1.0.6 (2026-11-25)

- Голосовое управление: полный цикл wake-word → VAD-запись с авто-остановкой
  по тишине → STT → LLM → TTS + чат.
- Wake-word — локальный Vosk по WebSocket `/ws/wake-word` (16 kHz mono,
  офлайн, без API-ключа); fuzzy-матч + алиасы.
- Локальный Vosk-STT: `/api/stt-local`, авто-загрузка модели (~50 МБ) при
  первом запуске; `/api/voice/status` для прогресса.
- STT-фолбэк: облачный недоступен → локальный (и наоборот).
- TTS: браузерный `speechSynthesis` (бесплатно) или облачный; микрофон
  глушится во время речи (эхо-защита).
- API-ключи шифруются в `secrets.bin` (Electron safeStorage/DPAPI), не в
  `settings.json`.

## 1.0.5 (2026-11-25)

- Fikc: LLM raw JSON (xlsx/pptx) без токен-обёртки автоматически оборачивается
  в `[[GEN:file|…]]`, чтобы фронтенд распознал и сгенерировал файл.
- MEDIA_CAPABILITY-промпт: жёсткий запрет markdown-заглушек внутри
  `[[GEN:file|ext|content]]`.
- `gen_xlsx`: sanitize имён листов (недопустимые для openpyxl символы).
- 5 регрессионных тестов `_auto_wrap_gen_file_tokens`.

## 1.0.4 (2026-11-25)

- `[[GEN:file]]` теперь содержит реальное содержимое файла (код, JSON), а не
  описание; фронтенд пропускает содержимое напрямую в `filegen`.
- `parse_file_for_ai`: XLSX/DOCX/PPTX — ИИ видит реальное содержимое
  вложений.
- Frontend: `GEN_TOKEN_RE` с `dotAll` для многострочного контента;
  `splitGenArgs` разбивает только на первый `|`; расширен markdown-fence
  stripping.

## 1.0.3 (2026-11-25)

- Sysinteraction (взаимодействие с системой) отключено по умолчанию,
  включается явной кнопкой-тогглом; авто-запуск по ключевым словам удалён.
- Прикреплённые файлы отображаются компактными карточками (28px иконка, 11px
  шрифт); после отправки сохраняются в сообщении как кликабельные карточки.
- Текст-заглушка `[Файл: name]` больше не добавляется в сообщение; бэкенд
  получает файлы через структурированный payload (`attachments`).
- `[[GEN:file]]` рендерится как карточка, а не ссылка.

## 1.0.2 (2026-11-25)

- Медиа-запросы больше не запускают системные инструменты: «сгенерируй
  фото/видео/файл» обрабатывается через `[[GEN:…]]`, а не через автозапуск
  sysinteraction.
- Видеоплеер: `[[GEN:video]]` корректно превращается в плеер; таймаут опроса
  увеличен ��о 5 минут (Agnes-видео 2–5 мин), ретраи при сетевой ошибке,
  прогресс (queued/processing).
- Убрана мёртвая переменная `parseGenTokens` в `sendMessage`.

## 1.0.1 (2026-11-25)

- Универсальный поиск браузера: ИИ находит любой браузер (Chrome, Firefox,
  Edge, Brave, Vivaldi, Opera, Arc, Chromium, Kometa, Yandex, …) через 5
  стратегий (реестр Uninstall, общие каталоги, Start Menu .lnk, PATH,
  имя.exe).
- Автоопределение браузера по умолчанию из реестра Windows (HKCU
  `UrlAssociations https UserChoice` + HKCR `http shell open command`).
- Взаимодействие с окнами: 4 SYS-токена — `window_focus`,
  `window_send_keys`, `window_click`, `window_screenshot`; ИИ может
  взаимодействовать с любым запущенным приложением.
- Структурированное распознавание страниц (page_recon): извлечение до 100
  элементов (кнопки, поля, видео, картинки, iframe, select) с текстом/id/
  class — ИИ видит структуру и целенаправленно взаимодействует.
- Повторные попытки при неудачном действии (альтернативная стратегия).

## 1.0.0 — первый официальный релиз (2026-11-24)

Полный набор функций базового продукта:

- Чат с любой OpenAI-совместимой или локальной моделью: Base URL + API-ключ
  + имя модели, мульти-ключи с авто-переключением при 429 (приоритет или
  round-robin).
- Агенты: роль + системный промпт + модель/температура + набор скиллов. Ядро
  (Веб-агент, Глубокий аналитик, Без фильтров) создаётся автоматически;
  свои агенты — через UI или импортом `agents.json` / JSONL.
- Скиллы: переиспользуемые инструкции, подключаются к агенту или в чате
  отдельно; импортируются тем же файлом.
- Личности: готовый профиль (ключ + модель + агенты + скиллы + оркестратор),
  создаётся в UI или импортом JSONL (по одной сессии на строку).
- Оркестратор: контроль контекста (сжатие истории при переполнении окна),
  контроль дрейфа роли, умное сохранение чата по порогу, мониторинг
  (з��держка/ошибки/среднее по 100 запросам).
- Память: лонг-терм факты между чатами, автоматически подставляются в
  системный промпт; лимит и очистка в настройках.
- Медиа-генерация: `[[GEN:image|…]]`, `[[GEN:video|…]]`, `[[GEN:audio|…]]`,
  `[[GEN:file|…]]` — готовый элемент вставляется прямо в сообщение; работает
  с любым провайдером через OpenAI-совместимые эндпоинты.
- Безопасные инструменты (tool-calling): чтение/запись файлов, создание
  папок, листинг каталогов, запуск команд — только в выбранной рабочей
  папке; запись/команды требуют подтверждения, команды — только из белого
  списка; всё логируется.
- Медиа-плеер: YouTube/Twitch embeds, `.mp4`/`.m3u8`, фото, аудио — в
  чате/плеере, fullscreen, фильтры; сайты, блокирующие iframe, открываются
  во встроенном frameless-браузере.
- Голосовой чат: STT + TTS через любой провайдер, отдельное поле для
  STT-модели.
- Система расширений: папки в `extensions/` с `manifest.json` (+ опц.
  `index.js` / `backend.py`) — без перекомпиляции приложения.
- Справка: отдельная страница — об app, хаб расширений, гайд «как писать»,
  история обновлений.
- Хранилище: просмотр и экспорт всех данных (агенты/скиллы/ключи/темы/
  расширения/чат).
- Логи: дашборд событий по API / оркестратору / инструментам с фильтрами.
- Desktop: Electron + встроенный Python-бэкенд (sidecar, PyInstaller-бандл),
  NSIS-инсталлятор для Windows.
- Темы: готовые + своя (градиент), шрифт и фон, язык интерфейса (RU/EN).

---

## Предшествующие версии (до 1.0.0)

До первого официального релиза проект использовал другую схему нумерации
(1.5.x → 1.4.x → … → 0.8.0), которая была сброшена при вводе 1.0.0. Полный
лог этих версий доступен в `backend/changelog.json` (поле `releases`).
Кратко: медиа-универсализация, файлы с исходником, понятные ошибки
(1.5.x); связка IPC, оптимизация, тесты, чистка (1.5.2).
