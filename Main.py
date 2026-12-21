import os
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Ceyamining Bot! 🚀\n\n"
        "Earn points by completing available tasks.\n"
        "Use /tasks to see available tasks."
    )

async def tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📋 AVAILABLE TASKS\n\n"
        "1. Watch approved advertisements.\n"
        "2. Invite friends.\n"
        "3. Complete available tasks.\n\n"
        "Rewards depend on verified activity."
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Ceyamining support.\n"
        "Commands: /start /tasks /help"
    )

def main():
    if not TOKEN:
        raise ValueError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("tasks", tasks))
    app.add_handler(CommandHandler("help", help_command))

    print("Ceyamining Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()import os
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Ceyamining Bot! 🚀\n\n"
        "Earn points by completing available tasks.\n"
        "Use /tasks to see available tasks."
    )

async def tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📋 AVAILABLE TASKS\n\n"
        "1. Watch approved advertisements.\n"
        "2. Invite friends.\n"
        "3. Complete available tasks.\n\n"
        "Rewards depend on verified activity."
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Ceyamining support.\n"
        "Commands: /start /tasks /help"
    )

def main():
    if not TOKEN:
        raise ValueError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("tasks", tasks))
    app.add_handler(CommandHandler("help", help_command))

    print("Ceyamining Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()
