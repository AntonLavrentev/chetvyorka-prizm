"""Telegram-часть бота «Четвёрка PRIZM» (aiogram 3)."""
import asyncio
import json
import logging
import os
import time
from urllib.parse import quote

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, InlineQuery,
                           InlineQueryResultArticle, InputTextMessageContent, KeyboardButton, Message,
                           ReplyKeyboardMarkup)

import config as C
from lang import T, both, guess, use
from db import connect, kv_get, kv_set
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
        rows = []
        for t, d in buttons:
            if d == "invite":  # «Позвать друга» — ссылка «поделиться»
                rows.append([InlineKeyboardButton(text=t, url=await invite_url(tg_id))])
            elif d == "guardians":  # мост в «Хранители PRIZM»
                rows.append([InlineKeyboardButton(text=t, url=f"https://t.me/{C.HRANITELI_BOT}?start=chetvyorka")])
            elif d == "play":  # из канала — в бота
                me = await bot.get_me()
                rows.append([InlineKeyboardButton(text=t, url=f"https://t.me/{me.username}?start=kanal")])
            else:
                rows.append([InlineKeyboardButton(text=t, callback_data=d)])
        kb = InlineKeyboardMarkup(inline_keyboard=rows)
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


def menu():
    """Нижнее меню на языке игрока (язык уже выставлен middleware)."""
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=T.BTN_PLAY)],
        [KeyboardButton(text=T.BTN_GAMES), KeyboardButton(text=T.BTN_RULES)],
        [KeyboardButton(text=T.BTN_INVITE_MENU), KeyboardButton(text=T.BTN_FUND)],
        [KeyboardButton(text=T.LANG_BTN)]])


@dp.update.outer_middleware()
async def set_lang(handler, event, data):
    """Перед каждым обновлением — язык игрока: сохранённый или по языку Telegram."""
    user = data.get("event_from_user")
    if user:
        use(game.user_lang(user.id, user.language_code))
    return await handler(event, data)


async def invite_url(tg_id=None):
    """Личная ссылка u<ID> — для статуса «Собиратель»; без ID — общая метка drug."""
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={f'u{tg_id}' if tg_id else 'drug'}"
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
        await m.answer(T.NEWS_UPDATE, reply_markup=await news_kb())
        await m.answer(T.ADMIN_NEWS_HINT + f"\nПолучателей: {len(game.audience())}")


@dp.message(Command("rassylka_vsem"))
async def rassylka_all(m: Message):
    if not is_admin(m):
        return
    kb = await news_kb()
    ids = game.audience()
    ok = 0
    for tg in ids:
        use(game.user_lang(tg))  # каждому на его языке
        kb = await news_kb()
        try:
            await bot.send_message(tg, T.NEWS_UPDATE, reply_markup=kb)
            ok += 1
        except Exception as e:
            log.warning("рассылка %s: %s", tg, e)
        await asyncio.sleep(0.05)  # не больше ~20 сообщений в секунду
    use("ru")
    await m.answer(T.ADMIN_NEWS_DONE.format(ok=ok, total=len(ids), fail=len(ids) - ok))


@dp.message(Command("stat"))
async def stat(m: Message):
    if not is_admin(m):
        return
    q = lambda sql: con.execute(sql).fetchone()[0]
    users = q("SELECT COUNT(*) FROM users")
    took = q("SELECT COUNT(DISTINCT tg_id) FROM codes")
    played = q("SELECT COUNT(DISTINCT tg_id) FROM bets")
    invited = q("SELECT COUNT(*) FROM users WHERE ref='drug' OR ref LIKE 'u%'")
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
    await m.answer("👋", reply_markup=menu())
    await m.answer(T.CHOOSE_LEAGUE, reply_markup=leagues_kb())


@dp.message(F.text.in_(both("BTN_PLAY")))
async def play(m: Message):
    await m.answer(T.CHOOSE_LEAGUE, reply_markup=leagues_kb())


@dp.message(Command("kanal"))
async def kanal(m: Message):
    """/kanal @имя_канала — канал итогов. /kanal off — выключить."""
    if not is_admin(m):
        return
    arg = (m.text.split(maxsplit=1) + [""])[1].strip()
    if arg == "off":
        kv_set(con, "channel", "")
        return await m.answer("Канал итогов выключен.")
    if not arg:
        return await m.answer(f"Канал итогов: {kv_get(con, 'channel') or 'не задан'}. Задать: /kanal @имя_канала")
    try:
        msg = await bot.send_message(arg, T.CHANNEL_HELLO)
    except Exception as e:
        return await m.answer(f"Не могу писать в {arg}: {e}. Бот должен быть админом канала с правом публикации.")
    kv_set(con, "channel", str(msg.chat.id))
    await m.answer(f"✅ Канал итогов: {msg.chat.title} ({msg.chat.id}). Пробный пост опубликован.")


