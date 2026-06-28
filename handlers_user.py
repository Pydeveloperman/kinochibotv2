"""
Foydalanuvchi handlerlari:
  cmd_start, cmd_ref, cmd_promo,
  on_check_sub, on_buy_cb, on_user_cb,
  on_text, on_pre_checkout, on_successful_payment
"""

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.error import TelegramError

from database import (
    upsert_user, is_banned, has_purchased, record_purchase,
    get_movie_full, get_user_balance, get_user_ref_stats, get_ref_reward,
    add_balance, deduct_balance, get_promo, has_used_promo, use_promo,
    get_forward_protect, get_movie_parts,
    get_movie_count, get_total_views, get_user_count,
)
from helpers import is_admin, esc, bot_username, check_sub, send_sub_prompt, admin_state


# ── Bosh sahifa matni va klaviaturasi ──────────────────
def _home_text(first_name: str) -> str:
    return (
        f"👋 Assalomu alaykum ✨\n"
        f"🕳️ Sakib botimizga xush kelibsiz.\n\n"
        f"✍🏻 Kino kodini yuboring."
    )


def _home_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💳 Hisobim", callback_data="my_account")],
    ])



def _share_kb(uname: str, user_id: int) -> InlineKeyboardMarkup:
    """Do'stlarga ulashish tugmasi."""
    ref_link = f"https://t.me/{uname}?start=ref_{user_id}"
    movies = get_movie_count()
    views  = get_total_views()
    share_text = (
        f"🎬 Bepul kino bot!\n\n"
        f"🍿 {movies:,} ta kino — hammasi bepul!\n"
        f"👁 {views:,} marta ko'rilgan\n\n"
        f"👇 Hoziroq kirish:"
    )
    import urllib.parse
    encoded = urllib.parse.quote(share_text)
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "♻️ Do'stlarga ulashish",
            url=f"https://t.me/share/url?url={ref_link}&text={encoded}"
        )
    ]])

