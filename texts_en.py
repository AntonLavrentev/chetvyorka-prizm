from texts import LINE, num, num_f, seats, short  # noqa: F401
"""English screens. Lingva Linda, v1 03.12 — translation of texts.py v2 (Kassa Kira).
ADMIN_*, SUMMARY*, CHANNEL_*, NEWS*, START stay Russian (taken from texts.py).
No question marks, no income promises, no price-growth promises."""

# ---------- leagues ----------
LEAGUE_NAME = {"start": "🌱 Starter League", "first": "💎 First League", "gold": "👑 Gold League"}
LEAGUE_DESC = {
    "start": (
        "🌱 <b>STARTER LEAGUE</b>\n"
        f"{'━' * 15}\n"
        "Stakes the size of a coffee: <b>1 · 2 · 3 PRIZM</b>.\n\n"
        "Learn the moves here: send the exact amount to the cent, catch your block "
        "and watch the blockchain name the winner.\n"
        "Lose — no big deal. Win — nice."
    ),
    "first": (
        "💎 <b>FIRST LEAGUE</b>\n"
        f"{'━' * 15}\n"
        "Stakes with character: <b>100 · 500 · 1,000 PRIZM</b>.\n"
        "Pot — up to <b>4,000 PRIZM</b>.\n\n"
        "Four players, one block, zero middlemen. "
        "For those who already know the way to the bot wallet and never mix up the cents."
    ),
    "gold": (
        "👑 <b>GOLD LEAGUE</b>\n"
        f"{'━' * 15}\n"
        "Stakes: <b>100,000 · 500,000 · 1,000,000 PRIZM</b>.\n"
        "Pot — up to <b>4,000,000 PRIZM</b>.\n\n"
        "Chance to take the pot — <b>1 in 4</b>. A couple of minutes, one block, no middlemen. "
        "The winner gets every last coin: the bot pays the network fee from its own reserve.\n\n"
        "Come with a cool head and a warm wallet. "
        "Stake only what you are ready to let go."
    ),
}
CHOOSE_LEAGUE = (
    "🎲 <b>PRIZM FOUR</b>\n"
    f"{'━' * 15}\n"
    "4 players · 1 winner · the whole pot\n"
    "🔗 The blockchain picks the winner\n"
    "💯 Zero bot commission\n"
    f"{'━' * 15}\n"
    "Pick a league ⬇️"
)
BTN_BACK = "⬅️ All leagues"

# ---------- menu ----------
BTN_PLAY = "🎲 Place a bet"
BTN_GAMES = "📜 My games"
BTN_RULES = "📖 Rules"

RULES = (
    "📖 <b>Rules</b>\n"
    f"{LINE}\n"
    "1️⃣ Pick a league and a stake:\n"
    "   🌱 Starter — 1 · 2 · 3\n"
    "   💎 First — 100 · 500 · 1,000\n"
    "   👑 Gold — 100,000 · 500,000 · 1,000,000\n"
    "2️⃣ The bot gives you your amount — for example <b>100.37</b>\n"
    "3️⃣ Send it to the bot wallet\n"
    "4️⃣ Fourth player in — a PRIZM block names the winner\n"
    "5️⃣ The pot goes to the winner's wallet automatically\n\n"
    "⏳ Room not full in 12 h — all stakes go back.\n"
    "🔍 Anyone can recheck any result: the formula is open on <a href=\"https://github.com/AntonLavrentev/chetvyorka-prizm\">GitHub</a>."
)

# ---------- payment ----------
PAY = (
    "{league} · <b>stake {stake} PRIZM</b> · room #{room}\n"
    "{seats}  {n} of 4\n"
    f"{LINE}\n"
    "<b>Send exactly:</b>\n"
    "💰 <code>{amount}</code> PRIZM\n\n"
    "<b>To the bot wallet:</b>\n"
    "<code>{account}</code>\n"
    f"{LINE}\n"
    "⚠️ Exact to the cent. The cents are your personal code — that's how the bot spots your bet.\n"
    "👆 Tap the amount or the address to copy.\n"
    "Winnings or refunds go to the wallet you paid from.{left}"
)
LEFT = "\n\n⏳ Stakes return in: {h} h. Bring a friend — the four fill up faster."
BUSY = "99 people are already paying for this stake. Pick another stake or come back in an hour."
PAUSED = "⏸ Bets are on pause. Back soon — open rooms will finish their game."
INVITE = "Join PRIZM Four: four stakes, one pot, the blockchain picks the winner. We're one short — you."

