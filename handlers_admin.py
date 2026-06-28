"""
Admin handlerlari:
  cmd_admin, cmd_cancel, cmd_delchannel,
  on_admin_cb, handle_admin_input, handle_admin_media
"""

import asyncio
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.error import TelegramError, BadRequest, Forbidden, ChatMigrated

from config import ADMIN_IDS
from database import (
    get_movie_count, get_user_count, get_today_users, get_total_views,
    get_top_movies, get_all_movies, search_movies, get_movie_by_code,
    add_movie, add_movie_paid, delete_movie, rename_movie,
    validate_movie_code, code_exists,
    get_paid_movie_count, get_total_revenue, get_recent_purchases,
    get_all_active_user_ids, mark_blocked,
    get_user_count, get_user_info, ban_user, unban_user, get_recent_users,
    get_channels, add_channel, remove_channel,
    get_admins, add_admin, remove_admin,
    get_ref_reward, set_ref_reward, get_top_referrers,
    get_user_balance, add_balance, deduct_balance,
    get_promo, create_promo, use_promo, has_used_promo,
    get_all_promos, deactivate_promo,
    get_forward_protect, toggle_forward_protect,
    add_movie_part, get_movie_parts, get_movie_part_count,
    delete_movie_parts, get_next_part_num,
)
from helpers import is_admin, esc, bot_username, admin_state

log = logging.getLogger(__name__)

BACK = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Bosh menyu", callback_data="adm|back")]])

# Kod turi tugmalari (free va paid uchun alohida callback_data prefix)
def _code_type_kb(prefix: str):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔢 Faqat raqamlar",  callback_data=f"adm|{prefix}|digits"),
            InlineKeyboardButton("🔡 Faqat harflar",   callback_data=f"adm|{prefix}|letters"),
        ],
        [
            InlineKeyboardButton("🔀 Raqam + harflar", callback_data=f"adm|{prefix}|mixed"),
        ],
        [InlineKeyboardButton("🔙 Bekor qilish", callback_data="adm|back")],
    ])


def _code_type_hint(kind: str) -> str:
    if kind == "digits":
        return "Faqat <b>raqamlar</b>: masalan <code>123456</code>, <code>007007</code>"
    if kind == "letters":
        return "Faqat <b>harflar</b>: masalan <code>ACTION</code>, <code>AVATAR</code>"
    return "<b>Aralash</b> harf+raqam: masalan <code>AB12CD</code>, <code>VIP123</code>"


def _validate_code_type(code: str, kind: str) -> bool:
    c = code.upper()
    if kind == "digits":
        return c.isdigit()
    if kind == "letters":
        return c.isalpha()
    return c.isalnum()  # mixed


# ─────────────────────────────────────────────
# ADMIN MENU
# ─────────────────────────────────────────────
def admin_kb():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎬 Kinolar",           callback_data="adm|movies"),
            InlineKeyboardButton("💰 Pulli kinolar",     callback_data="adm|paid_movies"),
        ],
        [
            InlineKeyboardButton("📊 Statistika",        callback_data="adm|stats"),
            InlineKeyboardButton("👥 Foydalanuvchilar",  callback_data="adm|users"),
        ],
        [
            InlineKeyboardButton("📢 Broadcast",         callback_data="adm|broadcast"),
            InlineKeyboardButton("📡 Kanallar",          callback_data="adm|channels"),
        ],
        [
            InlineKeyboardButton("👨‍💼 Adminlar",          callback_data="adm|admins"),
            InlineKeyboardButton("🔗 Referal stat.",     callback_data="adm|ref_stats"),
        ],
        [
            InlineKeyboardButton("🎁 Pul sovg'a / ayir", callback_data="adm|gift_balance"),
            InlineKeyboardButton("🎟 Promokodlar",        callback_data="adm|promos"),
        ],
    ])


async def show_menu(message, edit=False):
    fp = "🔒 Yoqilgan" if get_forward_protect() else "🔓 O'chirilgan"
    text = (
        f"👨‍💼 <b>Admin panel</b>\n\n"
        f"🎬 Kinolar: <b>{get_movie_count()}</b> ta\n"
        f"👥 Foydalanuvchilar: <b>{get_user_count()}</b> ta\n"
        f"🛡 Forward himoya: {fp}"
    )
    kb = admin_kb()
    if edit:
        await message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    else:
        await message.reply_text(text, parse_mode="HTML", reply_markup=kb)


# ─────────────────────────────────────────────
# COMMANDS
# ─────────────────────────────────────────────
async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Ruxsat yo'q.")
        return
    await show_menu(update.message)


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid in admin_state:
        del admin_state[uid]
        await update.message.reply_text("❌ Bekor qilindi.", reply_markup=BACK)
    else:
        await update.message.reply_text("Bekor qilinadigan narsa yo'q.")


async def cmd_delchannel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Ishlatish: /delchannel &lt;channel_id&gt;", parse_mode="HTML")
        return
    cid = context.args[0]
    ok = remove_channel(cid)
    text = f"✅ <code>{cid}</code> o'chirildi." if ok else f"❌ <code>{cid}</code> topilmadi."
    await update.message.reply_text(text, parse_mode="HTML")


