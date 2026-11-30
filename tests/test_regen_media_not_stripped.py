"""Regression: BUG 4 — перегенерация «сделай фото» должна сохранить медиа.

Контракт:
- Orchestrator.compact_context НЕ вырезает строки `[Сгенерировано: ...]` из
  истории при обычном размере контекста (под окном) — иначе перегенерация
  теряет знание о сгенерированных медиа и отвечает «я не отправил фото».
- При нормальном размере (под окном) контекст возвращается как есть.

Это backend-страховка: основной фикс BUG 4 — фронтенд (regenerateMessage
вызывает processGenTokens + сбрасывает media-state). Но если в будущем
компакция начнёт резать медиа-строки даже под окном, этот тест упадёт.
"""
import pytest

from ai_engine.orchestrator import Orchestrator


@pytest.fixture
def orch(tmp_path):
    return Orchestrator(str(tmp_path), str(tmp_path / "s.json"))


class TestMediaLinesPreserved:
    def test_media_lines_kept_under_window(self, orch):
        # Строки «[Сгенерировано: ...]» в истории НЕ должны теряться,
        # пока контекст под окном (нормальный случай перегенерации).
        hist = [
            {"role": "user", "content": "сделай фото"},
            {"role": "assistant", "content": "Готово\n[Сгенерировано: картинка → photo.png]"},
            {"role": "user", "content": "сделай ещё фото"},
        ]
        out = orch.compact_context(hist, "sp", context_window=128000)
        # Под окном — без компакций, контекст как есть.
        assert out == hist
        flat = "\n".join(m["content"] for m in out)
        assert "[Сгенерировано:" in flat, "медиа-строка должна сохраниться"

    def test_media_lines_survive_small_window_compaction(self, orch):
        # Даже при компакции (окно маленькое) свежие сообщения с медиа
        # должны попасть в «недавние» хвост, а не исчезнуть.
        big = "x" * 1000
        old = [{"role": "user", "content": big} for _ in range(10)]
        recent = [
            {"role": "user", "content": "сделай фото"},
            {"role": "assistant", "content": "Готово\n[Сгенерировано: картинка → photo.png]"},
        ]
        hist = old + recent
        out = orch.compact_context(hist, "sp", context_window=1500)  # окно < сумма
        # Свежие медиа-строки должны быть в выводе (в хвосте «recent»).
        flat = "\n".join(m["content"] for m in out)
        assert "[Сгенерировано: картинка" in flat, "медиа в недавних не должно теряться"
        assert orch.stats["context_compactions"] >= 1

    def test_no_media_caching_to_no_media(self, orch):
        # Защита от кэша «нет медиа»: если медиа-строки ЕСТЬ в истории,
        # компакция не должна заменять их на «без медиа» placeholder.
        hist = [
            {"role": "user", "content": "сделай фото"},
            {"role": "assistant", "content": "[Сгенерировано: картинка → a.png]"},
        ]
        out = orch.compact_context(hist, "sp", context_window=128000)
        flat = "\n".join(m["content"] for m in out)
        assert "без медиа" not in flat.lower(), "не должно кэшироваться «без медиа»"
