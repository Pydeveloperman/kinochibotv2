from config import ADMIN_IDS
from database import _is_db_admin, get_channels
from telegram.error import TelegramError

_bot_username: str = ""

admin_state: dict = {}


def is_admin(uid) -> bool:
    return uid in ADMIN_IDS or _is_db_admin(uid)


def esc(text) -> str:
    return (str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


async def bot_username(context) -> str:
    global _bot_username
    if not _bot_username:
        me = await context.bot.get_me()
        _bot_username = me.username
    return _bot_username


async def check_sub(uid, context) -> list:
    result = []
    for ch_id, ch_name, link in get_channels():
        try:
            m = await context.bot.get_chat_member(chat_id=ch_id, user_id=uid)
            if m.status in ("left", "kicked", "banned"):
                result.append((ch_name, link or ch_id))
        except TelegramError:
            result.append((ch_name, link or ch_id))
    return result


async def send_sub_prompt(message, missing):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    kb = [[InlineKeyboardButton(f"📢 {n}", url=l)] for n, l in missing]
    kb.append([InlineKeyboardButton("✅ Obuna bo'ldim", callback_data="check_sub")])
    lines = "\n".join(f"• {n}" for n, _ in missing)
    await message.reply_text(
        f"⚠️ <b>Quyidagi kanallarga obuna bo'ling:</b>\n\n{lines}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb)
    )