# ---------- game ----------
BET_OK = (
    "✅ <b>Bet accepted</b>\n"
    "Room #{room} · {stake} PRIZM\n"
    "{seats}  you are {n} of 4\n\n"
    "Waiting for the rest. Bring a friend with the button below the instructions."
)
ROOM_FULL = (
    "🔥 <b>The four are in!</b>\n"
    "Room #{room} · {seats}\n\n"
    "The next PRIZM block names the winner — a couple of minutes."
)

RESULT = (
    "🏁 <b>Result · room #{room}</b>\n"
    f"{LINE}\n"
    "{players}\n"
    f"{LINE}\n"
    "🏆 Winner: player #{n}\n"
    "💰 Pot: <b>{bank:g} PRIZM</b>\n\n"
    "{you_line}"
)
PLAYER = "{icon} Player #{k} · wallet {wallet}{mark}"
YOU_WIN = "🎉 <b>It's you! The pot is already flying to your wallet.</b>"
YOU_LOSE = "You are player #{you}. This time the pot went next door. New room — button «🎲 Place a bet»."
PLUS_ONE = "🟢 +1 player in room #{room}\n{seats}\n\n{tail}"
PLUS_LAST = "🔥 One seat left. Bring a friend — and a PRIZM block names the winner."
PLUS_MORE = "Seats left: {left}. A friend with a stake closes the room faster."
BTN_CHANNEL_PLAY = "🎲 Play PRIZM Four"
COLLECTOR_PROGRESS = "👥 Friends in the game: {n} of {need}. Three friends with a stake — 🏅 Collector status."
COLLECTOR_YES = "🏅 Collector status · friends in the game: {n}"
COLLECTOR_STEP = "👥 Your friend placed a first bet. Friends in the game: {n} of {need} to 🏅 Collector status."
COLLECTOR_NEW = ("🏅 <b>You are a Collector!</b>\n\nThree friends came through your link and played. "
                 "The status is already in «📜 My games». Collectors are the backbone of the PRIZM community.")
BADGE_MEMBER = " 🛡"
BADGE_HOLDER = " 🛡 Holder"
BADGE_GUARD = " 🛡 Guardian {d}"
TO_GUARDIANS = ("🛡 Coins in your wallet keep working without the game: paramining adds new PRIZM. "
                "Hold 1,000 PRIZM or more — become a Guardian, and the 🛡 badge shows next to your wallet in results.")
BTN_GUARDIANS = "🛡 Become a PRIZM Guardian"
BTN_FUND = "💛 Bot fund"
BTN_TIP = "💛 Tip the bot 1 %"
FUND = ("💛 <b>Bot fund</b>\n" + LINE + "\n"
        "The bot takes no commission from games. The fund pays network fees for payouts and keeps PRIZM Four growing.\n\n"
        "Raised: <b>{fund} PRIZM</b>\n\n"
        "Support: any amount ending in <b>.66</b> to the wallet\n<code>{account}</code>\n"
        "For example 10.66 or 100.66 — the bot reads the cents as a donation, not a bet.")
TIP = ("💛 Thanks for the generosity.\n\n"
       "1 % of the pot: send <b>{amount} PRIZM</b>\nto the wallet <code>{account}</code>\n\n"
       "Cents .66 mark a donation. The amount goes to the Bot fund.")
BTN_PAID = "✅ I've paid"
REMIND = ("⏰ Your seat in the room is waiting.\n\n"
          "Send exactly <b>{amount} PRIZM</b>\nto the wallet <code>{account}</code>\n\n"
          "The amount is valid for {h} h more. Sent it — tap «✅ I've paid».")
PAID_OK = "✅ Bet accepted, you're in the room. The result will land here by itself."
PAID_WAIT = ("🔎 No transfer of {amount} PRIZM on the blockchain yet. A PRIZM block takes about a minute, "
             "the bot checks the wallet every minute and will message you once the bet arrives.\n\n"
             "Double-check the amount: the cents are your code — without them the bot can't spot your bet.")
PAID_EXPIRED = "⌛ This amount has expired. New amount — button «🎲 Place a bet»."
BTN_PROOF = "🔍 Verify fairness"
PROOF = (
    "🔍 <b>Verification · room #{room}</b>\n"
    f"{LINE}\n"
    "PRIZM block: <code>{block}</code>\n\n"
    "Bets in order:\n{txs}\n\n"
    "Formula: sha256(«block:room») mod 4 → <b>{idx}</b> → player #{n}\n\n"
    "🌐 Recheck in your browser: <a href=\"https://antonlavrentev.github.io/chetvyorka-prizm/?block={block}&amp;room={room}&amp;lang=en\">verification page</a>\n\n"
    "Or on your own computer:\n<code>python proverka.py {block} {room}</code>\n\n📂 Code and formula: <a href=\"https://github.com/AntonLavrentev/chetvyorka-prizm\">GitHub</a>"
)

