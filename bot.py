"""Telegram-часть бота «Четвёрка PRIZM» (aiogram 3)."""
import asyncio
import logging
from urllib.parse import quote

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup)

import config as C
import texts as T
from db import connect, kv_set
from game import Game
from prizm import NQT, Prizm

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("chetvyorka")

bot = Bot(C.BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()
con = connect(C.DB_PATH)
node = Prizm(C.PRIZM_NODE)


async def notify(tg_id, text, buttons=None):
    if not tg_id:
        return
    kb = None
    if buttons:
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d)] for t, d in buttons])
    try:
        await bot.send_message(tg_id, text, reply_markup=kb)
    except Exception as e:  # пользователь заблокировал бота и т. п.
        log.warning("notify %s: %s", tg_id, e)


game = Game(con, node, notify)


def leagues_kb():
    rows = []
    for key, stakes in C.LEAGUES:
        busy = sum(game.room_state(s)[1] for s in stakes)
        tail = f"  · за столами {busy}" if busy else ""
        rows.append([InlineKeyboardButton(text=T.LEAGUE_NAME[key] + tail, callback_data=f"league:{key}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def stakes_kb(league: str):
    stakes = dict(C.LEAGUES)[league]
    icon = T.LEAGUE_NAME[league].split()[0]
    rows = []
    for s in stakes:
        _, n, _ = game.room_state(s)
        rows.append([InlineKeyboardButton(text=f"{icon} {T.num(s)} PRIZM   {T.seats(n)}", callback_data=f"stake:{s}")])
    rows.append([InlineKeyboardButton(text=T.BTN_BACK, callback_data="menu:play")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data.startswith("league:"))
async def league(c: CallbackQuery):
    key = c.data.split(":")[1]
    if key in dict(C.LEAGUES):
        await c.message.answer(T.LEAGUE_DESC[key], reply_markup=stakes_kb(key))
    await c.answer()


def is_admin(m: Message) -> bool:
    return m.from_user and m.from_user.id == C.ADMIN_ID


MENU = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
    [KeyboardButton(text=T.BTN_PLAY)],
    [KeyboardButton(text=T.BTN_GAMES), KeyboardButton(text=T.BTN_RULES)]])


async def invite_url():
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=drug"
    return f"https://t.me/share/url?url={quote(link)}&text={quote(T.INVITE)}"


async def news_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=T.BTN_INVITE, url=await invite_url())],
        [InlineKeyboardButton(text=T.BTN_PLAY_INLINE, callback_data="menu:play")]])


@dp.callback_query(F.data == "menu:play")
async def menu_play(c: CallbackQuery):
    await c.message.answer(T.CHOOSE_LEAGUE, reply_markup=leagues_kb())
    await c.answer()


@dp.message(Command("rassylka"))
async def rassylka_test(m: Message):
    if is_admin(m):
        await m.answer(T.NEWS_LEAGUES, reply_markup=await news_kb())
        await m.answer(T.ADMIN_NEWS_HINT + f"\nПолучателей: {len(game.audience())}")


@dp.message(Command("rassylka_vsem"))
async def rassylka_all(m: Message):
    if not is_admin(m):
        return
    kb = await news_kb()
    ids = game.audience()
    ok = 0
    for tg in ids:
        try:
            await bot.send_message(tg, T.NEWS_LEAGUES, reply_markup=kb)
            ok += 1
        except Exception as e:
            log.warning("рассылка %s: %s", tg, e)
        await asyncio.sleep(0.05)  # не больше ~20 сообщений в секунду
    await m.answer(T.ADMIN_NEWS_DONE.format(ok=ok, total=len(ids), fail=len(ids) - ok))


@dp.message(Command("stat"))
async def stat(m: Message):
    if not is_admin(m):
        return
    q = lambda sql: con.execute(sql).fetchone()[0]
    users = q("SELECT COUNT(*) FROM users")
    took = q("SELECT COUNT(DISTINCT tg_id) FROM codes")
    played = q("SELECT COUNT(DISTINCT tg_id) FROM bets")
    invited = q("SELECT COUNT(*) FROM users WHERE ref='drug'")
    bets = q("SELECT COUNT(*) FROM bets")
    rooms = q("SELECT COUNT(*) FROM rooms WHERE status='done'")
    won = q("SELECT COALESCE(SUM(amount_nqt),0) FROM payouts WHERE kind='win' AND status='sent'") / NQT
    await m.answer(
        "📊 <b>Статистика</b>\n"
        f"Нажали /start: {users} (учёт с 01.12)\n"
        f"Брали сумму: {took}\n"
        f"Сделали ставку: {played}\n"
        f"Пришли по приглашению: {invited}\n"
        f"Ставок: {bets} · комнат сыграно: {rooms}\n"
        f"Выплачено выигрышей: {won:g} PRIZM")


@dp.message(CommandStart())
async def start(m: Message):
    parts = (m.text or "").split(maxsplit=1)
    game.touch_user(m.from_user.id, parts[1] if len(parts) > 1 else "")
    await m.answer("👋", reply_markup=MENU)
    await m.answer(T.CHOOSE_LEAGUE, reply_markup=leagues_kb())


@dp.message(F.text == T.BTN_PLAY)
async def play(m: Message):
    await m.answer(T.CHOOSE_LEAGUE, reply_markup=leagues_kb())