# ── Kino yuborish ──────────────────────────────────────
async def _send_movie_to_user(message, user, code: str, context):
    movie = get_movie_full(code)
    if not movie:
        await message.reply_text("❌ Kod topilmadi. To'g'ri kodni kiriting.")
        return

    uname = await bot_username(context)
    protect = get_forward_protect()

    # Ko'rishlar oshirish
    from database import db
    with db() as conn:
        conn.execute("UPDATE movies SET views=views+1 WHERE code=?", (code.upper(),))

    # Qismlar bor-yo'qligini tekshiramiz
    parts = get_movie_parts(code)

    if movie["is_paid"] and not is_admin(user.id):
        if has_purchased(user.id, code):
            # Sotib olingan — qismlar bor bo'lsa ketma-ket yubor
            if parts:
                await message.reply_text(
                    f"🎬 <b>{esc(movie['title'])}</b>\n"
                    f"{'─'*28}\n"
                    f"✅ Sotib olingan kino — {len(parts)} ta qism yuklanmoqda...",
                    parse_mode="HTML"
                )
                for i, p in enumerate(parts):
                    is_last = (i == len(parts) - 1)
                    await message.reply_video(
                        video=p["file_id"],
                        caption=(
                            f"🎬 <b>{esc(movie['title'])}</b>  •  {p['part_num']}-qism\n"
                            f"{'─'*28}\n"
                            f"✅ Yaxshi tomosha! 🍿\n"
                            f"💎 Premium kino\n\n"
                            f"📺 Barcha kinolar: @{uname}"
                        ),
                        parse_mode="HTML",
                        protect_content=protect,
                        reply_markup=_share_kb(uname, user.id) if is_last else None
                    )
            else:
                await message.reply_video(
                    video=movie["file_id"],
                    caption=(
                        f"🎬 <b>{esc(movie['title'])}</b>\n"
                        f"{'─'*28}\n"
                        f"✅ Yuklab olindi! Yaxshi tomosha!\n"
                        f"💎 Premium kino\n\n"
                        f"🍿 Ko'proq kino: @{uname}"
                    ),
                    parse_mode="HTML",
                    protect_content=protect,
                    reply_markup=_share_kb(uname, user.id)
                )
        else:
            # To'lov tugmalari
            balance = get_user_balance(user.id)
            price_uzs = movie["price_uzs"] or 0
            parts_info = f"\n📂 Qismlar soni: <b>{len(parts)}</b> ta" if parts else ""
            buttons = []
            if movie["price"] > 0:
                buttons.append([InlineKeyboardButton(
                    f"⭐ Stars bilan — {movie['price']} ⭐",
                    callback_data=f"buy|{code}"
                )])
            if price_uzs > 0:
                label = (f"💳 Balansdan — {price_uzs:,} UZS"
                         if balance >= price_uzs
                         else f"💳 Balansdan — {price_uzs:,} UZS (yetarli emas)")
                buttons.append([InlineKeyboardButton(label, callback_data=f"pay_balance|{code}")])
            uzs_line = f"\n💳 Balansdan: <b>{price_uzs:,} UZS</b>" if price_uzs > 0 else ""
            await message.reply_text(
                f"🔒 <b>{esc(movie['title'])}</b>\n\n"
                f"Bu kino pulli hisoblanadi.{parts_info}\n"
                f"⭐ Stars narxi: <b>{movie['price']} Stars</b>{uzs_line}\n\n"
                f"💰 Sizning balansingiz: <b>{balance:,} UZS</b>\n\n"
                f"To'lov usulini tanlang:",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(buttons)
            )
    else:
        # Bepul yoki admin — qismlar bor bo'lsa ketma-ket yubor
        if parts:
            await message.reply_text(
                f"🎬 <b>{esc(movie['title'])}</b>\n"
                f"{'─'*28}\n"
                f"📂 {len(parts)} ta qism yuklanmoqda...",
                parse_mode="HTML"
            )
            for i, p in enumerate(parts):
                is_last = (i == len(parts) - 1)
                await message.reply_video(
                    video=p["file_id"],
                    caption=(
                        f"🎬 <b>{esc(movie['title'])}</b>  •  {p['part_num']}-qism\n"
                        f"{'─'*28}\n"
                        f"✅ Yaxshi tomosha! 🍿\n\n"
                        f"📺 Barcha kinolar: @{uname}"
                    ),
                    parse_mode="HTML",
                    protect_content=protect,
                    reply_markup=_share_kb(uname, user.id) if is_last else None
                )
        else:
            await message.reply_video(
                video=movie["file_id"],
                caption=(
                    f"🎬 <b>{esc(movie['title'])}</b>\n"
                    f"{'─'*28}\n"
                    f"✅ Yuklab olindi! Yaxshi tomosha!\n\n"
                    f"🍿 Ko'proq kino: @{uname}"
                ),
                parse_mode="HTML",
                protect_content=protect,
                reply_markup=_share_kb(uname, user.id)
            )

# ── Promokod ishlatish (umumiy) ────────────────────────
async def _apply_promo(message, user, code_text: str) -> bool:
    """Promokod topilib ishlatilsa True qaytaradi."""
    promo = get_promo(code_text)
    if not promo or not promo["is_active"]:
        return False
    if has_used_promo(promo["id"], user.id):
        await message.reply_text("❌ Siz bu promokodni allaqachon ishlatgansiz.")
        return True
    if promo["used_count"] >= promo["max_uses"]:
        await message.reply_text("❌ Bu promokod limiti tugagan.")
        return True
    ok = use_promo(promo["id"], user.id)
    if ok:
        add_balance(user.id, promo["amount"])
        new_balance = get_user_balance(user.id)
        await message.reply_text(
            f"🎟 <b>Promokod qabul qilindi!</b>\n\n"
            f"💰 Hisobingizga <b>{promo['amount']:,} UZS</b> qo'shildi!\n"
            f"💳 Yangi balansingiz: <b>{new_balance:,} UZS</b>",
            parse_mode="HTML"
        )
    else:
        await message.reply_text("❌ Promokodni ishlatib bo'lmadi.")
    return True