SENT = "💸 Sent <b>{amount:g} PRIZM</b>\nTransaction: <code>{tx}</code>"
REFUND = "↩️ Refunding <b>{amount:g} PRIZM</b>: {reason}."
TIMEOUT = "⏳ Room #{room} didn't fill up in {h} h. Stakes are heading back to the wallets — coins intact."

MY_EMPTY = "📜 No games yet. First bet — button «🎲 Place a bet»."
MY_HEAD = "📜 <b>My games</b>\n" + LINE
MY_ROW = "Room #{room} · {stake} PRIZM · {status}"
ST_WIN = "🏆 won {bank:g}"
ST_LOSE = "lost"
ST_OPEN = "⏳ waiting for players {seats}"
ST_DRAW = "🔥 drawing"
ST_BACK = "↩️ refund"

BTN_INVITE = "👥 Invite a friend"
BTN_PLAY_INLINE = "🎲 Place a bet"

# ---------- language switch ----------
LANG_BTN = "🌐 Русский"

# 03.12, Евдокия: язык, причины возврата, числа через запятую
LANG_DONE = "🌐 Language — English."
REASON = {
    "сумма выдана больше 12 ч назад": "this amount was issued more than 12 h ago",
    "сумма не совпала с выданной ботом": "the amount does not match the one the bot gave you",
    "приём ставок на паузе": "bets are paused",
    "в этой комнате ваша ставка уже есть": "you already have a bet in this room",
    "комната не собралась": "the room did not fill up",
}


def num(n) -> str:
    return f"{int(n):,}"


def num_f(x: float) -> str:
    whole = int(x)
    cents = round((x - whole) * 100)
    return f"{whole:,}" + (f".{cents:02d}" if cents else "")

# 03.12: update broadcast (Lingva Linda)
NEWS_UPDATE = (
    "🆕 <b>PRIZM Four: update 03.12</b>\n" + LINE + "\n"
    "⏰ Took an amount and didn't send it — the bot reminds you in 30 minutes. "
    "The «✅ I've paid» button shows whether the bot sees your transfer.\n\n"
    "🟢 Rooms come alive: the bot messages «+1 player» and «one seat left» as people join your table.\n\n"
    "📢 Results channel <a href=\"https://t.me/chetverka_prizm\">@chetverka_prizm</a> (in Russian): "
    "every finished room gets a post with wallets, winner and block.\n\n"
    "💛 «Bot fund» in the menu: donate any amount ending in .66. "
    "Winners can leave a 1 % tip if they like. The bot takes no commission from games.\n\n"
    "🏅 Collector status — three friends placed a bet through your link.\n\n"
    "🛡 A badge next to the wallets of PRIZM Guardians. The «🌐 Русский» button switches the bot to Russian. "
    "Code and formula are on <a href=\"https://github.com/AntonLavrentev/chetvyorka-prizm\">GitHub</a>.\n" + LINE + "\n"
    "Every room gives you a 1 in 4 chance. Bring a friend — the table fills up faster."
)

# 03.12, wave 2 (Lingva Linda; TOP_POST stays Russian — channel post)
YOU_MARK = " ← you"
BTN_SUB = "🔔 Ping me at 3 of 4"
SUB_ON = "🔔 Done. When a {stake} PRIZM room is down to one free seat, the bot will message you."
SUB_OFF = "🔕 Alerts for {stake} PRIZM are off."
SUB_ALERT = ("🔔 <b>Room #{room} · {stake} PRIZM</b>\n{seats}\n\n"
             "One seat left. The fourth bet — and a PRIZM block names the winner.")
BTN_TAKE_SEAT = "🎲 Take the seat"
BTN_AGAIN = "🔁 Again · {stake}"
ROOM_2H = ("⏳ Room #{room}: stakes return in 2 hours.\n{seats}\n\n"
           "Players missing: {left}. Bring a friend — the table fills up sooner.")
MY_TOTALS = "Played: {games} · wins: {wins} · won: {won} PRIZM"
BTN_INVITE_MENU = "👥 Invite a friend"
INVITE_MENU = ("👥 Your personal link — button below. "
               "Three friends bet through it — and you get 🏅 Collector status.")
INLINE_CARD = ("🎲 <b>PRIZM Four</b> · {league}\n"
               "Room #{room} · stake {stake} PRIZM\n{seats}  free seats: {left}\n\n"
               "Four stakes — one pot. A PRIZM block picks the winner.")
GOLDEN = ("✨ <b>PRIZM Four Golden Hour</b>\n" + LINE + "\n"
          "Friday, 20:00 MSK — everyone at the tables. Rooms fill in minutes, the chance is 1 in 4, a PRIZM block names the winner.\n\n"
          "Pick a stake and bring a friend.")
