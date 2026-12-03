"""Логика игры. Не зависит от Telegram: уведомления идут через notify(tg_id, text)."""
import asyncio
import datetime
import secrets
import sqlite3
import time

import config as C
from lang import T, guess, use
from db import kv_get, kv_set
from prizm import NQT, PrizmError
from proverka import order, winner_index

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


DONATE_CENTS = 66  # сумма с окончанием .66 — донат в Фонд бота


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

    # ---------- «Собиратель»: 3 приглашённых друга сделали ставку ----------
    COLLECTOR_N = 3

    def friends_in_game(self, tg_id: int) -> int:
        return self.con.execute(
            "SELECT COUNT(DISTINCT u.tg_id) FROM users u JOIN bets b ON b.tg_id=u.tg_id "
            "WHERE u.ref=? AND u.tg_id<>?", (f"u{tg_id}", tg_id)).fetchone()[0]

    def collector_line(self, tg_id: int) -> str:
        n = self.friends_in_game(tg_id)
        if n >= self.COLLECTOR_N:
            return T.COLLECTOR_YES.format(n=n)
        return T.COLLECTOR_PROGRESS.format(n=n, need=self.COLLECTOR_N)

    async def check_collector(self, tg_id: int):
        """Вызывается после первой ставки игрока: засчитать другу, который позвал."""
        if self.con.execute("SELECT COUNT(*) FROM bets WHERE tg_id=?", (tg_id,)).fetchone()[0] != 1:
            return
        r = self.con.execute("SELECT ref FROM users WHERE tg_id=?", (tg_id,)).fetchone()
        if not r or not (r["ref"] or "").startswith("u") or not r["ref"][1:].isdigit():
            return
        host = int(r["ref"][1:])
        if host == tg_id:
            return
        n = self.friends_in_game(host)
        if n == self.COLLECTOR_N:
            self.speak(host)
            await self.notify(host, T.COLLECTOR_NEW)
        elif n < self.COLLECTOR_N:
            self.speak(host)
            await self.notify(host, T.COLLECTOR_STEP.format(n=n, need=self.COLLECTOR_N))

    # ---------- «Хранители PRIZM»: значок 🛡 (база Хранителей — только чтение) ----------
    def guardian_badges(self, wallets) -> dict:
        try:
            hc = sqlite3.connect(f"file:{C.HRANITELI_DB}?mode=ro", uri=True, timeout=2)
            q = ",".join("?" * len(wallets))
            rows = hc.execute(f"SELECT address, balance_nqt, hold_since FROM members "
                              f"WHERE confirmed_at IS NOT NULL AND address IN ({q})", list(wallets)).fetchall()
            hc.close()
        except Exception:
            return {}
        today = datetime.datetime.fromtimestamp(self.now(), datetime.timezone.utc).date()
        out = {}
        for addr, bal, since in rows:
            label = T.BADGE_MEMBER
            if (bal or 0) >= 1000 * NQT:
                label = T.BADGE_HOLDER
                try:
                    days = (today - datetime.date.fromisoformat(since)).days if since else 0
                except ValueError:
                    days = 0
                for need in (365, 100, 30):
                    if days >= need:
                        label = T.BADGE_GUARD.format(d=need)
                        break
            out[addr] = label
        return out

    # ---------- язык игрока ----------
    def user_lang(self, tg_id: int, code: str | None = None) -> str:
        r = self.con.execute("SELECT lang FROM users WHERE tg_id=?", (tg_id,)).fetchone()
        if r and r["lang"]:
            return r["lang"]
        lang = guess(code) if code is not None else "ru"
        if code is not None:
            self.touch_user(tg_id)
            self.con.execute("UPDATE users SET lang=? WHERE tg_id=? AND lang IS NULL", (lang, tg_id))
            self.con.commit()
        return lang

    def set_lang(self, tg_id: int, lang: str):
        self.touch_user(tg_id)
        self.con.execute("UPDATE users SET lang=? WHERE tg_id=?", (lang, tg_id))
        self.con.commit()

    def speak(self, tg_id):
        """Перед сообщением игроку: тексты на его языке."""
        use(self.user_lang(tg_id) if isinstance(tg_id, int) else "ru")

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
        free = [t for t in range(1, NQT) if t not in busy and t != DONATE_CENTS]  # .66 — донат
        if not free:
            return None
        amount = stake * NQT + secrets.choice(free)
        self.con.execute("INSERT INTO codes(code,tg_id,stake,created,amount_nqt) VALUES(?,?,?,?,?)",
                         (f"{stake}:{amount}:{secrets.token_hex(8)}", tg_id, stake, self.now(), amount))
        self.con.commit()
        return amount

    REMIND_AFTER = 30 * 60

    async def remind_codes(self):
        """Через 30 минут без оплаты — одно напоминание с суммой."""
        rows = self.con.execute(
            "SELECT code,tg_id,stake,amount_nqt,created FROM codes WHERE used=0 AND COALESCE(reminded,0)=0 "
            "AND created<?", (self.now() - self.REMIND_AFTER,)).fetchall()
        for r in rows:
            self.con.execute("UPDATE codes SET reminded=1 WHERE code=?", (r["code"],))
            self.con.commit()
            left_h = max(1, round((r["created"] + C.ROOM_TIMEOUT_H * 3600 - self.now()) / 3600))
            self.speak(r["tg_id"])
            await self.notify(r["tg_id"], T.REMIND.format(amount=f"{r['amount_nqt'] / NQT:.2f}",
                                                          account=C.BOT_ACCOUNT, h=left_h),
                              [(T.BTN_PAID, f"paid:{r['amount_nqt']}")])

    def paid_status(self, tg_id: int, amount_nqt: int) -> str:
        r = self.con.execute("SELECT used FROM codes WHERE tg_id=? AND amount_nqt=? ORDER BY created DESC",
                             (tg_id, amount_nqt)).fetchone()
        if r is None or r["used"] == 2:
            return T.PAID_EXPIRED
        if r["used"] == 1:
            return T.PAID_OK
        return T.PAID_WAIT.format(amount=f"{amount_nqt / NQT:.2f}")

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
            self.speak(tg_id)
            await self.notify(tg_id, T.REFUND.format(amount=t["amount_nqt"] / NQT, reason=T.REASON.get(reason, reason)))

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
        if not code and amount % NQT == DONATE_CENTS:  # .66 — донат, не ставка
            fund = int(kv_get(self.con, "fund_nqt", "0")) + amount
            kv_set(self.con, "fund_nqt", str(fund))
            return await self.notify(C.ADMIN_ID, T.ADMIN_DONATE.format(amount=amount / NQT, frm=t["sender"],
                                                                         fund=fund / NQT))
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

        await self.check_collector(tg_id)
        bets = self.bets(room["id"])
        if len(bets) >= C.PLAYERS:
            full_h = max(b["height"] for b in bets)
            self.con.execute("UPDATE rooms SET status='drawing', full_height=? WHERE id=?", (full_h, room["id"]))
            self.con.commit()
            for b in bets:
                self.speak(b["tg_id"])
                await self.notify(b["tg_id"], T.ROOM_FULL.format(room=room["id"], seats=T.seats(4)))
        else:
            self.speak(tg_id)
            await self.notify(tg_id, T.BET_OK.format(n=len(bets), room=room["id"], stake=stake,
                                                     seats=T.seats(len(bets))))
            # живые комнаты: остальным игрокам — «+1 игрок»
            left = C.PLAYERS - len(bets)
            if left == 1:
                await self.alert_subs(stake, room["id"], {b["tg_id"] for b in bets})
            for b in bets:
                if b["tg_id"] != tg_id:
                    self.speak(b["tg_id"])
                    tail = T.PLUS_LAST if left == 1 else T.PLUS_MORE.format(left=left)
                    await self.notify(b["tg_id"], T.PLUS_ONE.format(room=room["id"], seats=T.seats(len(bets)),
                                                                    tail=tail), [(T.BTN_INVITE, "invite")])

    # ---------- волна 2, п.1: «🔔 Сообщить, когда 3 из 4» ----------
    def subscribe(self, tg_id: int, stake: int) -> bool:
        """Переключатель подписки. True — подписан."""
        if self.con.execute("SELECT 1 FROM subs WHERE tg_id=? AND stake=?", (tg_id, stake)).fetchone():
            self.con.execute("DELETE FROM subs WHERE tg_id=? AND stake=?", (tg_id, stake))
            self.con.commit()
            return False
        self.con.execute("INSERT INTO subs(tg_id, stake, ts) VALUES(?,?,?)", (tg_id, stake, self.now()))
        self.con.commit()
        return True

    async def alert_subs(self, stake: int, room_id: int, in_room: set):
        rows = self.con.execute("SELECT tg_id FROM subs WHERE stake=?", (stake,)).fetchall()
        for r in rows:
            if r["tg_id"] in in_room:
                continue
            self.speak(r["tg_id"])
            await self.notify(r["tg_id"], T.SUB_ALERT.format(stake=T.num(stake), room=room_id, seats=T.seats(3)),
                              [(T.BTN_TAKE_SEAT, f"stake:{stake}")])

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
            await self.post_channel(room, bets, i, block, bank)
            badges = self.guardian_badges([o["sender"] for o in bets])
            for k, b in enumerate(bets):
                self.speak(b["tg_id"])
                players = "\n".join(
                    T.PLAYER.format(icon="🏆" if j == i else "▫️", k=j + 1, wallet=T.short(o["sender"]),
                                    mark=badges.get(o["sender"], "") + (T.YOU_MARK if j == k else ""))
                    for j, o in enumerate(bets))
                you = T.YOU_WIN if k == i else T.YOU_LOSE.format(you=k + 1)
                text = T.RESULT.format(room=room["id"], players=players, n=i + 1, bank=bank / NQT, you_line=you)
                btns = [(T.BTN_AGAIN.format(stake=T.num(room["stake"])), f"stake:{room['stake']}"),
                        (T.BTN_PROOF, f"proof:{room['id']}")]
                if k == i:
                    btns.append((T.BTN_TIP, f"tip:{bank}"))
                elif b["sender"] not in badges:
                    text += "\n\n" + T.TO_GUARDIANS
                    btns.append((T.BTN_GUARDIANS, "guardians"))
                await self.notify(b["tg_id"], text, buttons=btns)

    async def post_channel(self, room, bets, i, block, bank):
        """Канал итогов: пост о каждой сыгранной комнате."""
        ch = kv_get(self.con, "channel")
        use("ru")  # канал — по-русски
        if not ch:
            return
        league = C.league_of(room["stake"])
        badges = self.guardian_badges([o["sender"] for o in bets])
        players = "\n".join(T.PLAYER.format(icon="🏆" if j == i else "▫️", k=j + 1, wallet=T.short(o["sender"]),
                                            mark=badges.get(o["sender"], "")) for j, o in enumerate(bets))
        text = T.CHANNEL_POST.format(head=T.CHANNEL_HEAD[league], league=T.LEAGUE_NAME[league], room=room["id"],
                                     stake=T.num(room["stake"]), players=players, n=i + 1,
                                     bank=T.num_f(bank / NQT), block=block)
        await self.notify(ch, text, [(T.BTN_CHANNEL_PLAY, "play")])

    def fund(self) -> float:
        return int(kv_get(self.con, "fund_nqt", "0")) / NQT

    @staticmethod
    def tip_amount(bank_nqt: int) -> str:
        """1 % банка, целые PRIZM, плюс .66 — метка доната."""
        return f"{max(0, bank_nqt // NQT // 100)}.66"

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

    def my_totals(self, tg_id: int) -> str:
        games = self.con.execute("SELECT COUNT(*) FROM bets b JOIN rooms r ON r.id=b.room_id "
                                 "WHERE b.tg_id=? AND r.status='done'", (tg_id,)).fetchone()[0]
        wins = self.con.execute("SELECT r.id FROM bets b JOIN rooms r ON r.id=b.room_id "
                                "WHERE b.tg_id=? AND r.status='done' AND r.winner_bet=b.id", (tg_id,)).fetchall()
        won = sum(sum(x["amount_nqt"] for x in self.bets(w["id"])) for w in wins) / NQT
        return T.MY_TOTALS.format(games=games, wins=len(wins), won=T.num_f(won))

    # ---------- таймаут ----------
    async def timeouts(self):
        # волна 2, п.3: за 2 ч до возврата — одно напоминание игрокам комнаты
        warn = self.now() - (C.ROOM_TIMEOUT_H - 2) * 3600
        for room in self.con.execute("SELECT * FROM rooms WHERE status='open' AND first_bet_ts IS NOT NULL "
                                     "AND first_bet_ts < ? AND COALESCE(warned,0)=0", (warn,)).fetchall():
            self.con.execute("UPDATE rooms SET warned=1 WHERE id=?", (room["id"],))
            self.con.commit()
            bets = self.bets(room["id"])
            for b in bets:
                self.speak(b["tg_id"])
                await self.notify(b["tg_id"], T.ROOM_2H.format(room=room["id"], seats=T.seats(len(bets)),
                                                               left=C.PLAYERS - len(bets)), [(T.BTN_INVITE, "invite")])
        limit = self.now() - C.ROOM_TIMEOUT_H * 3600
        rooms = self.con.execute("SELECT * FROM rooms WHERE status='open' AND first_bet_ts IS NOT NULL "
                                 "AND first_bet_ts < ?", (limit,)).fetchall()
        for room in rooms:
            self.con.execute("UPDATE rooms SET status='refunded' WHERE id=?", (room["id"],))
            self.con.commit()
            for b in self.bets(room["id"]):
                self.queue_payout(f"refund:{b['tx']}", "refund", b["sender"], b["amount_nqt"],
                                  b["tg_id"], room["id"], "комната не собралась")
                self.speak(b["tg_id"])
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
                self.speak(p["tg_id"])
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

    # ---------- утренняя сводка владельцу, 9:00 МСК ----------
    MSK = datetime.timezone(datetime.timedelta(hours=3))

    def summary_text(self, bal_nqt: int, free_nqt: int) -> str:
        since = self.now() - 86400
        q = lambda sql: self.con.execute(sql, (since,)).fetchone()[0]
        bets = q("SELECT COUNT(*) FROM bets WHERE ts>?")
        players = q("SELECT COUNT(DISTINCT tg_id) FROM bets WHERE ts>?")
        new_users = q("SELECT COUNT(*) FROM users WHERE first_ts>?")
        took = q("SELECT COUNT(DISTINCT tg_id) FROM codes WHERE created>?")
        wins = q("SELECT COUNT(*) FROM payouts WHERE kind='win' AND ts>?")
        won = q("SELECT COALESCE(SUM(amount_nqt),0) FROM payouts WHERE kind='win' AND ts>?") / NQT
        refunds = q("SELECT COUNT(*) FROM payouts WHERE kind='refund' AND ts>?")
        stuck = self.con.execute("SELECT COUNT(*) FROM payouts WHERE status IN ('stuck','new','sending')").fetchone()[0]
        open_rooms = [f"{T.num(r['stake'])}: {n}/4" for r in
                      self.con.execute("SELECT * FROM rooms WHERE status='open' ORDER BY stake").fetchall()
                      if (n := len(self.bets(r["id"])))]
        return T.SUMMARY.format(
            new_users=new_users, took=took, players=players, bets=bets, wins=wins, won=T.num_f(won),
            refunds=refunds, open_rooms=", ".join(open_rooms) or "все пустые",
            bal=T.num_f(bal_nqt / NQT), free=T.num_f(free_nqt / NQT), fund=T.num_f(self.fund()),
            pause="⏸ на паузе" if self.paused() else "▶️ приём открыт",
            stuck=(T.SUMMARY_STUCK.format(n=stuck) if stuck else ""))

    async def morning_summary(self):
        now = datetime.datetime.fromtimestamp(self.now(), self.MSK)
        today = now.date().isoformat()
        if now.hour < 9 or kv_get(self.con, "summary_day") == today:
            return
        kv_set(self.con, "summary_day", today)
        bal = await self.node.balance_nqt(C.BOT_ACCOUNT)
        await self.notify(C.ADMIN_ID, self.summary_text(bal, bal - self.locked_nqt()))

    # ---------- волна 2, п.9: «Золотой час» — пятница 20:00 МСК, всем, кто хоть раз ставил ----------
    GOLDEN_WEEKDAY, GOLDEN_HOUR = 4, 20

    def players(self):
        return [r[0] for r in self.con.execute("SELECT DISTINCT tg_id FROM bets")]

    async def golden_hour(self):
        now = datetime.datetime.fromtimestamp(self.now(), self.MSK)
        week = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}"
        if now.weekday() != self.GOLDEN_WEEKDAY or now.hour != self.GOLDEN_HOUR \
                or kv_get(self.con, "golden_week") == week:
            return
        kv_set(self.con, "golden_week", week)
        for tg in self.players():
            self.speak(tg)
            await self.notify(tg, T.GOLDEN, [(T.BTN_PLAY_INLINE, "menu:play"), (T.BTN_INVITE, "invite")])
            await asyncio.sleep(0.05)
        use("ru")

    # ---------- волна 2, п.10: недельный топ в канал — воскресенье 20:00 МСК ----------
    TOP_WEEKDAY, TOP_HOUR = 6, 20

    def last_wallet(self, tg_id: int):
        r = self.con.execute("SELECT sender FROM bets WHERE tg_id=? ORDER BY id DESC LIMIT 1", (tg_id,)).fetchone()
        return r["sender"] if r else None

    def top_text(self):
        since = self.now() - 7 * 86400
        active = self.con.execute(
            "SELECT b.tg_id, COUNT(*) n FROM bets b JOIN rooms r ON r.id=b.room_id "
            "WHERE b.ts>? AND r.status='done' GROUP BY b.tg_id ORDER BY n DESC LIMIT 3", (since,)).fetchall()
        hosts = {}
        for r in self.con.execute("SELECT ref FROM users WHERE ref LIKE 'u%'"):
            if r["ref"][1:].isdigit():
                hosts[int(r["ref"][1:])] = 0
        coll = sorted(((self.friends_in_game(h), h) for h in hosts), reverse=True)
        coll = [(n, h) for n, h in coll if n > 0][:3]
        if not active and not coll:
            return None
        medals = ["🥇", "🥈", "🥉"]
        line = lambda k, tg, n, unit: f"{medals[k]} {T.short(self.last_wallet(tg) or '—')} · {n} {unit}"
        a = "\n".join(line(k, r["tg_id"], r["n"], "игр") for k, r in enumerate(active)) or "—"
        c = "\n".join(line(k, h, n, "друзей") for k, (n, h) in enumerate(coll)) or "—"
        return T.TOP_POST.format(active=a, collectors=c)

    async def weekly_top(self):
        now = datetime.datetime.fromtimestamp(self.now(), self.MSK)
        week = f"{now.isocalendar()[0]}-{now.isocalendar()[1]}"
        if now.weekday() != self.TOP_WEEKDAY or now.hour != self.TOP_HOUR or kv_get(self.con, "top_week") == week:
            return
        kv_set(self.con, "top_week", week)
        ch = kv_get(self.con, "channel")
        use("ru")
        text = self.top_text()
        if ch and text:
            await self.notify(ch, text, [(T.BTN_CHANNEL_PLAY, "play")])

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
        await self.remind_codes()
        self.expire_codes()
        await self.send_payouts()
        await self.check_reserve()
        await self.morning_summary()
        await self.golden_hour()
        await self.weekly_top()
