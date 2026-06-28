"""
🎬 Kino Bot — main.py
Modullar: config, database, helpers, handlers_user, handlers_admin
"""

import logging
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, PreCheckoutQueryHandler, filters,
)

from config import BOT_TOKEN
from database import init_db
from helpers import is_admin
from handlers_user import (
    cmd_start, cmd_ref, cmd_promo,
    on_check_sub, on_buy_cb, on_user_cb,
    on_text, on_pre_checkout, on_successful_payment,
)
from handlers_admin import (
    cmd_admin, cmd_cancel, cmd_delchannel,
    on_admin_cb, handle_admin_input, handle_admin_media,
)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)


def main():
    init_db()

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .build()
    )

    # ── Foydalanuvchi commandlari ──────────────────────
    app.add_handler(CommandHandler("start",      cmd_start))
    app.add_handler(CommandHandler("ref",        cmd_ref))
    app.add_handler(CommandHandler("promo",      cmd_promo))

    # ── Admin commandlari ──────────────────────────────
    app.add_handler(CommandHandler("admin",      cmd_admin))
    app.add_handler(CommandHandler("cancel",     cmd_cancel))
    app.add_handler(CommandHandler("delchannel", cmd_delchannel))

    # ── Callback handlers ──────────────────────────────
    app.add_handler(CallbackQueryHandler(on_check_sub,  pattern="^check_sub$"))
    app.add_handler(CallbackQueryHandler(on_buy_cb,     pattern=r"^buy\|"))
    app.add_handler(CallbackQueryHandler(on_user_cb,    pattern=r"^(my_account|back_home|pay_balance\|.+)$"))
    app.add_handler(CallbackQueryHandler(on_admin_cb,   pattern=r"^adm\|"))

    # ── To'lov ────────────────────────────────────────
    app.add_handler(PreCheckoutQueryHandler(on_pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, on_successful_payment))

    # ── Matn va media ─────────────────────────────────
    app.add_handler(MessageHandler(
        filters.VIDEO & ~filters.COMMAND,
        handle_admin_media
    ))
    app.add_handler(MessageHandler(
        (filters.PHOTO | filters.AUDIO | filters.Document.ALL |
         filters.Sticker.ALL | filters.ANIMATION | filters.VOICE) & ~filters.COMMAND,
        handle_admin_media
    ))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    app.run_polling(allowed_updates=["message", "callback_query", "pre_checkout_query"])


if __name__ == "__main__":
    main()