@dp.message(F.text.in_(both("LANG_BTN")))
async def switch_lang(m: Message):
    new = "ru" if game.user_lang(m.from_user.id) == "en" else "en"
    game.set_lang(m.from_user.id, new)
    use(new)
    await m.answer(T.LANG_DONE, reply_markup=menu())
    await m.answer(T.CHOOSE_LEAGUE, reply_markup=leagues_kb())


@dp.message(F.text.in_(both("BTN_FUND")))
async def fund(m: Message):
    await m.answer(T.FUND.format(fund=T.num_f(game.fund()), account=C.BOT_ACCOUNT), reply_markup=menu())


@dp.callback_query(F.data.startswith("tip:"))
async def tip(c: CallbackQuery):
    try:
        bank = int(c.data.split(":")[1])
    except ValueError:
        return await c.answer()
    await c.message.answer(T.TIP.format(amount=game.tip_amount(bank), account=C.BOT_ACCOUNT))
    await c.answer()


@dp.message(F.text.in_(both("BTN_RULES")))
async def rules(m: Message):
    await m.answer(T.RULES.format(stakes=", ".join(str(s) for s in C.STAKES)), reply_markup=menu())


@dp.message(F.text.in_(both("BTN_GAMES")))
async def my_games(m: Message):
    rows = game.my_games(m.from_user.id)
    text = T.MY_HEAD + "\n" + game.my_totals(m.from_user.id) + "\n\n" + "\n".join(rows) if rows else T.MY_EMPTY
    await m.answer(text + "\n\n" + game.collector_line(m.from_user.id), reply_markup=menu())


@dp.callback_query(F.data.startswith("proof:"))
async def proof(c: CallbackQuery):
    text = game.proof_text(int(c.data.split(":")[1]))
    if text:
        await c.message.answer(text)
    await c.answer()


@dp.callback_query(F.data.startswith("sub:"))
async def sub(c: CallbackQuery):
    try:
        stake = int(c.data.split(":")[1])
    except ValueError:
        return await c.answer()
    if stake not in C.STAKES:
        return await c.answer()
    on = game.subscribe(c.from_user.id, stake)
    await c.answer((T.SUB_ON if on else T.SUB_OFF).format(stake=T.num(stake)), show_alert=True)


@dp.message(F.text.in_(both("BTN_INVITE_MENU")))
async def invite_menu(m: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=T.BTN_INVITE,
                                                                     url=await invite_url(m.from_user.id))]])
    await m.answer(T.INVITE_MENU + "\n\n" + game.collector_line(m.from_user.id), reply_markup=kb)


@dp.inline_query()
async def inline(q: InlineQuery):
    """Волна 2, п.7: @Chetvyorka_prizm_bot в любом чате — карточки комнат."""
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=u{q.from_user.id}"
    items = []
    for s in C.STAKES:
        room, n, _ = game.room_state(s)
        league = T.LEAGUE_NAME[C.league_of(s)]
        title = f"{T.num(s)} PRIZM · {T.seats(n)}"
        text = T.INLINE_CARD.format(league=league, stake=T.num(s), room=room["id"], seats=T.seats(n), left=C.PLAYERS - n)
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=T.BTN_TAKE_SEAT, url=link)]])
        items.append((-n, s, InlineQueryResultArticle(id=f"s{s}", title=title, description=league,
                                                      input_message_content=InputTextMessageContent(
                                                          message_text=text, parse_mode="HTML"),
                                                      reply_markup=kb)))
    items.sort(key=lambda x: (x[0], x[1]))
    await q.answer([x[2] for x in items], cache_time=10, is_personal=True)


@dp.callback_query(F.data.startswith("paid:"))
async def paid(c: CallbackQuery):
    try:
        amount = int(c.data.split(":")[1])
    except ValueError:
        return await c.answer()
    await c.message.answer(game.paid_status(c.from_user.id, amount))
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
    link = f"https://t.me/{me.username}?start=u{c.from_user.id}"
    share = f"https://t.me/share/url?url={quote(link)}&text={quote(T.INVITE)}"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=T.BTN_PAID, callback_data=f"paid:{amount}")],
                                               [InlineKeyboardButton(text=T.BTN_SUB, callback_data=f"sub:{stake}")],
                                               [InlineKeyboardButton(text="👥 Позвать друга", url=share)]])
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


@dp.message(Command("svodka"))
async def svodka(m: Message):
    if not is_admin(m):
        return
    bal = await node.balance_nqt(C.BOT_ACCOUNT)
    await m.answer(game.summary_text(bal, bal - game.locked_nqt()))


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
    heart = os.path.join(os.path.dirname(os.path.abspath(C.DB_PATH)), "heartbeat")  # для стража (_деплой/straz.py)
    fails = 0
    while True:
        try:
            await game.tick()
            fails = 0
        except Exception as e:
            fails += 1
            log.warning("такт: %s", e)
        try:
            with open(heart, "w") as f:
                json.dump({"ts": time.time(), "fails": fails}, f)
        except OSError:
            pass
        await asyncio.sleep(C.POLL_SECONDS)


async def main():
    if not C.BOT_TOKEN:
        raise SystemExit("Нет BOT_TOKEN в .env")
    asyncio.create_task(loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
