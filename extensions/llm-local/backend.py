"""llm-local — эталон №2: локальный LLM-провайдер (не VM).

Показывает, что тот же P0-контракт работает для *другого вида* плагина,
без изменений в ядре. Регистрирует media-инструменты + provider,
UI для выбора локальной модели (LLM/OLLAMA/llama-server).
"""
import json
import logging

log = logging.getLogger("amt.plugin.llm-local")

# In-memory state
_local_provider_state = {"active": False, "model": "", "backend": ""}


def init(ctx):
    """Register media.local provider + generate_image_local/generate_video_local tools."""
    registry = ctx.get("registry")
    providers = ctx.get("providers")
    config = ctx.get("config")
    log_hand = ctx.get("log")

    # Register the local LLM provider
    if providers:
        def _detect_local():
            """Check if llama-server or ollama is available."""
            import shutil
            return (shutil.which("llama-server") or shutil.which("ollama")) is not None
        providers.register("media", "local", _detect_local,
                            meta={"type": "llm_local"})

    # Register media tools
    if registry:
        registry.register(
            "generate_image_local",
            "Generate an image using a local LLM (llama-server/ollama).",
            {
                "prompt": {"type": "string"},
                "model": {"type": "string", "default": ""},
            },
            lambda args: _generate_image_local(args, ctx),
            source="llm-local",
        )
        registry.register(
            "generate_video_local",
            "Generate a video using a local LLM (llama-server/ollama).",
            {
                "prompt": {"type": "string"},
                "model": {"type": "string", "default": ""},
            },
            lambda args: _generate_video_local(args, ctx),
            source="llm-local",
        )

    log.info("llm-local: init complete — 2 media tools + media.local provider registered")


def on_request(ctx, profile):
    """F4: Gate media tools by profile.chat_mode.

    Active when the user has selected a local LLM provider in settings.
    """
    chat_mode = (profile.get("chat_mode") or "general").lower()
    # Media tools are available in general mode (user-driven)
    # Could check settings here to see if local provider is active
    pass


def on_shutdown(ctx):
    """F4: Cleanup local LLM processes."""
    process = ctx.get("process")
    if process:
        log.info("llm-local: on_shutdown — killing local LLM processes")
        process.kill_all()


def _generate_image_local(args, ctx):
    prompt = args.get("prompt", "")
    model = args.get("model", "") or _local_provider_state.get("model", "")
    config = ctx.get("config")
    if config:
        model = model or config.get("model", "")
    # Placeholder: would call llama-server/ollama API
    return json.dumps({
        "error": "Local LLM not connected (placeholder)",
        "prompt": prompt,
        "model": model,
    })


def _generate_video_local(args, ctx):
    prompt = args.get("prompt", "")
    model = args.get("model", "") or _local_provider_state.get("model", "")
    config = ctx.get("config")
    if config:
        model = model or config.get("model", "")
    return json.dumps({
        "error": "Local LLM not connected (placeholder)",
        "prompt": prompt,
        "model": model,
    })
