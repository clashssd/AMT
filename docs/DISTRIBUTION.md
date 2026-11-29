# Distributing AMT Chat — каналы и готовые тексты

Готовые материалы для публикации. Публикация — внешний шаг (в каждом канале свои
правила), тексты ниже — черновики для правки и отправки.

## Habr (RU, 8–12 мин чтения)

Заголовок: **«Как я собрал локальный ИИ-воркспейс на FastAPI + vanilla JS — без облака и аккаунта»**

```
AMT Chat — desktop-приложение, где ИИ работает с вашими файлами и инструментами,
но ничего не отправляет в облако. Подключаете любой OpenAI-совместимый endpoint
или локальную модель, собираете агентов и скиллы, включаете MCP-серверы и
получаете голосового ассистента, генерацию медиа и безопасное выполнение команд —
всё в одном окне на Windows.

Стек (намеренно «ванильный», читается и форкается):
- Бэкенд: FastAPI (Python 3.12+) — один исполняемый файл.
- Фронтенд: vanilla JS без фреймворков.
- Оболочка: Electron.
- Данные: всё локально, ключи шифруются (DPAPI), MCP-секреты — Fernet.

Три столпа:
1. Private by construction — нет сервера, нет аккаунта, нет телеметрии.
2. Yours to extend — агенты, скиллы, личности, MCP-пресеты и расширения без
   перекомпиляции; читаемый vanilla-стек.
3. Capable out of the box — офлайн-голос (wake-word через Vosk), генерация
   картинок/видео/аудио/файлов, безопасный tool-calling с подтверждениями.

Честные ограничения: только Windows-инсталлятор (Linux/macOS — dev-режим),
exe не подписан (SmartScreen — ожидаемо, приложены SHA256 + VirusTotal),
для первого запуска нужен API-ключ или локальная модель.

Ссылки:
- Репозиторий: https://github.com/clashssd/AMT
- Сайт: https://clashssd.github.io/AMT/
- Документация: docs/ARCHITECTURE.md, docs/SECURITY.md
```

> Перед публикацией: сверить «текущую версию» (v1.1.48) и прикрепить 2–3 скриншота.

## Show HN (EN)

Заголовок: **Show HN: AMT Chat – local-first AI workspace for Windows**

```
I built a desktop AI client that keeps everything on your machine: no account,
no cloud, no telemetry. You plug in any OpenAI-compatible endpoint or a local
model, then compose agents, skills and MCP servers. Voice works offline
(wake-word via Vosk), and the app can generate images/video/files through the
same provider. Tools (file writes, commands) require explicit approval and run
inside a whitelist.

Stack: Electron + FastAPI + vanilla JS (no frontend framework), MIT (open core).
Windows installer is unsigned, so SmartScreen will warn — checksums and source
are provided.

Repo: https://github.com/clashssd/AMT
Site: https://clashssd.github.io/AMT/

Happy to answer questions about the tool sandbox, MCP sidecars, or the
single-binary backend design.
```

## Reddit (r/LocalLLaMA, EN)

Заголовок: **[P] AMT Chat – local-first desktop AI workspace (Windows, MIT)**

```
No account, no cloud, no telemetry. Any OpenAI-compatible endpoint or local
model. Agents + skills, MCP presets (RAG/media/writer/coding), offline
wake-word voice, media generation, and tool-calling with explicit approvals.

It's early (v1.1.48) and Windows-first. Looking for feedback on the MCP layer
and the tool sandbox. Repo + screenshots in comments.
```

## X / Twitter (тред, 6–8 постов)

1. «Ваш AI-клиент не должен требовать аккаунт. AMT Chat — локальный воркспейс
   для Windows. Ни облака, ни телеметрии. Open core (MIT).» + GIF
2. «Любая модель: OpenAI-compatible endpoint или локальная (Ollama/LM Studio).
   Мульти-ключи с failover.»
3. «Агенты, скиллы, личности. Собираются в UI, экспортируются в JSONL.»
4. «MCP: 4 пресета + внешние серверы. Инструменты с подтверждением и whitelist.»
5. «Голос офлайн: wake-word (Vosk), VAD, STT/TTS.»
6. «Медиа: картинки, видео, аудио, файлы — прямо в сообщении.»
7. «Стек: Electron + FastAPI + vanilla JS. Читается и форкается.»
8. «Ссылка + что дальше в roadmap: кроссплатформенность, геймификация,
   уведомления.»

## Product Hunt (черновик)

- **Название:** AMT Chat
- **Теги:** AI, Productivity, Developer Tools, Open Source
- **Короткое описание:** Local-first AI workspace for Windows: any model, agents
  & MCP, offline voice, media generation — no cloud, no account, no telemetry.
- **Первый комментарий:** честные ограничения + ссылки на репо/сайт/SHA256.

> Публикация — внешний шаг: каждый канал требует аккаунта и модерации. Тексты
> готовы; отправка и ответы на вопросы — за автором.