@dp.message(F.text == T.BTN_RULES)
async def rules(m: Message):
    await m.answer(T.RULES.format(stakes=", ".join(str(s) for s in C.STAKES)), reply_markup=MENU)


@dp.message(F.text == T.BTN_GAMES)
async def my_games(m: Message):
    rows = game.my_games(m.from_user.id)
    await m.answer(T.MY_HEAD + "\n" + "\n".join(rows) if rows else T.MY_EMPTY, reply_markup=MENU)


@dp.callback_query(F.data.startswith("proof:"))
async def proof(c: CallbackQuery):
    text = game.proof_text(int(c.data.split(":")[1]))
    if text:
        await c.message.answer(text)
    await c.answer()


@dp.callback_query(F.data.startswith("stake:"))
async def pick(c: CallbackQuery):
    stake = int(c.data.split(":")[1])
    if stake not in C.STAKES:
        return await c.answer()
    if game.paused():
        await c.message.answer(T.PAUSED)
        return await c.answer()
    amount = game.code_for(c.from_user.id, stake)
    if amount is None:
        await c.message.answer(T.BUSY)
        return await c.answer()
    room, n, left_h = game.room_state(stake)
    left = T.LEFT.format(h=round(left_h)) if left_h is not None else ""
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=r{stake}"
    share = f"https://t.me/share/url?url={quote(link)}&text={quote(T.INVITE)}"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="👥 Позвать друга", url=share)]])
    await c.message.answer(T.PAY.format(stake=T.num(stake), league=T.LEAGUE_NAME[C.league_of(stake)],
                                        room=room["id"], n=n, seats=T.seats(n), account=C.BOT_ACCOUNT,
                                        amount=f"{amount / NQT:.2f}", left=left), reply_markup=kb)
    await c.answer()


# ---------- команды владельца ----------
@dp.message(Command("status"))
async def status(m: Message):
    if not is_admin(m):
        return
    lines = [f"Пауза: {'да' if game.paused() else 'нет'} · выплаты: {'вкл' if C.payouts_allowed() else 'тест'}"]
    for s in C.STAKES:
        room, n, left_h = game.room_state(s)
        lines.append(f"{s}: комната №{room['id']}, {n}/4" + (f", осталось {left_h:.1f} ч" if left_h else ""))
    stuck = con.execute("SELECT id FROM payouts WHERE status='stuck'").fetchall()
    if stuck:
        lines.append("Зависшие выплаты: " + ", ".join(str(r["id"]) for r in stuck))
    await m.answer("\n".join(lines))


@dp.message(Command("balans"))
async def balans(m: Message):
    if not is_admin(m):
        return
    bal, free = await game.check_reserve()
    await m.answer(f"Баланс {bal / NQT:g} · в игре {game.locked_nqt() / NQT:g} · свободно {free / NQT:g} PRIZM")


@dp.message(Command("pauza"))
async def pauza(m: Message):
    if is_admin(m):
        game.set_paused(True)
        kv_set(con, "pause_reason", "owner")
        await m.answer("Приём ставок на паузе. Открытые комнаты дорабатывают.")


@dp.message(Command("start_igra"))
async def start_igra(m: Message):
    if is_admin(m):
        game.set_paused(False)
        await m.answer("Приём ставок открыт.")


@dp.message(Command("otchet"))
async def otchet(m: Message):
    if not is_admin(m):
        return
    day = game.now() - 86400
    q = lambda sql: con.execute(sql, (day,)).fetchone()[0]
    n_bets = q("SELECT COUNT(*) FROM bets WHERE ts>?")
    n_win = q("SELECT COUNT(*) FROM payouts WHERE kind='win' AND ts>?")
    n_ref = q("SELECT COUNT(*) FROM payouts WHERE kind='refund' AND ts>?")
    await m.answer(f"За сутки: ставок {n_bets}, выплат {n_win}, возвратов {n_ref}")


@dp.message(Command("zakryt"))
async def zakryt(m: Message):
    """Владелец проверил в обозревателе: перевод ушёл."""
    if is_admin(m) and len(m.text.split()) == 2:
        con.execute("UPDATE payouts SET status='sent' WHERE id=? AND status='stuck'", (int(m.text.split()[1]),))
        con.commit()
        await m.answer("Отмечено как отправленное.")


@dp.message(Command("povtor"))
async def povtor(m: Message):
    """Владелец проверил: перевод не ушёл — отправить заново."""
    if is_admin(m) and len(m.text.split()) == 2:
        con.execute("UPDATE payouts SET status='new' WHERE id=? AND status='stuck'", (int(m.text.split()[1]),))
        con.commit()
        await m.answer("Вернула в очередь.")


async def loop():
    while True:  # сверка ключа до первой выплаты; нода недоступна — пробуем снова
        try:
            await game.check_key()
            break
        except Exception as e:
            log.warning("сверка ключа: %s", e)
            await asyncio.sleep(C.POLL_SECONDS)
    await game.recover()
    while True:
        try:
            await game.tick()
        except Exception as e:
            log.warning("такт: %s", e)
        await asyncio.sleep(C.POLL_SECONDS)


async def main():
    if not C.BOT_TOKEN:
        raise SystemExit("Нет BOT_TOKEN в .env")
    asyncio.create_task(loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
