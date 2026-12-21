import os
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    keyboard = [
        [InlineKeyboardButton("📋 Tasks", callback_data="tasks")],
        [InlineKeyboardButton("👥 Invite Friends", callback_data="invite")],
        [InlineKeyboardButton("💰 Balance", callback_data="balance")],
        [InlineKeyboardButton("💳 Withdraw", callback_data="withdraw")],
        [InlineKeyboardButton("ℹ️ Help", callback_data="help")]
    ]

    await update.message.reply_text(
        "🚀 WELCOME TO CEYAMINING BOT!\n\n"
        "Complete tasks and earn rewards.\n"
        "Invite friends and grow your balance!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query
    await query.answer()

    if query.data == "tasks":
        text = (
            "📋 AVAILABLE TASKS\n\n"
            "1. Approved advertisements.\n"
            "2. Verified tasks.\n"
            "3. Invite friends.\n\n"
            "Rewards depend on verified activity."
        )

    elif query.data == "invite":
        bot = await context.bot.get_me()
        link = f"https://t.me/{bot.username}?start={query.from_user.id}"
        text = f"👥 INVITE FRIENDS\n\nYour referral link:\n{link}"

    elif query.data == "balance":
        text = "💰 YOUR BALANCE\n\nYour verified rewards will appear here."

    elif query.data == "withdraw":
        text = "💳 WITHDRAWAL\n\nPayment integration is not yet available."

    else:
        text = "ℹ️ CEYAMINING SUPPORT\n\nUse /start for the main menu."

    await query.edit_message_text(text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "CEYAMINING BOT HELP\n\n"
        "/start - Main menu\n"
        "/help - Support"
    )


def main():

    if not TOKEN:
        raise ValueError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(buttons))

    print("CEYAMINING BOT IS RUNNING!")

    app.run_polling()


if __name__ == "__main__":
    main()
