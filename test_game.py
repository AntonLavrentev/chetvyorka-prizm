"""Проверка логики на поддельной ноде. Запуск: python test_game.py
С 30.11 игрок узнаётся по сотым в сумме (кошелёк шифрует комментарий)."""
import asyncio
import os
import sys

os.environ.update(STAKES="1,2,3", ADMIN_ID="999", DB_PATH=":memory:", MIN_RESERVE="5",
                  PAYOUTS_ENABLED="1", SECRET_PHRASE="test-only", PRIZM_NODE="http://127.0.0.1:9976")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config as C  # noqa: E402
from db import connect  # noqa: E402
from game import Game  # noqa: E402
from prizm import NQT, PrizmError  # noqa: E402
from proverka import winner_index  # noqa: E402

C.KEY_OK = True  # в тестах ключ считается сверенным


class FakeNode:
    def __init__(self):
        self.h, self.txs, self.sent, self.bal, self.n = 100, [], [], 1000 * NQT, 1000
        self.fail = None

    def pay(self, sender, nqt):
        self.n += 1
        self.txs.append({"tx": str(self.n), "sender": sender, "amount_nqt": nqt,
                         "message": "", "height": self.h})
        self.bal += nqt

    async def height(self): return self.h
    async def block_id(self, h): return f"blk{h}"
    async def balance_nqt(self, a): return self.bal
    async def incoming(self, a, c): return list(self.txs)

    async def send(self, to, amt, secret, fee, msg=""):
        if self.fail:
            raise self.fail
        self.sent.append((to, amt))
        self.bal -= amt
        return f"out{len(self.sent)}"


class Clock:
    t = 1_000_000.0
    def __call__(self): return self.t