# ══════════════════════════════════════════════════════
# COMMAND HANDLERS
# ══════════════════════════════════════════════════════
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    args = context.args

    ref_id = None
    movie_code = None
    if args:
        arg = args[0]
        if arg.startswith("ref_") and arg[4:].lstrip("-").isdigit():
            ref_id = int(arg[4:])
            if ref_id == u.id:
                ref_id = None
        elif 1 <= len(arg) <= 20 and arg.isalnum():
            movie_code = arg.upper()

    is_new = upsert_user(u.id, u.username, u.full_name, referred_by=ref_id)

    if is_new and ref_id:
        reward = get_ref_reward()
        try:
            from database import get_user_info
            ref_user = get_user_info(ref_id)
            if ref_user:
                ref_stats = get_user_ref_stats(ref_id)
                count = ref_stats["ref_count"] if ref_stats else "?"
                new_balance = get_user_balance(ref_id)
                await context.bot.send_message(
                    chat_id=ref_id,
                    text=(
                        f"🎉 <b>Yangi referal!</b>\n\n"
                        f"👤 {esc(u.full_name or u.first_name)} sizning havolangiz orqali keldi.\n"
                        f"💰 Hisobingizga <b>{reward:,} UZS</b> qo'shildi!\n"
                        f"📊 Jami referallar: <b>{count}</b> ta\n"
                        f"💳 Joriy balans: <b>{new_balance:,} UZS</b>"
                    ),
                    parse_mode="HTML"
                )
        except TelegramError:
            pass

    if is_banned(u.id):
        await update.message.reply_text("⛔ Siz botdan foydalana olmaysiz.")
        return

    missing = await check_sub(u.id, context)
    if missing:
        if movie_code:
            context.user_data["pending_code"] = movie_code
        await send_sub_prompt(update.message, missing)
        return

    if movie_code:
        await _send_movie_to_user(update.message, u, movie_code, context)
        return

    await update.message.reply_text(
        _home_text(u.first_name),
        parse_mode="HTML",
        reply_markup=_home_kb()
    )


async def cmd_ref(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    upsert_user(u.id, u.username, u.full_name)
    if is_banned(u.id):
        return
    uname = await bot_username(context)
    ref_link = f"https://t.me/{uname}?start=ref_{u.id}"
    ref_row = get_user_ref_stats(u.id)
    ref_count = ref_row["ref_count"] if ref_row else 0
    balance = get_user_balance(u.id)
    reward = get_ref_reward()
    await update.message.reply_text(
        f"💳 <b>Hisobim</b>\n"
        f"{'─'*30}\n"
        f"💰 Balans: <b>{balance:,} UZS</b>\n"
        f"👥 Referallar: <b>{ref_count}</b> ta\n"
        f"🎁 Har referal: <b>{reward:,} UZS</b>\n"
        f"{'─'*30}\n"
        f"🔗 Referal havola:\n<code>{ref_link}</code>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📤 Havolani ulashish", switch_inline_query=ref_link)],
        ])
    )


async def cmd_promo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    upsert_user(u.id, u.username, u.full_name)
    if is_banned(u.id):
        return
    if not context.args:
        await update.message.reply_text(
            "🎟 <b>Promokod ishlatish</b>\n\n"
            "Ishlatish: /promo <code>KODINGIZ</code>\n"
            "Masalan: <code>/promo YANGI2025</code>",
            parse_mode="HTML"
        )
        return
    await _apply_promo(update.message, u, context.args[0])