# ─────────────────────────────────────────────
# CALLBACK HANDLER
# ─────────────────────────────────────────────
async def on_admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    if not is_admin(uid):
        await q.answer("⛔ Ruxsat yo'q.", show_alert=True)
        return
    await q.answer()

    # adm|codetype_free|digits => parts=[adm, codetype_free, digits]
    parts = q.data.split("|")
    action = parts[1]

    # Kod turi tanlash (3 qismli callback)
    if len(parts) == 3 and action in ("codetype_free", "codetype_paid"):
        kind = parts[2]  # digits | letters | mixed
        state = admin_state.get(uid)
        if not state:
            await q.answer("Sessiya muddati tugadi.", show_alert=True)
            return
        state["data"]["code_kind"] = kind
        state["step"] = "movie_code" if action == "codetype_free" else "paid_code"
        hint = _code_type_hint(kind)
        await q.edit_message_text(
            f"✅ Kod turi tanlandi: {hint}\n\n"
            f"📝 Endi kod yozing (1-20 belgi):\n\n"
            f"/cancel — bekor qilish",
            parse_mode="HTML"
        )
        return

    if action == "back":
        await show_menu(q.message, edit=True)

    elif action == "stats":
        mc = get_movie_count()
        uc = get_user_count()
        td = get_today_users()
        tv = get_total_views()
        pc = get_paid_movie_count()
        rev = get_total_revenue()
        fp = "🔒 Yoqilgan" if get_forward_protect() else "🔓 O'chirilgan"
        await q.edit_message_text(
            f"📊 <b>Statistika</b>\n\n"
            f"🎬 Kinolar: <b>{mc}</b> ta ({pc} ta pulli)\n"
            f"👥 Foydalanuvchilar: <b>{uc}</b> ta\n"
            f"📅 Bugun kelganlar: <b>{td}</b> ta\n"
            f"👁 Jami ko'rishlar: <b>{tv}</b> ta\n"
            f"⭐ Daromad: <b>{rev}</b> Stars\n"
            f"🛡 Forward himoya: {fp}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "🔒 Forward himoyani o'zgartirish",
                    callback_data="adm|toggle_protect"
                )],
                [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
            ])
        )

    elif action == "movies":
        movies = get_all_movies(20)
        if not movies:
            text = "📭 Hozircha kinolar yo'q."
        else:
            rows = "\n".join(
                f"• <code>{r['code']}</code> — {esc(r['title'][:28])} 👁{r['views']}"
                for r in movies
            )
            text = f"🎬 <b>Kinolar (oxirgi 20):</b>\n\n{rows}"
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("➕ Kino qo'shish",   callback_data="adm|add_movie"),
                InlineKeyboardButton("🗑 O'chirish",       callback_data="adm|delete_movie"),
            ],
            [
                InlineKeyboardButton("✏️ Nomini o'zgartir", callback_data="adm|rename_movie"),
                InlineKeyboardButton("🔍 Qidirish",        callback_data="adm|search_movie"),
            ],
            [
                InlineKeyboardButton("🏆 Top kinolar",     callback_data="adm|top_movies"),
                InlineKeyboardButton("📤 Kinoni yubor",    callback_data="adm|send_movie"),
            ],
            [
                InlineKeyboardButton("📂 Qism qo'shish",   callback_data="adm|add_part"),
                InlineKeyboardButton("🗂 Qismlarni ko'r",  callback_data="adm|view_parts"),
            ],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

    elif action == "add_movie":
        admin_state[uid] = {"step": "video", "data": {}}
        await q.edit_message_text(
            "🎬 <b>Kino qo'shish — 1/3</b>\n\n"
            "Video faylni yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "delete_movie":
        admin_state[uid] = {"step": "delete_code", "data": {}}
        await q.edit_message_text(
            "🗑 <b>Kino o'chirish</b>\n\n"
            "Kino kodini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "rename_movie":
        admin_state[uid] = {"step": "rename_code", "data": {}}
        await q.edit_message_text(
            "✏️ <b>Nomini o'zgartirish — 1/2</b>\n\n"
            "Kino kodini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "search_movie":
        admin_state[uid] = {"step": "search_q", "data": {}}
        await q.edit_message_text(
            "🔍 <b>Kino qidirish</b>\n\n"
            "Qidiruv so'zini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "top_movies":
        top = get_top_movies(10)
        if not top:
            text = "📭 Hozircha kinolar yo'q."
        else:
            rows = "\n".join(
                f"{i}. <code>{r['code']}</code> — {esc(r['title'][:25])} 👁<b>{r['views']}</b>"
                for i, r in enumerate(top, 1)
            )
            text = f"🏆 <b>Top {len(top)} kino:</b>\n\n{rows}"
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=BACK)

    elif action == "send_movie":
        admin_state[uid] = {"step": "send_movie_code", "data": {}}
        await q.edit_message_text(
            "📤 <b>Kinoni foydalanuvchiga yuborish — 1/2</b>\n\n"
            "Kino kodini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "add_part":
        admin_state[uid] = {"step": "part_code", "data": {}}
        await q.edit_message_text(
            "📂 <b>Qism qo\'shish — 1/2</b>\n\n"
            "Qaysi kinoga qism qo\'shmoqchisiz?\n"
            "Kino kodini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "view_parts":
        admin_state[uid] = {"step": "view_parts_code", "data": {}}
        await q.edit_message_text(
            "🗂 <b>Qismlarni ko\'rish</b>\n\n"
            "Kino kodini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "del_part":
        # adm|del_part|CODE|PARTNUM
        if len(parts) == 4:
            code_p = parts[2]
            part_n = int(parts[3])
            from database import db as _db
            with _db() as conn:
                conn.execute(
                    "DELETE FROM movie_parts WHERE movie_code=? AND part_num=?",
                    (code_p, part_n)
                )
            count = get_movie_part_count(code_p)
            await q.answer(f"✅ {part_n}-qism o\'chirildi.", show_alert=True)
            # Refresh view
            parts_list = get_movie_parts(code_p)
            movie = get_movie_by_code(code_p)
            m_title = movie["title"] if movie else code_p
            if not parts_list:
                await q.edit_message_text(
                    f"🗂 <b>{m_title}</b> — qismlar yo\'q.",
                    parse_mode="HTML", reply_markup=BACK
                )
            else:
                lines = "\n".join(
                    f"{p['part_num']}-qism: <code>{p['file_id'][:20]}...</code>"
                    + (f" — {p['title']}" if p['title'] else "")
                    for p in parts_list
                )
                kb_rows = [[InlineKeyboardButton(
                    f"🗑 {p['part_num']}-qismni o\'chir",
                    callback_data=f"adm|del_part|{code_p}|{p['part_num']}"
                )] for p in parts_list]
                kb_rows.append([InlineKeyboardButton("🔙 Orqaga", callback_data="adm|movies")])
                await q.edit_message_text(
                    f"🗂 <b>{m_title}</b> — {len(parts_list)} ta qism:\n\n{lines}",
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(kb_rows)
                )

    elif action == "toggle_protect":
        new_state = toggle_forward_protect()
        txt = "🔒 Forward himoyasi <b>yoqildi</b>." if new_state else "🔓 Forward himoyasi <b>o'chirildi</b>."
        await q.answer(txt.replace("<b>", "").replace("</b>", ""), show_alert=True)
        await show_menu(q.message, edit=True)

    elif action == "admins":
        db_admins = get_admins()
        lines = []
        for i, a in enumerate(db_admins, 1):
            uname = f"@{a['username']}" if a['username'] else "—"
            lines.append(
                f"{i}. {esc(a['full_name'])} ({uname})\n"
                f"   🆔 <code>{a['user_id']}</code>"
            )
        superadmins = "\n".join(f"• <code>{aid}</code>" for aid in ADMIN_IDS)
        text = (
            f"👨‍💼 <b>Adminlar boshqaruvi</b>\n\n"
            f"🔑 <b>Super adminlar:</b>\n{superadmins}\n\n"
        )
        if lines:
            text += f"➕ <b>Qo'shilgan adminlar ({len(db_admins)} ta):</b>\n" + "\n".join(lines)
        else:
            text += "➕ <b>Qo'shilgan adminlar:</b> yo'q"
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("➕ Admin qo'shish",  callback_data="adm|add_admin"),
                InlineKeyboardButton("➖ Admin o'chirish", callback_data="adm|del_admin"),
            ],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

    elif action == "add_admin":
        if uid not in ADMIN_IDS:
            await q.answer("❌ Faqat super admin yangi admin qo'sha oladi!", show_alert=True)
            return
        admin_state[uid] = {"step": "add_admin_id", "data": {}}
        await q.edit_message_text(
            "👨‍💼 <b>Admin qo'shish</b>\n\n"
            "Yangi admin Telegram ID sini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "del_admin":
        if uid not in ADMIN_IDS:
            await q.answer("❌ Faqat super admin adminni o'chira oladi!", show_alert=True)
            return
        db_admins = get_admins()
        if not db_admins:
            await q.answer("❌ O'chiriladigan admin yo'q.", show_alert=True)
            return
        admin_state[uid] = {"step": "del_admin_id", "data": {}}
        lines = "\n".join(
            f"• <code>{a['user_id']}</code> — {esc(a['full_name'])}" for a in db_admins
        )
        await q.edit_message_text(
            f"➖ <b>Admin o'chirish</b>\n\nMavjud adminlar:\n{lines}\n\n"
            f"O'chiriladigan admin ID sini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "paid_movies":
        paid_count = get_paid_movie_count()
        revenue = get_total_revenue()
        purchases = get_recent_purchases(8)
        lines = [
            f"• <code>{p['movie_code']}</code> {esc(p['title'][:18])} "
            f"— {p['stars']}⭐ | <code>{p['user_id']}</code>"
            for p in purchases
        ]
        sales_text = "\n".join(lines) if lines else "Hozircha sotuvlar yo'q."
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Pulli kino qo'shish", callback_data="adm|add_paid")],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(
            f"💰 <b>Pulli kinolar</b>\n\n"
            f"🎬 Soni: <b>{paid_count}</b> ta\n"
            f"⭐ Jami daromad: <b>{revenue}</b> Stars\n\n"
            f"📋 <b>So'nggi sotuvlar:</b>\n{sales_text}",
            parse_mode="HTML", reply_markup=kb
        )

    elif action == "add_paid":
        admin_state[uid] = {"step": "paid_video", "data": {}}
        await q.edit_message_text(
            "💰 <b>Pulli kino qo'shish — 1/5</b>\n\n"
            "Video faylni yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "ref_stats":
        top = get_top_referrers(10)
        reward = get_ref_reward()
        lines = [
            f"{i}. {'@'+r['username'] if r['username'] else esc(r['full_name'])} "
            f"— <b>{r['ref_count']}</b> ta | 💳{r['balance']:,} UZS"
            for i, r in enumerate(top, 1)
        ] if top else []
        text = (
            f"🔗 <b>Referal statistika</b>\n\n"
            f"💰 Har referal mukofoti: <b>{reward:,} UZS</b>\n\n"
            + (("👥 Top referralchilar:\n" + "\n".join(lines)) if lines else "📭 Hozircha referallar yo'q.")
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✏️ Mukofot narxini o'zgartirish", callback_data="adm|set_ref_reward")],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

    elif action == "set_ref_reward":
        reward = get_ref_reward()
        admin_state[uid] = {"step": "set_ref_reward", "data": {}}
        await q.edit_message_text(
            f"💰 <b>Referal mukofot narxini o'zgartirish</b>\n\n"
            f"Joriy narx: <b>{reward:,} UZS</b>\n\n"
            f"Yangi narxni yuboring (masalan: <code>10000</code>):\n\n"
            f"/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "gift_balance":
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("➕ Pul qo'shish",  callback_data="adm|gift_add"),
                InlineKeyboardButton("➖ Pul ayirish",   callback_data="adm|gift_sub"),
            ],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(
            "🎁 <b>Foydalanuvchi balansi</b>\n\nAmaliyotni tanlang:",
            parse_mode="HTML", reply_markup=kb
        )

    elif action in ("gift_add", "gift_sub"):
        op = "add" if action == "gift_add" else "sub"
        admin_state[uid] = {"step": "gift_uid", "data": {"op": op}}
        verb = "qo'shish" if op == "add" else "ayirish"
        await q.edit_message_text(
            f"{'➕' if op == 'add' else '➖'} <b>Balansdan pul {verb}</b>\n\n"
            f"Foydalanuvchi Telegram ID sini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "promos":
        promos = get_all_promos()
        if not promos:
            text = "🎟 <b>Promokodlar</b>\n\nHozircha promokodlar yo'q."
        else:
            lines = [
                f"{'✅' if p['is_active'] else '❌'} <code>{p['code']}</code> — "
                f"{p['amount']:,} UZS ({p['used_count']}/{p['max_uses']} marta)"
                for p in promos
            ]
            text = f"🎟 <b>Promokodlar ({len(promos)} ta):</b>\n\n" + "\n".join(lines)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Promokod yaratish",    callback_data="adm|create_promo")],
            [InlineKeyboardButton("❌ Promokodni o'chirish", callback_data="adm|del_promo")],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

    elif action == "create_promo":
        admin_state[uid] = {"step": "promo_code", "data": {}}
        await q.edit_message_text(
            "🎟 <b>Promokod yaratish — 1/3</b>\n\n"
            "Promokod matnini kiriting (harf va raqamlar):\n"
            "Masalan: <code>YANGI2025</code>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "del_promo":
        admin_state[uid] = {"step": "del_promo_code", "data": {}}
        await q.edit_message_text(
            "❌ <b>Promokodni o'chirish</b>\n\n"
            "O'chiriladigan promokod kodini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "add_ch":
        admin_state[uid] = {"step": "add_channel", "data": {}}
        await q.edit_message_text(
            "📡 <b>Kanal qo'shish</b>\n\n"
            "Kanal username yoki ID sini yuboring:\n"
            "Masalan: <code>@mening_kanalim</code> yoki <code>-1001234567890</code>\n\n"
            "⚠️ Bot kanalda admin bo'lishi shart!\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "channels":
        channels = get_channels()
        if not channels:
            text = "📭 Majburiy obuna kanallari yo'q."
        else:
            rows = "\n".join(
                f"{i}. {esc(r['channel_name'])} (<code>{r['channel_id']}</code>)"
                for i, r in enumerate(channels, 1)
            )
            text = (
                f"📡 <b>Majburiy obuna kanallar:</b>\n\n{rows}\n\n"
                f"O'chirish: /delchannel &lt;channel_id&gt;"
            )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Kanal qo'shish", callback_data="adm|add_ch")],
            [InlineKeyboardButton("🔙 Orqaga", callback_data="adm|back")],
        ])
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

    elif action == "users":
        users = get_recent_users(15)
        total = get_user_count()
        if not users:
            await q.edit_message_text("📭 Hozircha foydalanuvchilar yo'q.", reply_markup=BACK)
            return
        lines = []
        for r in users:
            uname = f"@{r['username']}" if r['username'] else "—"
            status = "🚫" if r['is_blocked'] else "✅"
            lines.append(
                f"{status} {esc(r['full_name'])} ({uname})\n"
                f"   <code>{r['id']}</code> | {str(r['joined_at'])[:10]}"
            )
        await q.edit_message_text(
            f"👥 <b>So'nggi foydalanuvchilar (jami: {total}):</b>\n\n" + "\n".join(lines),
            parse_mode="HTML", reply_markup=BACK
        )

    elif action == "broadcast":
        admin_state[uid] = {"step": "broadcast", "data": {}}
        await q.edit_message_text(
            "📢 <b>Xabar yuborish</b>\n\n"
            "Barcha foydalanuvchilarga yuboriladigan xabarni yuboring.\n"
            "✅ Matn, rasm, video, audio — istalgan media\n\n"
            "/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif action == "ban":
        admin_state[uid] = {"step": "ban_uid", "data": {}}
        await q.edit_message_text(
            "🚫 <b>Ban / Unban</b>\n\n"
            "Foydalanuvchi ID sini yuboring.\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )


# ─────────────────────────────────────────────
# ADMIN INPUT (matn xabarlari)
# ─────────────────────────────────────────────
async def handle_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid  = update.effective_user.id
    state = admin_state.get(uid)
    if not state:
        return
    step = state["step"]
    msg  = update.message

    # ════════════════════════════════════════
    # BEPUL KINO
    # ════════════════════════════════════════

    # 1/3 — Video
    if step == "video":
        if not msg.video:
            await msg.reply_text("❗ Video fayl yuboring (forward ham bo\'ladi).")
            return
        state["data"]["file_id"] = msg.video.file_id
        state["step"] = "free_title"
        await msg.reply_text(
            "✅ Video qabul qilindi!\n\n"
            "📝 <b>2/3 — Kino nomini yuboring:</b>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    # 2/3 — Nom
    elif step == "free_title":
        title = (msg.text or "").strip()
        if not title:
            await msg.reply_text("❗ Nom bo'sh bo'lmasin.")
            return
        state["data"]["title"] = title
        state["step"] = "free_codetype"
        await msg.reply_text(
            f"✅ Nom: <b>{esc(title)}</b>\n\n"
            f"🔑 <b>3/3 — Kod turini tanlang:</b>",
            parse_mode="HTML",
            reply_markup=_code_type_kb("codetype_free")
        )

    elif step == "free_codetype":
        await msg.reply_text(
            "☝️ Iltimos, yuqoridagi tugmalardan kod turini tanlang.",
            reply_markup=_code_type_kb("codetype_free")
        )

    elif step == "paid_codetype":
        await msg.reply_text(
            "☝️ Iltimos, yuqoridagi tugmalardan kod turini tanlang.",
            reply_markup=_code_type_kb("codetype_paid")
        )

    # Kod kiritish — bepul kino
    elif step == "movie_code":
        raw = (msg.text or "").strip().upper()
        kind = state["data"].get("code_kind", "mixed")
        if not validate_movie_code(raw):
            await msg.reply_text("❗ Kod 1-20 belgi bo\'lishi kerak (faqat harf/raqam).\nMasalan: <code>A</code>, <code>AB12CD</code>", parse_mode="HTML")
            return
        if not _validate_code_type(raw, kind):
            hint = _code_type_hint(kind)
            await msg.reply_text(f"❗ Tur mos emas. {hint}")
            return
        if code_exists(raw):
            await msg.reply_text(f"❗ <code>{raw}</code> kodi allaqachon mavjud. Boshqa kod kiriting.", parse_mode="HTML")
            return
        title   = state["data"]["title"]
        file_id = state["data"]["file_id"]
        add_movie(title, file_id, uid, raw)
        del admin_state[uid]
        uname = await bot_username(context)
        deep_link = f"https://t.me/{uname}?start={raw}"
        await msg.reply_text(
            f"✅ <b>Kino qo'shildi!</b>\n\n"
            f"🎬 Nomi: <b>{esc(title)}</b>\n"
            f"🔑 Kodi: <code>{raw}</code>\n"
            f"🔗 Deep link: {deep_link}",
            parse_mode="HTML", reply_markup=BACK
        )

    # ════════════════════════════════════════
    # PULLI KINO
    # ════════════════════════════════════════

    # 1/5 — Video
    elif step == "paid_video":
        if not msg.video:
            await msg.reply_text("❗ Video fayl yuboring (forward ham bo\'ladi).")
            return
        state["data"]["file_id"] = msg.video.file_id
        state["step"] = "paid_title"
        await msg.reply_text(
            "✅ Video qabul qilindi!\n\n"
            "📝 <b>2/5 — Kino nomini yuboring:</b>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    # 2/5 — Nom
    elif step == "paid_title":
        title = (msg.text or "").strip()
        if not title:
            await msg.reply_text("❗ Nom bo'sh bo'lmasin.")
            return
        state["data"]["title"] = title
        state["step"] = "paid_codetype"
        await msg.reply_text(
            f"✅ Nom: <b>{esc(title)}</b>\n\n"
            f"🔑 <b>3/5 — Kod turini tanlang:</b>",
            parse_mode="HTML",
            reply_markup=_code_type_kb("codetype_paid")
        )

    # 3/5 — Kod kiritish
    elif step == "paid_code":
        raw = (msg.text or "").strip().upper()
        kind = state["data"].get("code_kind", "mixed")
        if not validate_movie_code(raw):
            await msg.reply_text("❗ Kod 1-20 belgi bo\'lishi kerak (faqat harf/raqam).\nMasalan: <code>A</code>, <code>AB12CD</code>", parse_mode="HTML")
            return
        if not _validate_code_type(raw, kind):
            hint = _code_type_hint(kind)
            await msg.reply_text(f"❗ Tur mos emas. {hint}")
            return
        if code_exists(raw):
            await msg.reply_text(f"❗ <code>{raw}</code> kodi allaqachon mavjud. Boshqa kod kiriting.", parse_mode="HTML")
            return
        state["data"]["code"] = raw
        state["step"] = "paid_price"
        await msg.reply_text(
            f"✅ Kod: <code>{raw}</code>\n\n"
            f"⭐ <b>4/5 — Stars narxini yuboring:</b>\n"
            f"Masalan: <code>50</code> (1-2500)\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    # 4/5 — Stars narxi
    elif step == "paid_price":
        price_str = (msg.text or "").strip()
        if not price_str.isdigit() or not (1 <= int(price_str) <= 2500):
            await msg.reply_text("❗ Narx 1 dan 2500 gacha bo'lishi kerak.")
            return
        state["data"]["price"] = int(price_str)
        state["step"] = "paid_price_uzs"
        await msg.reply_text(
            f"✅ Stars narxi: <b>{state['data']['price']} ⭐</b>\n\n"
            f"💳 <b>5/5 — Balans (UZS) narxini yuboring:</b>\n"
            f"Masalan: <code>50000</code>\n"
            f"Balansdan sotib olish kerak bo'lmasa — <code>0</code>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    # 5/5 — UZS narxi va saqlash
    elif step == "paid_price_uzs":
        uzs_str = (msg.text or "").strip()
        if not uzs_str.isdigit():
            await msg.reply_text("❗ Faqat raqam kiriting.")
            return
        price_uzs = int(uzs_str)
        price     = state["data"]["price"]
        title     = state["data"]["title"]
        file_id   = state["data"]["file_id"]
        code      = state["data"]["code"]
        del admin_state[uid]
        add_movie_paid(title, file_id, uid, price, price_uzs, code)
        uname = await bot_username(context)
        deep_link = f"https://t.me/{uname}?start={code}"
        uzs_line = f"\n💳 Balansdan: <b>{price_uzs:,} UZS</b>" if price_uzs else "\n💳 Balansdan sotib olish: <b>o'chirilgan</b>"
        await msg.reply_text(
            f"✅ <b>Pulli kino qo'shildi!</b>\n\n"
            f"🎬 Nomi: <b>{esc(title)}</b>\n"
            f"🔑 Kodi: <code>{code}</code>\n"
            f"⭐ Stars narxi: <b>{price}</b>{uzs_line}\n"
            f"🔗 Deep link: {deep_link}",
            parse_mode="HTML", reply_markup=BACK
        )

    # ════════════════════════════════════════
    # BOSHQA STEPLAR
    # ════════════════════════════════════════

    elif step == "delete_code":
        code = (msg.text or "").strip().upper()
        ok = delete_movie(code)
        del admin_state[uid]
        text = (f"✅ <code>{code}</code> o'chirildi." if ok
                else f"❌ <code>{code}</code> topilmadi.")
        await msg.reply_text(text, parse_mode="HTML", reply_markup=BACK)

    elif step == "rename_code":
        code = (msg.text or "").strip().upper()
        row = get_movie_by_code(code)
        if not row:
            await msg.reply_text(f"❌ <code>{esc(code)}</code> kodi topilmadi.", parse_mode="HTML")
            return
        state["data"]["rename_code"] = code
        state["step"] = "rename_title"
        await msg.reply_text(
            f"✏️ Joriy nomi: <b>{esc(row['title'])}</b>\n\n"
            f"Yangi nomni yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif step == "rename_title":
        new_title = (msg.text or "").strip()
        if not new_title:
            await msg.reply_text("❗ Nom bo'sh bo'lmasin.")
            return
        code = state["data"]["rename_code"]
        rename_movie(code, new_title)
        del admin_state[uid]
        await msg.reply_text(
            f"✅ Nom o'zgartirildi!\n\n"
            f"🔑 Kod: <code>{code}</code>\n"
            f"📝 Yangi nom: <b>{esc(new_title)}</b>",
            parse_mode="HTML", reply_markup=BACK
        )

    elif step == "search_q":
        q_text = (msg.text or "").strip()
        if not q_text:
            await msg.reply_text("❗ Qidiruv so'zini kiriting.")
            return
        del admin_state[uid]
        results = search_movies(q_text)
        if not results:
            text = f"🔍 <b>'{esc(q_text)}'</b> — hech narsa topilmadi."
        else:
            rows = "\n".join(
                f"• <code>{r['code']}</code> — {esc(r['title'])} 👁{r['views']}"
                for r in results
            )
            text = f"🔍 <b>'{esc(q_text)}'</b> natijalari:\n\n{rows}"
        await msg.reply_text(text, parse_mode="HTML", reply_markup=BACK)

    elif step == "broadcast":
        from_chat_id = msg.chat_id
        message_id   = msg.message_id
        reply_markup = msg.reply_markup
        del admin_state[uid]
        user_ids = get_all_active_user_ids()
        total = len(user_ids)
        if total == 0:
            await msg.reply_text("📭 Aktiv foydalanuvchilar yo'q.", reply_markup=BACK)
            return
        progress = await msg.reply_text(f"📤 Yuborilmoqda... 0/{total}")
        success = failed = 0
        for i, chat_id in enumerate(user_ids, 1):
            try:
                if reply_markup:
                    await context.bot.forward_message(
                        chat_id=chat_id, from_chat_id=from_chat_id, message_id=message_id
                    )
                else:
                    await context.bot.copy_message(
                        chat_id=chat_id, from_chat_id=from_chat_id, message_id=message_id
                    )
                success += 1
            except Forbidden:
                mark_blocked(chat_id)
                failed += 1
            except (BadRequest, ChatMigrated):
                failed += 1
            except TelegramError as e:
                log.warning("Broadcast xato %s: %s", chat_id, e)
                failed += 1
            if i % 20 == 0 or i == total:
                try:
                    await progress.edit_text(f"📤 Yuborilmoqda... {i}/{total}")
                except BadRequest:
                    pass
            await asyncio.sleep(0.035)
        await progress.edit_text(
            f"✅ <b>Broadcast yakunlandi!</b>\n\n"
            f"✔️ Muvaffaqiyatli: <b>{success}</b>\n"
            f"❌ Xato: <b>{failed}</b>\n"
            f"📊 Jami: <b>{total}</b>",
            parse_mode="HTML", reply_markup=BACK
        )

    elif step == "ban_uid":
        inp = (msg.text or "").strip()
        if not inp.lstrip("-").isdigit():
            await msg.reply_text("❗ To'g'ri Telegram ID yuboring.")
            return
        target_uid = int(inp)
        if target_uid in ADMIN_IDS:
            await msg.reply_text("❌ Adminni ban qilib bo'lmaydi.")
            return
        del admin_state[uid]
        user = get_user_info(target_uid)
        if not user:
            await msg.reply_text(f"❌ <code>{target_uid}</code> topilmadi.", parse_mode="HTML", reply_markup=BACK)
            return
        if user["is_blocked"]:
            unban_user(target_uid)
            icon, txt = "🟢", "Unban qilindi"
        else:
            ban_user(target_uid)
            icon, txt = "🔴", "Ban qilindi"
        uname = f"@{user['username']}" if user['username'] else "—"
        await msg.reply_text(
            f"{icon} <b>{txt}</b>\n\n👤 {esc(user['full_name'])} ({uname})\n🆔 <code>{target_uid}</code>",
            parse_mode="HTML", reply_markup=BACK
        )

    elif step == "send_movie_code":
        code = (msg.text or "").strip().upper()
        row = get_movie_by_code(code)
        if not row:
            await msg.reply_text(f"❌ <code>{esc(code)}</code> topilmadi.", parse_mode="HTML")
            return
        state["data"]["send_file_id"] = row["file_id"]
        state["data"]["send_title"]   = row["title"]
        state["step"] = "send_movie_uid"
        await msg.reply_text(
            f"✅ Kino: <b>{esc(row['title'])}</b>\n\n"
            f"Foydalanuvchi Telegram ID sini yuboring:\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif step == "send_movie_uid":
        inp = (msg.text or "").strip()
        if not inp.lstrip("-").isdigit():
            await msg.reply_text("❗ To'g'ri Telegram ID yuboring.")
            return
        target_uid = int(inp)
        del admin_state[uid]
        uname_bot = await bot_username(context)
        try:
            await context.bot.send_video(
                chat_id=target_uid,
                video=state["data"]["send_file_id"],
                caption=(
                    f"🎬 <b>{esc(state['data']['send_title'])}</b>\n"
                    f"{'─'*28}\n✅ Kino muvaffaqiyatli yuklandi!\n\n🤖 Bot: @{uname_bot}"
                ),
                parse_mode="HTML",
                protect_content=get_forward_protect()
            )
            await msg.reply_text(
                f"✅ <b>{esc(state['data']['send_title'])}</b> → <code>{target_uid}</code> ga yuborildi.",
                parse_mode="HTML", reply_markup=BACK
            )
        except TelegramError as e:
            await msg.reply_text(f"❌ Yuborib bo'lmadi:\n<code>{esc(str(e))}</code>", parse_mode="HTML", reply_markup=BACK)

    elif step == "add_admin_id":
        inp = (msg.text or "").strip()
        if not inp.lstrip("-").isdigit():
            await msg.reply_text("❗ To'g'ri Telegram ID yuboring.")
            return
        target_uid = int(inp)
        if target_uid in ADMIN_IDS:
            await msg.reply_text("⚠️ Bu foydalanuvchi allaqachon super admin.")
            return
        del admin_state[uid]
        user = get_user_info(target_uid)
        if not user:
            await msg.reply_text(f"❌ <code>{target_uid}</code> topilmadi.", parse_mode="HTML", reply_markup=BACK)
            return
        ok = add_admin(target_uid, user["username"], user["full_name"], uid)
        uname = f"@{user['username']}" if user['username'] else "—"
        if ok:
            await msg.reply_text(
                f"✅ <b>Admin qo'shildi!</b>\n\n👤 {esc(user['full_name'])} ({uname})\n🆔 <code>{target_uid}</code>",
                parse_mode="HTML", reply_markup=BACK
            )
        else:
            await msg.reply_text(f"⚠️ <code>{target_uid}</code> allaqachon admin.", parse_mode="HTML", reply_markup=BACK)

    elif step == "del_admin_id":
        inp = (msg.text or "").strip()
        if not inp.lstrip("-").isdigit():
            await msg.reply_text("❗ To'g'ri Telegram ID yuboring.")
            return
        target_uid = int(inp)
        if target_uid in ADMIN_IDS:
            await msg.reply_text("❌ Super adminni o'chirib bo'lmaydi.")
            return
        del admin_state[uid]
        ok = remove_admin(target_uid)
        text = (f"✅ <code>{target_uid}</code> adminlikdan olindi." if ok
                else f"❌ <code>{target_uid}</code> adminlar ro'yxatida topilmadi.")
        await msg.reply_text(text, parse_mode="HTML", reply_markup=BACK)

    elif step == "gift_uid":
        inp = (msg.text or "").strip()
        if not inp.lstrip("-").isdigit():
            await msg.reply_text("❗ To'g'ri Telegram ID yuboring.")
            return
        target_uid = int(inp)
        user = get_user_info(target_uid)
        if not user:
            await msg.reply_text(f"❌ <code>{target_uid}</code> topilmadi.", parse_mode="HTML")
            return
        state["data"]["gift_uid"]  = target_uid
        state["data"]["gift_name"] = user["full_name"] or str(target_uid)
        state["step"] = "gift_amount"
        op = state["data"].get("op", "add")
        verb = "qo'shmoqchi" if op == "add" else "ayirmoqchi"
        cur_balance = get_user_balance(target_uid)
        uname = f"@{user['username']}" if user['username'] else esc(user['full_name'])
        action_verb = "qo'shish" if op == "add" else "ayirish"
        await msg.reply_text(
            f"✅ Foydalanuvchi: <b>{uname}</b>\n"
            f"💳 Joriy balansi: <b>{cur_balance:,} UZS</b>\n\n"
            f"Necha UZS {action_verb}ni xohlaysiz?\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif step == "gift_amount":
        inp = (msg.text or "").strip()
        if not inp.isdigit() or int(inp) < 1:
            await msg.reply_text("❗ Musbat son kiriting.")
            return
        amount = int(inp)
        target_uid = state["data"]["gift_uid"]
        gift_name  = state["data"]["gift_name"]
        op = state["data"].get("op", "add")
        del admin_state[uid]

        if op == "add":
            add_balance(target_uid, amount)
            new_balance = get_user_balance(target_uid)
            try:
                await context.bot.send_message(
                    chat_id=target_uid,
                    text=(
                        f"🎁 <b>Hisobingizga pul qo'shildi!</b>\n\n"
                        f"💰 Miqdor: <b>+{amount:,} UZS</b>\n"
                        f"💳 Yangi balans: <b>{new_balance:,} UZS</b>"
                    ),
                    parse_mode="HTML"
                )
            except TelegramError:
                pass
            await msg.reply_text(
                f"✅ <b>Qo'shildi!</b>\n\n"
                f"👤 {esc(gift_name)} (<code>{target_uid}</code>)\n"
                f"💰 <b>+{amount:,} UZS</b>\n"
                f"💳 Yangi balans: <b>{new_balance:,} UZS</b>",
                parse_mode="HTML", reply_markup=BACK
            )
        else:
            ok = deduct_balance(target_uid, amount)
            new_balance = get_user_balance(target_uid)
            if ok:
                try:
                    await context.bot.send_message(
                        chat_id=target_uid,
                        text=(
                            f"⚠️ <b>Hisobingizdan pul ayirildi.</b>\n\n"
                            f"💰 Miqdor: <b>-{amount:,} UZS</b>\n"
                            f"💳 Yangi balans: <b>{new_balance:,} UZS</b>"
                        ),
                        parse_mode="HTML"
                    )
                except TelegramError:
                    pass
                await msg.reply_text(
                    f"✅ <b>Ayirildi!</b>\n\n"
                    f"👤 {esc(gift_name)} (<code>{target_uid}</code>)\n"
                    f"💰 <b>-{amount:,} UZS</b>\n"
                    f"💳 Yangi balans: <b>{new_balance:,} UZS</b>",
                    parse_mode="HTML", reply_markup=BACK
                )
            else:
                await msg.reply_text(
                    f"❌ Balans yetarli emas!\n"
                    f"Mavjud: <b>{new_balance:,} UZS</b>",
                    parse_mode="HTML", reply_markup=BACK
                )

    elif step == "promo_code":
        code = (msg.text or "").strip().upper()
        if not code or not code.replace("_", "").isalnum() or len(code) < 3 or len(code) > 20:
            await msg.reply_text("❗ Kod 3-20 ta harf/raqamdan iborat bo'lsin.")
            return
        if get_promo(code):
            await msg.reply_text(f"❗ <code>{code}</code> allaqachon mavjud.", parse_mode="HTML")
            return
        state["data"]["promo_code"] = code
        state["step"] = "promo_amount"
        await msg.reply_text(
            f"✅ Kod: <code>{code}</code>\n\n"
            f"💰 <b>2/3 — Necha UZS berilsin?</b>\n"
            f"Masalan: <code>50000</code>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif step == "promo_amount":
        inp = (msg.text or "").strip()
        if not inp.isdigit() or int(inp) < 100:
            await msg.reply_text("❗ Kamida 100 UZS kiriting.")
            return
        state["data"]["promo_amount"] = int(inp)
        state["step"] = "promo_maxuses"
        await msg.reply_text(
            f"✅ Miqdor: <b>{int(inp):,} UZS</b>\n\n"
            f"🔢 <b>3/3 — Necha marta ishlatish mumkin?</b>\n"
            f"Masalan: <code>1</code> yoki <code>100</code>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif step == "promo_maxuses":
        inp = (msg.text or "").strip()
        if not inp.isdigit() or int(inp) < 1:
            await msg.reply_text("❗ Kamida 1 kiriting.")
            return
        max_uses = int(inp)
        code   = state["data"]["promo_code"]
        amount = state["data"]["promo_amount"]
        del admin_state[uid]
        ok = create_promo(code, amount, max_uses, uid)
        if ok:
            await msg.reply_text(
                f"✅ <b>Promokod yaratildi!</b>\n\n"
                f"🎟 Kod: <code>{code}</code>\n"
                f"💰 Miqdor: <b>{amount:,} UZS</b>\n"
                f"🔢 Limit: <b>{max_uses}</b> marta",
                parse_mode="HTML", reply_markup=BACK
            )
        else:
            await msg.reply_text("❌ Xato yuz berdi.", reply_markup=BACK)

    elif step == "del_promo_code":
        code = (msg.text or "").strip().upper()
        del admin_state[uid]
        ok = deactivate_promo(code)
        text = (f"✅ <code>{code}</code> o'chirildi." if ok
                else f"❌ <code>{code}</code> topilmadi.")
        await msg.reply_text(text, parse_mode="HTML", reply_markup=BACK)

    elif step == "set_ref_reward":
        inp = (msg.text or "").strip()
        if not inp.isdigit():
            await msg.reply_text("❗ Faqat butun son kiriting.", parse_mode="HTML")
            return
        amount = int(inp)
        set_ref_reward(amount)
        del admin_state[uid]
        await msg.reply_text(
            f"✅ <b>Referal mukofot narxi yangilandi!</b>\n\n"
            f"💰 Yangi narx: <b>{amount:,} UZS</b>",
            parse_mode="HTML", reply_markup=BACK
        )

    elif step == "part_code":
        code = (msg.text or "").strip().upper()
        row = get_movie_by_code(code)
        if not row:
            await msg.reply_text(
                f"❌ <code>{esc(code)}</code> kodi topilmadi. Qaytadan kiriting.",
                parse_mode="HTML"
            )
            return
        next_num = get_next_part_num(code)
        state["data"]["part_code"]  = code
        state["data"]["part_title"] = row["title"]
        state["step"] = "part_video"
        await msg.reply_text(
            f"✅ Kino: <b>{esc(row['title'])}</b>\n"
            f"📂 Hozirda: <b>{get_movie_part_count(code)}</b> ta qism\n\n"
            f"📹 <b>2/2 — {next_num}-qism videosini yuboring:</b>\n\n/cancel — bekor qilish",
            parse_mode="HTML"
        )

    elif step == "part_video":
        if not msg.video:
            await msg.reply_text("❗ Video fayl yuboring (forward ham bo\'ladi).")
            return
        code     = state["data"]["part_code"]
        m_title  = state["data"]["part_title"]
        next_num = get_next_part_num(code)
        file_id  = msg.video.file_id
        ok = add_movie_part(code, next_num, file_id, title=f"{m_title} — {next_num}-qism")
        total = get_movie_part_count(code)
        del admin_state[uid]
        if ok:
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    f"➕ Yana qism qo\'shish ({total+1}-qism)",
                    callback_data="adm|add_part"
                )],
                [InlineKeyboardButton("🔙 Menyu", callback_data="adm|movies")],
            ])
            await msg.reply_text(
                f"✅ <b>{next_num}-qism qo\'shildi!</b>\n\n"
                f"🎬 Kino: <b>{esc(m_title)}</b>\n"
                f"🔑 Kod: <code>{code}</code>\n"
                f"📂 Jami qismlar: <b>{total}</b> ta",
                parse_mode="HTML", reply_markup=kb
            )
        else:
            await msg.reply_text("❌ Qo\'shib bo\'lmadi. Qaytadan urining.", reply_markup=BACK)

    elif step == "view_parts_code":
        code = (msg.text or "").strip().upper()
        row = get_movie_by_code(code)
        del admin_state[uid]
        if not row:
            await msg.reply_text(
                f"❌ <code>{esc(code)}</code> topilmadi.",
                parse_mode="HTML", reply_markup=BACK
            )
            return
        parts_list = get_movie_parts(code)
        if not parts_list:
            await msg.reply_text(
                f"🗂 <b>{esc(row['title'])}</b> — qismlar yo\'q.\n\n"
                f"Qism qo\'shish uchun: Kinolar → 📂 Qism qo\'shish",
                parse_mode="HTML", reply_markup=BACK
            )
            return
        lines = "\n".join(
            f"  {p['part_num']}-qism" + (f": {esc(p['title'])}" if p['title'] else "")
            for p in parts_list
        )
        kb_rows = [[InlineKeyboardButton(
            f"🗑 {p['part_num']}-qismni o\'chir",
            callback_data=f"adm|del_part|{code}|{p['part_num']}"
        )] for p in parts_list]
        kb_rows.append([InlineKeyboardButton("🔙 Orqaga", callback_data="adm|movies")])
        await msg.reply_text(
            f"🗂 <b>{esc(row['title'])}</b> — {len(parts_list)} ta qism:\n\n{lines}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(kb_rows)
        )

    elif step == "add_channel":
        inp = (msg.text or "").strip()
        if not inp:
            await msg.reply_text("❗ Kanal ID sini kiriting.")
            return
        try:
            chat = await context.bot.get_chat(inp)
            link = chat.invite_link or inp
            name = chat.title or inp
            cid  = str(chat.id)
            ok   = add_channel(cid, name, link)
            del admin_state[uid]
            if ok:
                await msg.reply_text(
                    f"✅ Kanal qo'shildi!\n\n📢 {esc(name)}\n🆔 <code>{cid}</code>",
                    parse_mode="HTML", reply_markup=BACK
                )
            else:
                await msg.reply_text("⚠️ Bu kanal allaqachon mavjud.", reply_markup=BACK)
        except TelegramError as e:
            await msg.reply_text(
                f"❌ Kanal topilmadi yoki bot admin emas.\n<code>{esc(str(e))}</code>",
                parse_mode="HTML"
            )


async def handle_admin_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid not in admin_state:
        return
    step = admin_state[uid].get("step")
    if step in ("broadcast", "video", "paid_video", "part_video"):
        await handle_admin_input(update, context)
