"""Логика игры. Не зависит от Telegram: уведомления идут через notify(tg_id, text)."""
import secrets
import time

import config as C
import texts as T
from db import kv_get, kv_set
from prizm import NQT, PrizmError
from proverka import order, winner_index

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class Game:
    def __init__(self, con, node, notify, now=time.time):
        self.con, self.node, self.notify, self.now = con, node, notify, now

    # ---------- пауза ----------
    def paused(self) -> bool:
        return kv_get(self.con, "paused", "0") == "1"

    def set_paused(self, v: bool):
        kv_set(self.con, "paused", "1" if v else "0")

    # ---------- пользователи ----------
    def touch_user(self, tg_id: int, ref: str = ""):
        self.con.execute("INSERT OR IGNORE INTO users(tg_id, first_ts, ref) VALUES(?,?,?)",
                         (tg_id, self.now(), ref[:32]))
        self.con.commit()

    def audience(self):
        """Все, кто нажимал /start или брал сумму."""
        return [r[0] for r in self.con.execute(
            "SELECT tg_id FROM users UNION SELECT tg_id FROM codes")]

    # ---------- коды: сотые в сумме ----------
    # Кошелёк PRIZM шифрует комментарий, поэтому игрок узнаётся по сумме:
    # ставка 100 → игроку выдаётся 100,37 PRIZM. Сотые 01–99 уникальны среди активных кодов.
    # used: 0 — активен, 1 — оплачен, 2 — истёк
    def code_for(self, tg_id: int, stake: int):
        """Возвращает сумму в NQT, которую игрок должен перевести. None — свободных сотых нет."""
        r = self.con.execute("SELECT amount_nqt FROM codes WHERE tg_id=? AND stake=? AND used=0",
                             (tg_id, stake)).fetchone()
        if r:
            return r["amount_nqt"]
        busy = {row["amount_nqt"] - stake * NQT for row in self.con.execute(
            "SELECT amount_nqt FROM codes WHERE stake=? AND used=0", (stake,))}
        free = [t for t in range(1, NQT) if t not in busy]
        if not free:
            return None
        amount = stake * NQT + secrets.choice(free)
        self.con.execute("INSERT INTO codes(code,tg_id,stake,created,amount_nqt) VALUES(?,?,?,?,?)",
                         (f"{stake}:{amount}:{secrets.token_hex(8)}", tg_id, stake, self.now(), amount))
        self.con.commit()
        return amount

    def expire_codes(self):
        limit = self.now() - C.ROOM_TIMEOUT_H * 3600
        self.con.execute("UPDATE codes SET used=2 WHERE used=0 AND created<?", (limit,))
        self.con.commit()

    # ---------- комнаты ----------
    def open_room(self, stake: int):
        r = self.con.execute("SELECT * FROM rooms WHERE stake=? AND status='open'", (stake,)).fetchone()
        if r:
            return r
        cur = self.con.execute("INSERT INTO rooms(stake) VALUES(?)", (stake,))
        self.con.commit()
        return self.con.execute("SELECT * FROM rooms WHERE id=?", (cur.lastrowid,)).fetchone()

    def bets(self, room_id: int):
        rows = self.con.execute("SELECT * FROM bets WHERE room_id=?", (room_id,)).fetchall()
        ordered = order([(b["height"], b["tx"]) for b in rows])
        by_tx = {b["tx"]: b for b in rows}
        return [by_tx[tx] for _, tx in ordered]

    def room_state(self, stake: int):
        room = self.open_room(stake)
        n = len(self.bets(room["id"]))
        left_h = None
        if room["first_bet_ts"]:
            left_h = max(0.0, C.ROOM_TIMEOUT_H - (self.now() - room["first_bet_ts"]) / 3600)
        return room, n, left_h

    # ---------- выплаты ----------
    def queue_payout(self, key, kind, recipient, amount_nqt, tg_id=None, room_id=None, reason=""):
        self.con.execute(
            "INSERT OR IGNORE INTO payouts(key,kind,recipient,amount_nqt,tg_id,room_id,reason,ts) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (key, kind, recipient, amount_nqt, tg_id, room_id, reason, self.now()))
        self.con.commit()

    async def refund(self, t, reason, tg_id=None, force=False):
        if t["amount_nqt"] < C.MIN_REFUND * NQT and tg_id is None and not force:
            return  # мелочь без кода не возвращаем: защита запаса от спама
        self.queue_payout(f"refund:{t['tx']}", "refund", t["sender"], t["amount_nqt"], tg_id, None, reason)
        if tg_id:
            await self.notify(tg_id, T.REFUND.format(amount=t["amount_nqt"] / NQT, reason=reason))

    # ---------- входящий перевод ----------
    def stake_of(self, amount_nqt: int):
        """Ставка, в диапазон которой попала сумма (100,00–100,99 → 100)."""
        s = amount_nqt // NQT
        # старые ставки, по которым ещё есть открытые комнаты или выданные суммы, — тоже ставки
        legacy = {r[0] for r in self.con.execute(
            "SELECT stake FROM rooms WHERE status IN ('open','drawing') "
            "UNION SELECT stake FROM codes WHERE used=0")}
        return s if s in C.STAKES or s in legacy else None

    async def handle_payment(self, t):
        if t["sender"] == C.BOT_ACCOUNT:
            return
        amount = t["amount_nqt"]
        if t["sender"] in C.ADMIN_WALLETS:
            return await self.notify(C.ADMIN_ID, T.ADMIN_TOPUP.format(amount=amount / NQT, frm=t["sender"]))
        code = self.con.execute("SELECT * FROM codes WHERE amount_nqt=? AND used=0 ORDER BY created DESC",
                                (amount,)).fetchone()
        if not code:
            stake = self.stake_of(amount)
            if stake is None:  # не похоже на ставку — пополнение запаса
                return await self.notify(C.ADMIN_ID, T.ADMIN_TOPUP.format(amount=amount / NQT, frm=t["sender"]))
            old = self.con.execute("SELECT tg_id FROM codes WHERE amount_nqt=? AND used=2 "
                                   "ORDER BY created DESC", (amount,)).fetchone()
            reason = "сумма выдана больше 12 ч назад" if old else "сумма не совпала с выданной ботом"
            return await self.refund(t, reason, old["tg_id"] if old else None, force=True)
        tg_id, stake = code["tg_id"], code["stake"]
        self.con.execute("UPDATE codes SET used=1 WHERE code=?", (code["code"],))
        self.con.commit()
        if self.paused():
            return await self.refund(t, "приём ставок на паузе", tg_id)
        room = self.open_room(stake)
        if self.con.execute("SELECT 1 FROM bets WHERE room_id=? AND tg_id=?", (room["id"], tg_id)).fetchone():
            return await self.refund(t, "в этой комнате ваша ставка уже есть", tg_id)

        self.con.execute("INSERT INTO bets(room_id,tg_id,sender,tx,height,ts,amount_nqt) VALUES(?,?,?,?,?,?,?)",
                         (room["id"], tg_id, t["sender"], t["tx"], t["height"], self.now(), amount))
        if not room["first_bet_ts"]:
            self.con.execute("UPDATE rooms SET first_bet_ts=? WHERE id=?", (self.now(), room["id"]))
        self.con.commit()

        bets = self.bets(room["id"])
        if len(bets) >= C.PLAYERS:
            full_h = max(b["height"] for b in bets)
            self.con.execute("UPDATE rooms SET status='drawing', full_height=? WHERE id=?", (full_h, room["id"]))
            self.con.commit()
            for b in bets:
                await self.notify(b["tg_id"], T.ROOM_FULL.format(room=room["id"], seats=T.seats(4)))
        else:
            await self.notify(tg_id, T.BET_OK.format(n=len(bets), room=room["id"], stake=stake,
                                                     seats=T.seats(len(bets))))

    # ---------- розыгрыш ----------
    async def draw(self, height: int):
        rooms = self.con.execute("SELECT * FROM rooms WHERE status='drawing'").fetchall()
        for room in rooms:
            if height <= room["full_height"]:
                continue
            block = await self.node.block_id(room["full_height"] + 1)
            bets = self.bets(room["id"])
            i = winner_index(block, room["id"], C.PLAYERS)
            win = bets[i]
            bank = sum(b["amount_nqt"] for b in bets)  # весь банк вместе с сотыми
            self.con.execute("UPDATE rooms SET status='done', block_id=?, winner_bet=? WHERE id=?",
                             (block, win["id"], room["id"]))
            self.con.commit()
            self.queue_payout(f"win:{room['id']}", "win", win["sender"], bank, win["tg_id"], room["id"],
                              f"комната {room['id']}")
            for k, b in enumerate(bets):
                players = "\n".join(
                    T.PLAYER.format(icon="🏆" if j == i else "▫️", k=j + 1, wallet=T.short(o["sender"]),
                                    mark=" ← вы" if j == k else "")
                    for j, o in enumerate(bets))
                you = T.YOU_WIN if k == i else T.YOU_LOSE.format(you=k + 1)
                text = T.RESULT.format(room=room["id"], players=players, n=i + 1, bank=bank / NQT, you_line=you)
                await self.notify(b["tg_id"], text, buttons=[(T.BTN_PROOF, f"proof:{room['id']}")])

    def proof_text(self, room_id: int):
        room = self.con.execute("SELECT * FROM rooms WHERE id=? AND status='done'", (room_id,)).fetchone()
        if not room:
            return None
        bets = self.bets(room_id)
        i = winner_index(room["block_id"], room_id, C.PLAYERS)
        txs = "\n".join(f"{k + 1}. <code>{b['tx']}</code>" for k, b in enumerate(bets))
        return T.PROOF.format(room=room_id, block=room["block_id"], txs=txs, idx=i, n=i + 1)

    def my_games(self, tg_id: int, limit: int = 10):
        rows = self.con.execute(
            "SELECT r.*, b.id bet_id FROM bets b JOIN rooms r ON r.id=b.room_id WHERE b.tg_id=? "
            "ORDER BY r.id DESC LIMIT ?", (tg_id, limit)).fetchall()
        out = []
        for r in rows:
            if r["status"] == "done":
                if r["winner_bet"] == r["bet_id"]:
                    bank = sum(b["amount_nqt"] for b in self.bets(r["id"])) / NQT
                    st = T.ST_WIN.format(bank=bank)
                else:
                    st = T.ST_LOSE
            elif r["status"] == "open":
                st = T.ST_OPEN.format(seats=T.seats(len(self.bets(r["id"]))))
            elif r["status"] == "drawing":
                st = T.ST_DRAW
            else:
                st = T.ST_BACK
            out.append(T.MY_ROW.format(room=r["id"], stake=r["stake"], status=st))
        return out

    # ---------- таймаут ----------
    async def timeouts(self):
        limit = self.now() - C.ROOM_TIMEOUT_H * 3600
        rooms = self.con.execute("SELECT * FROM rooms WHERE status='open' AND first_bet_ts IS NOT NULL "
                                 "AND first_bet_ts < ?", (limit,)).fetchall()
        for room in rooms:
            self.con.execute("UPDATE rooms SET status='refunded' WHERE id=?", (room["id"],))
            self.con.commit()
            for b in self.bets(room["id"]):
                self.queue_payout(f"refund:{b['tx']}", "refund", b["sender"], b["amount_nqt"],
                                  b["tg_id"], room["id"], "комната не собралась")
                await self.notify(b["tg_id"], T.TIMEOUT.format(room=room["id"], h=int(C.ROOM_TIMEOUT_H)))

    # ---------- отправка ----------
    async def check_key(self):
        """Фраза из .env должна открывать именно кошелёк бота. Иначе выплат нет."""
        C.KEY_OK = False
        if not (C.PAYOUTS_ENABLED and C.SECRET_PHRASE):
            return
        from prizm import account_id
        from prizm_sign import public_key
        pk = public_key(C.SECRET_PHRASE)
        acc = await self.node.account(C.BOT_ACCOUNT)
        same_id = account_id(pk) == str(acc.get("account"))
        same_pk = acc.get("publicKey") in (None, pk.hex())
        C.KEY_OK = same_id and same_pk
        await self.notify(C.ADMIN_ID, T.ADMIN_KEY_OK if C.KEY_OK else T.ADMIN_KEY_BAD)

    async def recover(self):
        """После перезапуска: 'sending' — неизвестно, ушёл ли перевод. Повторно не шлём."""
        for p in self.con.execute("SELECT * FROM payouts WHERE status='sending'").fetchall():
            self.con.execute("UPDATE payouts SET status='stuck' WHERE id=?", (p["id"],))
            self.con.commit()
            await self.notify(C.ADMIN_ID, T.ADMIN_STUCK.format(id=p["id"], to=p["recipient"],
                                                               amount=p["amount_nqt"] / NQT))

    async def send_payouts(self):
        for p in self.con.execute("SELECT * FROM payouts WHERE status='new' ORDER BY id").fetchall():
            if not C.payouts_allowed():
                self.con.execute("UPDATE payouts SET status='dry' WHERE id=?", (p["id"],))
                self.con.commit()
                await self.notify(C.ADMIN_ID, T.ADMIN_DRY.format(kind=p["kind"], to=p["recipient"],
                                                                 amount=p["amount_nqt"] / NQT))
                continue
            self.con.execute("UPDATE payouts SET status='sending' WHERE id=?", (p["id"],))
            self.con.commit()
            try:
                out = await self.node.send(p["recipient"], p["amount_nqt"], C.SECRET_PHRASE, C.FEE_NQT,
                                           f"Chetvyorka {p['kind']} {p['room_id'] or ''}".strip())
            except PrizmError as e:  # нода отказала — перевод точно не ушёл
                self.con.execute("UPDATE payouts SET status='new', reason=? WHERE id=?", (str(e), p["id"]))
                self.con.commit()
                await self.notify(C.ADMIN_ID, T.ADMIN_FAIL.format(id=p["id"], err=e))
                return
            except Exception:  # обрыв связи — неизвестно, ушёл ли
                self.con.execute("UPDATE payouts SET status='stuck' WHERE id=?", (p["id"],))
                self.con.commit()
                await self.notify(C.ADMIN_ID, T.ADMIN_STUCK.format(id=p["id"], to=p["recipient"],
                                                                   amount=p["amount_nqt"] / NQT))
                return
            self.con.execute("UPDATE payouts SET status='sent', out_tx=? WHERE id=?", (out, p["id"]))
            self.con.commit()
            if p["tg_id"]:
                await self.notify(p["tg_id"], T.SENT.format(amount=p["amount_nqt"] / NQT, tx=out))

    # ---------- запас ----------
    def locked_nqt(self) -> int:
        r = self.con.execute("SELECT COALESCE(SUM(b.amount_nqt),0) s FROM bets b JOIN rooms r ON r.id=b.room_id "
                             "WHERE r.status IN ('open','drawing')").fetchone()["s"]
        p = self.con.execute("SELECT COALESCE(SUM(amount_nqt),0) s FROM payouts "
                             "WHERE status IN ('new','sending','stuck')").fetchone()["s"]
        return r + p

    async def check_reserve(self):
        bal = await self.node.balance_nqt(C.BOT_ACCOUNT)
        free = bal - self.locked_nqt()
        if free < C.MIN_RESERVE * NQT and not self.paused():
            self.set_paused(True)
            kv_set(self.con, "pause_reason", "reserve")
            await self.notify(C.ADMIN_ID, T.ADMIN_RESERVE.format(free=free / NQT, min=C.MIN_RESERVE))
        elif (free >= C.MIN_RESERVE * NQT and self.paused()
              and kv_get(self.con, "pause_reason") == "reserve"):
            # пауза была из-за запаса — запас пополнен, открываем сами. Пауза владельца (/pauza) не снимается.
            self.set_paused(False)
            kv_set(self.con, "pause_reason", "")
            await self.notify(C.ADMIN_ID, T.ADMIN_RESUMED.format(free=free / NQT))
        return bal, free

    # ---------- один такт ----------
    async def tick(self):
        height = await self.node.height()
        txs = await self.node.incoming(C.BOT_ACCOUNT, C.CONFIRMATIONS)
        for t in sorted(txs, key=lambda x: (x["height"], int(x["tx"]))):
            if self.con.execute("SELECT 1 FROM seen WHERE tx=?", (t["tx"],)).fetchone():
                continue
            self.con.execute("INSERT INTO seen(tx) VALUES(?)", (t["tx"],))
            self.con.commit()
            await self.handle_payment(t)
        await self.draw(height)
        await self.timeouts()
        self.expire_codes()
        await self.send_payouts()
        await self.check_reserve()