async def main():
    node, clock, msgs = FakeNode(), Clock(), []

    async def notify(tg, text, buttons=None): msgs.append((tg, text))

    g = Game(connect(":memory:"), node, notify, now=clock)
    ok = lambda cond, name: print(("OK  " if cond else "FAIL") + " " + name) or cond
    res = []

    # 0. сотые: у каждого своя сумма, повторный запрос — та же сумма
    amts = [g.code_for(tg, 1) for tg in (11, 12, 13, 14)]
    res.append(ok(len(set(amts)) == 4 and all(NQT < a < 2 * NQT for a in amts)
                  and g.code_for(11, 1) == amts[0], "сотые уникальны, 1,01–1,99, повтор — та же сумма"))

    # 1. четыре ставки → розыгрыш → весь банк с сотыми
    for i, a in enumerate(amts):
        node.pay(f"PRIZM-P{i}", a)
    await g.tick()
    res.append(ok(not node.sent, "до следующего блока победителя нет"))
    node.h += 1
    await g.tick()
    room = g.con.execute("SELECT * FROM rooms WHERE id=1").fetchone()
    exp = winner_index("blk101", 1)
    res.append(ok(room["status"] == "done", "комната закрыта"))
    res.append(ok(node.sent == [(f"PRIZM-P{exp}", sum(amts))], f"банк {sum(amts) / NQT} ушёл победителю №{exp + 1}"))
    await g.tick()
    res.append(ok(len(node.sent) == 1, "повторной выплаты нет"))
    win_msg = [m for tg, m in msgs if tg == 11 + exp and "Итог" in m]
    res.append(ok(win_msg and "Это вы" in win_msg[0] and "🏆 Победил игрок №" in win_msg[0], "итог: победитель видит «Это вы»"))
    res.append(ok("игрок №" in (g.proof_text(1) or "") and "blk101" in g.proof_text(1), "проверка честности: блок и формула"))
    res.append(ok(any("выигрыш" in r for r in g.my_games(11 + exp)), "«Мои игры»: выигрыш виден"))
    if os.getenv("SHOW"):
        print("\n" + win_msg[0] + "\n\n" + g.proof_text(1) + "\n")

    # 2. пополнение запаса с кошелька владельца — не возврат, даже если сумма равна ставке
    C.ADMIN_WALLETS = {"PRIZM-OWNER"}
    node.pay("PRIZM-OWNER", 1000 * NQT)
    await g.tick()
    res.append(ok(len(node.sent) == 1 and any("Пополнение" in m for _, m in msgs), "1000 PRIZM — пополнение, владельцу сообщение"))

    # 3. сумма в диапазоне ставки, но не выданная — возврат
    node.pay("PRIZM-X", 2 * NQT + 55)
    await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-X", 2 * NQT + 55), "невыданные сотые — возврат"))

    # 4. повтор той же суммы после оплаты — возврат
    a = g.code_for(31, 3); node.pay("PRIZM-A", a); await g.tick()
    node.pay("PRIZM-A", a); await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-A", a), "повтор оплаченной суммы — возврат"))

    # 5. вторая ставка того же игрока в комнате
    b = g.code_for(31, 3); node.pay("PRIZM-A", b); await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-A", b), "вторая ставка в той же комнате — возврат"))

    # 6. таймаут 12 ч
    clock.t += 12 * 3600 + 1
    await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-A", a) and
                  g.con.execute("SELECT status FROM rooms WHERE stake=3 ORDER BY id LIMIT 1").fetchone()[0] == "refunded",
                  "таймаут 12 ч — возврат с сотыми"))

    # 7. сумма истекла — возврат с пометкой
    late = g.code_for(41, 2)
    clock.t += 12 * 3600 + 1
    await g.tick()
    node.pay("PRIZM-L", late); await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-L", late) and any("больше 12 ч" in m for _, m in msgs), "оплата истёкшей суммы — возврат"))

    # 8. обрыв связи при отправке → stuck, без повтора
    node.pay("PRIZM-B", 2 * NQT + 77)
    node.fail = TimeoutError()
    await g.tick()
    node.fail = None
    n_before = len(node.sent)
    await g.tick()
    stuck = g.con.execute("SELECT COUNT(*) FROM payouts WHERE status='stuck'").fetchone()[0]
    res.append(ok(stuck == 1 and len(node.sent) == n_before, "обрыв связи — выплата зависла, повтора нет"))

    # 9. нода отказала → повтор позже
    node.pay("PRIZM-C", 2 * NQT + 78)
    node.fail = PrizmError("Not enough funds")
    await g.tick()
    node.fail = None
    await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-C", 2 * NQT + 78), "отказ ноды — выплата ушла со второго раза"))

    # 10. запас ниже порога → пауза, ставка в паузе — возврат
    node.bal = 3 * NQT
    await g.tick()
    res.append(ok(g.paused(), "запас ниже порога — пауза"))
    f = g.code_for(51, 1); node.pay("PRIZM-D", f)
    await g.tick()
    res.append(ok(node.sent[-1] == ("PRIZM-D", f), "ставка во время паузы — возврат"))
    node.bal = 1000 * NQT
    await g.tick()
    res.append(ok(not g.paused(), "запас пополнен — приём открылся сам"))
    g.set_paused(True); from db import kv_set; kv_set(g.con, "pause_reason", "owner")
    await g.tick()
    res.append(ok(g.paused(), "пауза владельца сама не снимается"))

    # 10а. смена сетки: старая комната доигрывает, новые ставки — по новой сетке
    g.set_paused(False); node.bal = 1000 * NQT
    old = g.code_for(71, 1)
    C.STAKES = [100, 500, 1000]
    node.pay("PRIZM-OLD", old); await g.tick()
    in_old = g.con.execute("SELECT COUNT(*) FROM bets b JOIN rooms r ON r.id=b.room_id "
                           "WHERE r.stake=1 AND b.sender='PRIZM-OLD'").fetchone()[0]
    node.pay("PRIZM-OLD2", 1 * NQT + 98); await g.tick()
    res.append(ok(in_old == 1 and node.sent[-1] == ("PRIZM-OLD2", 1 * NQT + 98),
                  "смена сетки: выданная старая сумма принята, ошибка в старой ставке — возврат"))
    new = g.code_for(72, 100)
    res.append(ok(100 * NQT < new < 101 * NQT, "новая сетка: сумма 100,xx"))
    C.STAKES = [1, 2, 3]

    # 10б. лиги
    import texts as T
    gold = g.code_for(81, 1_000_000)
    res.append(ok(C.league_of(1_000_000) == "gold" and C.league_of(1) == "start" and C.league_of(500) == "first"
                  and 1_000_000 * NQT < gold < 1_000_001 * NQT and g.stake_of(gold) == 1_000_000,
                  "лиги: золото 1 000 000,xx узнаётся как ставка Золотой лиги"))
    res.append(ok(T.num(1_000_000) == "1 000 000" and all("?" not in d for d in T.LEAGUE_DESC.values())
                  and "?" not in T.NEWS_LEAGUES, "лиги: числа с пробелами, в описаниях нет вопросов"))

    # 11. тестовый режим: выплаты не уходят
    C.PAYOUTS_ENABLED = False
    g.set_paused(False); node.bal = 1000 * NQT
    node.pay("PRIZM-E", 1 * NQT + 3)
    n_before = len(node.sent)
    await g.tick()
    res.append(ok(len(node.sent) == n_before, "тестовый режим — переводы не отправляются"))

    print(f"\nИтог: {sum(res)} из {len(res)}")
    sys.exit(0 if all(res) else 1)


asyncio.run(main())
