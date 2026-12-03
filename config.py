"""Настройки берутся только из переменных окружения (.env на сервере)."""
import os
from urllib.parse import urlparse


def _env(name, default=None):
    v = os.getenv(name, default)
    return v.strip() if isinstance(v, str) else v


BOT_TOKEN = _env("BOT_TOKEN", "")
ADMIN_ID = int(_env("ADMIN_ID", "0") or 0)

PRIZM_NODE = _env("PRIZM_NODE", "http://127.0.0.1:9976")
BOT_ACCOUNT = _env("BOT_ACCOUNT", "PRIZM-NYU5-AHNY-NZKM-2ML9K")
# Секретная фраза кошелька бота. Только в .env на сервере. Никогда в код и репозиторий.
SECRET_PHRASE = _env("SECRET_PHRASE", "")

# Лиги (владелец 02.12). Ключ, ставки в PRIZM. Названия и описания — texts.LEAGUE_*.
LEAGUES = [
    ("start", [1, 2, 3]),
    ("first", [100, 500, 1000]),
    ("gold", [100_000, 500_000, 1_000_000]),
]
STAKES = [s for _, st in LEAGUES for s in st]


def league_of(stake: int) -> str:
    for key, st in LEAGUES:
        if stake in st:
            return key
    return ""
PLAYERS = 4
ROOM_TIMEOUT_H = float(_env("ROOM_TIMEOUT_H", "12"))
CONFIRMATIONS = int(_env("CONFIRMATIONS", "1"))
POLL_SECONDS = int(_env("POLL_SECONDS", "30"))

# Кошельки владельца: переводы с них — всегда пополнение запаса, не ставка
ADMIN_WALLETS = {w.strip() for w in _env("ADMIN_WALLETS", "").split(",") if w.strip()}

# Запас на комиссии: ниже порога бот ставит приём ставок на паузу
MIN_RESERVE = int(_env("MIN_RESERVE", "100"))
# Переводы меньше этой суммы без кода не возвращаются (защита запаса от спама)
MIN_REFUND = int(_env("MIN_REFUND", "1"))
# Комиссия перевода в NQT; 0 = посчитает нода. Размер комиссии PRIZM — уточнить
FEE_NQT = int(_env("FEE_NQT", "0"))

# Реальные выплаты. Включает владелец. Работают только со своей нодой на этом сервере.
PAYOUTS_ENABLED = _env("PAYOUTS_ENABLED", "0") == "1"

# 03.12: база бота «Хранители PRIZM» — только чтение, для значка 🛡
HRANITELI_DB = _env("HRANITELI_DB", "/opt/hraniteli/hraniteli.db")
HRANITELI_BOT = "hraniteli_prizm_bot"
DB_PATH = _env("DB_PATH", "chetvyorka.db")


def node_is_local() -> bool:
    host = (urlparse(PRIZM_NODE).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


KEY_OK = False  # ставит game.check_key(): фраза из .env открывает именно BOT_ACCOUNT


def payouts_allowed() -> bool:
    """С 30.11 перевод подписывается на сервере бота (prizm_sign.py), фраза в ноду не уходит,
    поэтому подходит и публичная нода. Выплаты — только если ключ сверен с кошельком бота."""
    return PAYOUTS_ENABLED and bool(SECRET_PHRASE) and KEY_OK