# ══════════════════════════════════════════════════════
# CALLBACK HANDLERS
# ══════════════════════════════════════════════════════
async def on_check_sub(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if is_banned(q.from_user.id):
        await q.edit_message_text("⛔ Siz botdan foydalana olmaysiz.")
        return
    missing = await check_sub(q.from_user.id, context)
    if missing:
        kb = [[InlineKeyboardButton(f"📢 {n}", url=l)] for n, l in missing]
        kb.append([InlineKeyboardButton("✅ Obuna bo'ldim", callback_data="check_sub")])
        lines = "\n".join(f"• {n}" for n, _ in missing)
        await q.edit_message_text(
            f"❌ Hali obuna bo'lmadingiz:\n\n{lines}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(kb)
        )
    else:
        pending = context.user_data.pop("pending_code", None)
        if pending:
            await q.edit_message_text("✅ <b>Rahmat!</b> Kino yuklanmoqda...", parse_mode="HTML")
            await _send_movie_to_user(q.message, q.from_user, pending, context)
        else:
            await q.edit_message_text(
                "✅ <b>Rahmat!</b> Endi kino kodini yuboring:", parse_mode="HTML"
            )


async def on_buy_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """buy|CODE — Telegram Stars invoice."""
    q = update.callback_query
    await q.answer()
    u = q.from_user
    if is_banned(u.id):
        await q.answer("⛔ Siz botdan foydalana olmaysiz.", show_alert=True)
        return
    _, code = q.data.split("|", 1)
    movie = get_movie_full(code)
    if not movie:
        await q.answer("❌ Kino topilmadi.", show_alert=True)
        return
    if has_purchased(u.id, code):
        await q.answer("✅ Siz bu kinoni allaqachon sotib olgansiz!", show_alert=True)
        return
    await context.bot.send_invoice(
        chat_id=u.id,
        title=movie["title"],
        description=f"🎬 {movie['title']} kinosi uchun to'lov",
        payload=f"movie_{code}",
        currency="XTR",
        prices=[{"label": movie["title"], "amount": movie["price"]}],
        provider_token="",
    )


async def on_pre_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.pre_checkout_query
    payload = query.invoice_payload
    if payload.startswith("movie_"):
        code = payload[6:]
        movie = get_movie_full(code)
        if movie and movie["is_paid"]:
            await query.answer(ok=True)
            return
    await query.answer(ok=False, error_message="❌ To'lov ma'lumotlari noto'g'ri.")


async def on_successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    payment = update.message.successful_payment
    payload = payment.invoice_payload
    stars = payment.total_amount
    if not payload.startswith("movie_"):
        return
    code = payload[6:]
    movie = get_movie_full(code)
    if not movie:
        await update.message.reply_text("❌ Kino topilmadi. Admin bilan bog'laning.")
        return
    record_purchase(u.id, code, stars)
    uname = await bot_username(context)
    await context.bot.send_video(
        chat_id=u.id,
        video=movie["file_id"],
        caption=(
            f"🎬 <b>{esc(movie['title'])}</b>\n"
            f"{'─'*28}\n"
            f"✅ Kino muvaffaqiyatli yuklandi!\n"
            f"💫 To'lov: {stars} ⭐ Stars\n\n"
            f"🤖 Bot: @{uname}"
        ),
        parse_mode="HTML",
        protect_content=get_forward_protect()
    )


async def on_user_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """my_account, back_home, pay_balance|CODE"""
    q = update.callback_query
    await q.answer()
    u = q.from_user

    # ── 💳 Hisobim ────────────────────────────────────
    if q.data == "my_account":
        uname_bot = await bot_username(context)
        ref_link = f"https://t.me/{uname_bot}?start=ref_{u.id}"
        ref_row = get_user_ref_stats(u.id)
        ref_count = ref_row["ref_count"] if ref_row else 0
        balance = get_user_balance(u.id)
        reward = get_ref_reward()
        await q.edit_message_text(
            f"💳 <b>Hisobim</b>\n"
            f"{'─'*30}\n"
            f"💰 Balans: <b>{balance:,} UZS</b>\n"
            f"👥 Referallar: <b>{ref_count}</b> ta\n"
            f"🎁 Har referal: <b>{reward:,} UZS</b>\n"
            f"{'─'*30}\n"
            f"🔗 Referal havola:\n<code>{ref_link}</code>\n\n"
            f"Havolani do'stlaringizga yuboring — ular bot orqali ro'yxatdan o'tganda "
            f"hisobingizga <b>{reward:,} UZS</b> tushadi!\n\n"
            f"💡 <i>Yig'ilgan pulni pulli kinolarni sotib olishda ishlatasiz.</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📤 Do'stlarga yuborish", switch_inline_query=ref_link)],
                [InlineKeyboardButton("🔙 Bosh sahifa", callback_data="back_home")],
            ])
        )

    # ── 🔙 Bosh sahifa ────────────────────────────────
    elif q.data == "back_home":
        await q.edit_message_text(
            _home_text(u.first_name),
            parse_mode="HTML",
            reply_markup=_home_kb()
        )

    # ── 💳 Balansdan to'lash ──────────────────────────
    elif q.data.startswith("pay_balance|"):
        code = q.data.split("|", 1)[1]
        movie = get_movie_full(code)
        if not movie:
            await q.answer("❌ Kino topilmadi.", show_alert=True)
            return
        if has_purchased(u.id, code):
            await q.answer("✅ Allaqachon sotib olingansiz!", show_alert=True)
            return
        uzs_price = movie["price_uzs"] or 0
        balance = get_user_balance(u.id)
        if balance < uzs_price:
            await q.answer(
                f"❌ Balans yetarli emas!\n"
                f"Kerak: {uzs_price:,} UZS\n"
                f"Mavjud: {balance:,} UZS",
                show_alert=True
            )
            return
        ok = deduct_balance(u.id, uzs_price)
        if not ok:
            await q.answer("❌ To'lov amalga oshmadi.", show_alert=True)
            return
        record_purchase(u.id, code, 0)
        uname_bot = await bot_username(context)
        await q.edit_message_text("✅ To'lov amalga oshdi! Kino yuklanmoqda...")
        await context.bot.send_video(
            chat_id=u.id,
            video=movie["file_id"],
            caption=(
                f"🎬 <b>{esc(movie['title'])}</b>\n"
                f"{'─'*28}\n"
                f"✅ Kino muvaffaqiyatli yuklandi!\n"
                f"💳 To'lov: {uzs_price:,} UZS (hisobdan)\n\n"
                f"🤖 Bot: @{uname_bot}"
            ),
            parse_mode="HTML",
            protect_content=get_forward_protect()
        )


