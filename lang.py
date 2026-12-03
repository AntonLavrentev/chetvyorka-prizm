"""Язык игрока (03.12). T.<ИМЯ> берёт текст из texts_en, если язык игрока en и перевод есть, иначе из texts.

Язык живёт в contextvar: обработчик Telegram ставит его по игроку (middleware в bot.py),
game.py — перед каждым сообщением конкретному игроку (Game.speak).
"""
import contextvars

import texts as RU

try:
    import texts_en as EN
except ImportError:  # перевода ещё нет — всё по-русски
    EN = None

_cur = contextvars.ContextVar("lang", default="ru")
RU_CODES = ("ru", "uk", "be", "kk", "ky", "uz", "tg", "hy", "az", "ka")


class _T:
    def __getattr__(self, name):
        if _cur.get() == "en" and EN is not None and hasattr(EN, name):
            return getattr(EN, name)
        return getattr(RU, name)


T = _T()


def use(lang: str):
    _cur.set("en" if lang == "en" else "ru")


def current() -> str:
    return _cur.get()


def guess(language_code: str | None) -> str:
    """Язык Telegram → ru/en. Нет кода — русский (основная аудитория)."""
    if not language_code:
        return "ru"
    return "ru" if language_code.split("-")[0].lower() in RU_CODES else "en"


def both(name: str) -> set:
    """Все варианты текста кнопки — для фильтров F.text.in_(...)."""
    out = {getattr(RU, name)}
    if EN is not None and hasattr(EN, name):
        out.add(getattr(EN, name))
    return out
