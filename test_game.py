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

    # 10в. конверсия: напоминание через 30 мин, одно; кнопка «Я оплатил»
    a = g.code_for(91, 2)
    res.append(ok(g.paid_status(91, a) == T.PAID_WAIT.format(amount=f"{a / NQT:.2f}"), "«Я оплатил» до перевода — ждём"))
    msgs.clear(); clock.t += 29 * 60; await g.remind_codes()
    early = [m for tg, m in msgs if tg == 91]
    clock.t += 2 * 60; await g.remind_codes(); await g.remind_codes()
    rem = [m for tg, m in msgs if tg == 91]
    res.append(ok(not early and len(rem) == 1 and f"{a / NQT:.2f}" in rem[0] and "?" not in rem[0],
                  "напоминание: не раньше 30 мин, ровно одно, с суммой"))
    g.con.execute("UPDATE codes SET used=1 WHERE amount_nqt=? AND tg_id=91", (a,))
    res.append(ok(g.paid_status(91, a) == T.PAID_OK and g.paid_status(91, 999) == T.PAID_EXPIRED
                  and "?" not in T.PAID_WAIT + T.PAID_OK + T.PAID_EXPIRED, "«Я оплатил»: принята / не действует"))

    # 10г. живые комнаты: второй игрок → первому «+1»
    g.set_paused(False); node.bal = 100000 * NQT
    msgs.clear()
    a1 = g.code_for(201, 3); node.pay("PRIZM-L1", a1); await g.tick()
    a2 = g.code_for(202, 3); node.pay("PRIZM-L2", a2); await g.tick()
    plus = [m for tg, m in msgs if tg == 201 and "+1 игрок" in m]
    res.append(ok(len(plus) == 1 and "🟢🟢⚪️⚪️" in plus[0] and not [m for tg, m in msgs if tg == 202 and "+1" in m],
                  "живые комнаты: «+1 игрок» уходит соседу, не самому плательщику"))

    # 10д. донат .66: в фонд, не ставка и не возврат; сотые 66 игрокам не выдаются
    msgs.clear(); refunds_before = len(g.con.execute("SELECT * FROM payouts").fetchall())
    node.pay("PRIZM-DON", 100 * NQT + 66); node.pay("PRIZM-DON2", 2 * NQT + 66); await g.tick()
    res.append(ok(abs(g.fund() - 103.32) < 1e-9
                  and len(g.con.execute("SELECT * FROM payouts").fetchall()) == refunds_before,
                  "донат: 100.66 и 2.66 → фонд 103.32, без возврата"))
    got = [g.code_for(300 + i, 500) for i in range(98)]; cents = {a - 500 * NQT for a in got if a}
    res.append(ok(66 not in cents and len(cents) == 98 and g.code_for(999, 500) is None and Game.tip_amount(400 * NQT) == "4.66"
                  and "?" not in T.FUND + T.TIP, "сотые ,66 не выдаются; чаевые 1 % = 4.66"))

    # 10е. канал итогов
    from db import kv_set
    kv_set(g.con, "channel", "-100777")
    msgs.clear()
    for j in range(4):
        a = g.code_for(400 + j, 1); node.pay(f"PRIZM-CH{j}", a)
    await g.tick(); node.h += 2; await g.tick()
    post = [m for tg, m in msgs if tg == "-100777"]
    res.append(ok(len(post) == 1 and "Начальная" in post[0] and "Блок PRIZM" in post[0] and "?" not in post[0],
                  "канал итогов: один пост о сыгранной комнате"))

    # 10ж. «Собиратель»: три друга по ссылке u<ID> сделали ставку
    msgs.clear()
    g.touch_user(500); g.touch_user(500 + 500, "u500")  # сам себя не считает
    for j in range(3):
        g.touch_user(501 + j, "u500")
        a = g.code_for(501 + j, 2); node.pay(f"PRIZM-F{j}", a)
        await g.tick()
    got = [m for tg, m in msgs if tg == 500]
    res.append(ok(g.friends_in_game(500) == 3 and len(got) == 3 and "Собиратель" in got[-1]
                  and "Собиратель" in g.collector_line(500) and "?" not in T.COLLECTOR_NEW + T.COLLECTOR_PROGRESS,
                  "Собиратель: 1 из 3, 2 из 3, статус на третьем"))

    # 10з. Хранители: значок 🛡 по базе Хранителей (только чтение)
    import sqlite3, tempfile, datetime
    hp = os.path.join(tempfile.mkdtemp(), "h.db")
    hc = sqlite3.connect(hp)
    hc.execute("CREATE TABLE members (address TEXT, confirmed_at TEXT, balance_nqt INTEGER, hold_since TEXT)")
    day = datetime.datetime.fromtimestamp(clock.t, datetime.timezone.utc).date()
    hc.executemany("INSERT INTO members VALUES(?,?,?,?)", [
        ("PRIZM-G1", "x", 5000 * NQT, (day - datetime.timedelta(days=40)).isoformat()),
        ("PRIZM-G2", "x", 1500 * NQT, day.isoformat()),
        ("PRIZM-G3", "x", 10 * NQT, None),
        ("PRIZM-G4", None, 9999 * NQT, None)])
    hc.commit(); hc.close()
    C.HRANITELI_DB = hp
    bd = g.guardian_badges(["PRIZM-G1", "PRIZM-G2", "PRIZM-G3", "PRIZM-G4", "PRIZM-X"])
    C.HRANITELI_DB = "/нет/такой.db"
    res.append(ok(bd == {"PRIZM-G1": " 🛡 Хранитель 30", "PRIZM-G2": " 🛡 Держатель", "PRIZM-G3": " 🛡"}
                  and g.guardian_badges(["PRIZM-G1"]) == {} and "?" not in T.TO_GUARDIANS,
                  "Хранители: значки по статусу, без базы — без значков"))

    # 10и. утренняя сводка: в 9:00 МСК, раз в день
    import datetime as _dt
    msk = _dt.timezone(_dt.timedelta(hours=3))
    base = _dt.datetime.fromtimestamp(clock.t, msk).replace(hour=8, minute=59, second=0) + _dt.timedelta(days=1)
    clock.t = base.timestamp(); msgs.clear()
    await g.morning_summary(); early = len(msgs)
    clock.t += 120; await g.morning_summary(); await g.morning_summary()
    s = [m for tg, m in msgs if "сводка" in m]
    res.append(ok(early == 0 and len(s) == 1 and "Ставок" in s[0] and "?" not in s[0],
                  "сводка: не раньше 9:00, ровно одна в день"))

    # 10к. EN: язык по Telegram, переключение, причины возврата, итог на языке игрока
    import lang, texts_en as EN
    res.append(ok(g.user_lang(700, "en-US") == "en" and g.user_lang(701, "ru") == "ru" and g.user_lang(702, "de") == "en"
                  and g.user_lang(700, "ru") == "en", "язык: по Telegram при первом заходе, потом сохранённый"))
    g.set_lang(701, "en"); g.speak(701)
    en_ok = T.PAID_EXPIRED == lang.T.PAID_EXPIRED  # T здесь — русский модуль
    res.append(ok(lang.T.PAID_EXPIRED == EN.PAID_EXPIRED and not en_ok and lang.T.REASON["комната не собралась"]
                  and lang.T.num(1000000) == "1,000,000" and lang.T.ADMIN_TOPUP == T.ADMIN_TOPUP,
                  "EN: тексты, причины, числа; админские — по-русски"))
    lang.use("ru")
    msgs.clear()
    g.set_lang(801, "en")
    for j in range(4):
        a = g.code_for(801 + j, 2); node.pay(f"PRIZM-EN{j}", a)
    await g.tick(); node.h += 2; await g.tick()
    r801 = [m for tg, m in msgs if tg == 801 and ("Result" in m or "Итог" in m)]
    r802 = [m for tg, m in msgs if tg == 802 and "Ставка принята" in m]
    res.append(ok(bool(r801) and bool(r802) and "Result" in r801[0],
                  "EN: итог комнаты каждому на его языке"))
    lang.use("ru")

    # 12. волна 2
    lang.use("ru"); msgs.clear()
    # п.1 подписка на 3 из 4 (ставка 3 — свежая комната)
    res.append(ok(g.subscribe(900, 3) is True and g.subscribe(900, 3) is False and g.subscribe(900, 3) is True,
                  "подписка 🔔: включается и снимается"))
    for j in range(3):
        a = g.code_for(901 + j, 3); node.pay(f"PRIZM-S{j}", a); await g.tick()
    al = [m for tg, m in msgs if tg == 900 and "Осталось одно место" in m]
    res.append(ok(len(al) == 1, "подписка: при 3 из 4 подписчику одно сообщение"))
    # п.3 за 2 ч до таймаута — одно напоминание
    msgs.clear(); clock.t += 10 * 3600 + 60; await g.timeouts(); await g.timeouts()
    w = [m for tg, m in msgs if "2 часа" in m and tg in (901, 902, 903)]
    res.append(ok(len(w) == 3, "за 2 ч до возврата: по одному каждому игроку комнаты"))
    # п.2 «Ещё раз» и п.8 итоги
    a = g.code_for(904, 3); node.pay("PRIZM-S3", a); await g.tick(); msgs.clear(); node.h += 2; await g.tick()
    rr = [m for tg, m in msgs if tg == 901 and "Итог" in m]
    res.append(ok(bool(rr) and "Сыграно: 1" in g.my_totals(901), "итог комнаты и «Мои игры»: сыграно 1"))
    # п.9 «Золотой час»: пятница 20:00 МСК, раз в неделю, только тем, кто ставил
    fri = _dt.datetime.fromtimestamp(clock.t, msk)
    fri = (fri + _dt.timedelta(days=(4 - fri.weekday()) % 7 + 7)).replace(hour=20, minute=1)
    clock.t = fri.timestamp(); msgs.clear(); await g.golden_hour(); await g.golden_hour()
    gold = [tg for tg, m in msgs if "Золотой час" in m or "Golden Hour" in m]
    res.append(ok(len(gold) == len(g.players()) and len(set(gold)) == len(gold) and 900 not in gold,
                  "Золотой час: каждому игроку один раз, без тех, кто не ставил"))
    # п.10 недельный топ в канал: воскресенье 20:00
    clock.t = (fri + _dt.timedelta(days=2)).timestamp(); msgs.clear(); await g.weekly_top(); await g.weekly_top()
    top = [m for tg, m in msgs if tg == "-100777"]
    res.append(ok(len(top) == 1 and "Самые активные" in top[0] and "?" not in top[0], "недельный топ: один пост"))
    import texts as TT
    res.append(ok(all("?" not in getattr(TT, k) for k in ("SUB_ON", "SUB_ALERT", "ROOM_2H", "INVITE_MENU",
                                                           "INLINE_CARD", "GOLDEN", "TOP_POST")),
                  "волна 2: в текстах нет вопросов"))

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