# ══════════════════════════════════════════════════════
# TEXT HANDLER
# ══════════════════════════════════════════════════════
async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    upsert_user(u.id, u.username, u.full_name)

    if not is_admin(u.id) and is_banned(u.id):
        await update.message.reply_text("⛔ Siz botdan foydalana olmaysiz.")
        return

    text = (update.message.text or "").strip()

    # Admin state → admin handleriga
    if u.id in admin_state:
        from handlers_admin import handle_admin_input
        await handle_admin_input(update, context)
        return

    missing = await check_sub(u.id, context)
    if missing:
        if 1 <= len(text) <= 20 and text.isalnum():
            context.user_data["pending_code"] = text.upper()
        await send_sub_prompt(update.message, missing)
        return

    # Kino kodi → avval DB dan qidirish
    if 1 <= len(text) <= 20 and text.isalnum():
        from database import get_movie_full
        if get_movie_full(text.upper()):
            await _send_movie_to_user(update.message, u, text, context)
            return
        # Kino topilmadi — promokod sifatida sinab ko'ramiz
        found = await _apply_promo(update.message, u, text)
        if found:
            return
        await update.message.reply_text(
            "🔍 Kino kodi yoki promokod topilmadi. To'g'ri kodni kiriting.",
            parse_mode="HTML"
        )
        return

    # Underscore li promokodlar (masalan: PROMO_1)
    if 3 <= len(text) <= 20 and text.replace("_", "").isalnum():
        found = await _apply_promo(update.message, u, text)
        if found:
            return

    await update.message.reply_text(
        "🔍 Kino kodi yoki promokod topilmadi. To'g'ri kodni kiriting.",
        parse_mode="HTML"
    )
