import os
import logging
import sqlite3

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
Application,
CommandHandler,
CallbackQueryHandler,
ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN")
DB = "ceyamining.db"

logging.basicConfig(level=logging.INFO)

def init_db():
conn = sqlite3.connect(DB)
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    balance REAL DEFAULT 0,
    referrals INTEGER DEFAULT 0
)
""")

conn.commit()
conn.close()

def register_user(user_id, referrer=None):
conn = sqlite3.connect(DB)
cur = conn.cursor()

cur.execute(
    "INSERT OR IGNORE INTO users (user_id) VALUES (?)",
    (user_id,)
)

if referrer and referrer != user_id:
    cur.execute(
        "SELECT user_id FROM users WHERE user_id=?",
        (user_id,)
    )
    if cur.fetchone():
        cur.execute(
            "SELECT referrals FROM users WHERE user_id=?",
            (referrer,)
        )
        if cur.fetchone():
            cur.execute(
                "UPDATE users SET referrals=referrals+1 WHERE user_id=?",
                (referrer,)
            )

conn.commit()
conn.close()

def get_user(user_id):
conn = sqlite3.connect(DB)
cur = conn.cursor()
cur.execute(
"SELECT balance, referrals FROM users WHERE user_id=?",
(user_id,)
)
result = cur.fetchone()
conn.close()
return result or (0, 0)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
user_id = update.effective_user.id

referrer = None
if context.args:
    try:
        referrer = int(context.args[0])
    except ValueError:
        pass

register_user(user_id, referrer)

keyboard = [
    [InlineKeyboardButton("📋 Tasks", callback_data="tasks")],
    [InlineKeyboardButton("👥 Invite Friends", callback_data="invite")],
    [InlineKeyboardButton("💰 Balance", callback_data="balance")],
    [InlineKeyboardButton("💳 Withdraw", callback_data="withdraw")],
    [InlineKeyboardButton("ℹ️ Help", callback_data="help")]
]

await update.message.reply_text(
    "🚀 WELCOME TO CEYAMINING BOT!\n\n"
    "Complete approved tasks and earn rewards.\n"
    "Invite friends to grow your community!",
    reply_markup=InlineKeyboardMarkup(keyboard)
)

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
query = update.callback_query
await query.answer()

user_id = query.from_user.id

if query.data == "tasks":
    text = (
        "📋 AVAILABLE TASKS\n\n"
        "No verified tasks are currently available.\n"
        "New tasks will appear here when activated."
    )

elif query.data == "invite":
    bot = await context.bot.get_me()
    link = f"https://t.me/{bot.username}?start={user_id}"
    balance, referrals = get_user(user_id)

    text = (
        "👥 INVITE FRIENDS\n\n"
        f"Your referral link:\n{link}\n\n"
        f"Successful registrations: {referrals}"
    )

elif query.data == "balance":
    balance, referrals = get_user(user_id)
    text = (
        "💰 YOUR BALANCE\n\n"
        f"Balance: ${balance:.2f}\n"
        f"Referrals: {referrals}\n\n"
        "Only verified rewards are counted."
    )

elif query.data == "withdraw":
    text = (
        "💳 WITHDRAWAL\n\n"
        "Withdrawal is currently unavailable.\n"
        "Payment integration must be configured first."
    )

else:
    text = (
        "ℹ️ CEYAMINING HELP\n\n"
        "Use /start to open the main menu.\n"
        "Use /help for assistance."
    )

await query.edit_message_text(text)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
await update.message.reply_text(
"CEYAMINING BOT HELP\n\n"
"/start - Main menu\n"
"/help - Help"
)

def main():
if not TOKEN:
raise ValueError("BOT_TOKEN is missing!")

init_db()

app = Application.builder().token(TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("help", help_command))
app.add_handler(CallbackQueryHandler(buttons))

print("CEYAMINING BOT IS RUNNING!")

app.run_polling()

if name == "main":
main()
