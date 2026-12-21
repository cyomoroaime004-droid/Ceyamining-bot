import os
import logging
import sqlite3

from telegram import (
Update,
InlineKeyboardButton,
InlineKeyboardMarkup
)
from telegram.ext import (
Application,
CommandHandler,
CallbackQueryHandler,
ContextTypes
)

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_IDS = [
int(x) for x in os.getenv("ADMIN_IDS", "").split(",")
if x.strip()
]

DB = "ceyamining.db"

REFERRAL_BONUS = 10

logging.basicConfig(level=logging.INFO)

DATABASE

def db():
return sqlite3.connect(DB)

def init_db():
conn = db()
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    balance REAL DEFAULT 0,
    referrals INTEGER DEFAULT 0,
    referred_by INTEGER,
    referral_paid INTEGER DEFAULT 0
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT,
    reward REAL,
    active INTEGER DEFAULT 1
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    task_id INTEGER,
    status TEXT DEFAULT 'pending',
    UNIQUE(user_id, task_id)
)
""")

conn.commit()
conn.close()

REGISTER USER

def register_user(user_id, referrer=None):
conn = db()
cur = conn.cursor()

cur.execute(
    "SELECT user_id FROM users WHERE user_id=?",
    (user_id,)
)

if not cur.fetchone():
    if referrer and referrer != user_id:
        cur.execute(
            "SELECT user_id FROM users WHERE user_id=?",
            (referrer,)
        )

        if cur.fetchone():
            cur.execute(
                "INSERT INTO users (user_id, referred_by) VALUES (?, ?)",
                (user_id, referrer)
            )

            cur.execute(
                "UPDATE users SET referrals=referrals+1 WHERE user_id=?",
                (referrer,)
            )
        else:
            cur.execute(
                "INSERT INTO users (user_id) VALUES (?)",
                (user_id,)
            )
    else:
        cur.execute(
            "INSERT INTO users (user_id) VALUES (?)",
            (user_id,)
        )

conn.commit()
conn.close()

START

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
    [InlineKeyboardButton("🏆 My Points", callback_data="balance")],
    [InlineKeyboardButton("ℹ️ Help", callback_data="help")]
]

await update.message.reply_text(
    "🚀 WELCOME TO CEYAMINING BOT!\n\n"
    "Complete tasks and collect points.\n"
    "Invite friends and earn referral points!\n\n"
    "Start collecting your points today!",
    reply_markup=InlineKeyboardMarkup(keyboard)
)

BUTTONS

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
query = update.callback_query
await query.answer()

user_id = query.from_user.id

if query.data == "tasks":

    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT id, title, reward FROM tasks WHERE active=1"
    )

    tasks = cur.fetchall()
    conn.close()

    if not tasks:
        await query.edit_message_text(
            "📋 NO TASKS AVAILABLE RIGHT NOW."
        )
        return

    keyboard = []

    for task_id, title, reward in tasks:
        keyboard.append([
            InlineKeyboardButton(
                f"{title} - {int(reward)} Points",
                callback_data=f"done_{task_id}"
            )
        ])

    await query.edit_message_text(
        "📋 AVAILABLE TASKS\n\n"
        "Choose a task to submit.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

elif query.data == "invite":

    bot = await context.bot.get_me()
    link = f"https://t.me/{bot.username}?start={user_id}"

    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT referrals FROM users WHERE user_id=?",
        (user_id,)
    )

    result = cur.fetchone()
    conn.close()

    referrals = result[0] if result else 0

    await query.edit_message_text(
        "👥 INVITE FRIENDS\n\n"
        f"Your referral link:\n{link}\n\n"
        f"Total referrals: {referrals}\n"
        f"Referral reward: {REFERRAL_BONUS} Points\n\n"
        "Points are awarded after your invited "
        "friend completes an approved task."
    )

elif query.data == "balance":

    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT balance, referrals FROM users WHERE user_id=?",
        (user_id,)
    )

    result = cur.fetchone()
    conn.close()

    points, referrals = result if result else (0, 0)

    await query.edit_message_text(
        "🏆 YOUR ACCOUNT\n\n"
        f"⭐ Total Points: {int(points)}\n"
        f"👥 Referrals: {referrals}"
    )

else:
    await query.edit_message_text(
        "ℹ️ CEYAMINING HELP\n\n"
        "/start - Main menu\n"
        "/help - Help\n\n"
        "Complete tasks to collect points."
    )

TASK SUBMISSION

async def done_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
query = update.callback_query
await query.answer()

user_id = query.from_user.id
task_id = int(query.data.split("_")[1])

conn = db()
cur = conn.cursor()

cur.execute(
    "SELECT id FROM tasks WHERE id=? AND active=1",
    (task_id,)
)

if not cur.fetchone():
    conn.close()
    await query.edit_message_text("Task unavailable.")
    return

try:
    cur.execute(
        "INSERT INTO submissions (user_id, task_id) VALUES (?, ?)",
        (user_id, task_id)
    )
    sid = cur.lastrowid
    conn.commit()

except sqlite3.IntegrityError:
    conn.close()
    await query.edit_message_text(
        "You already submitted this task."
    )
    return

cur.execute(
    "SELECT title FROM tasks WHERE id=?",
    (task_id,)
)

title = cur.fetchone()[0]
conn.close()

await query.edit_message_text(
    f"✅ Task submitted: {title}\n\n"
    "Awaiting admin verification."
)

for admin in ADMIN_IDS:
    try:
        await context.bot.send_message(
            admin,
            f"NEW TASK SUBMISSION\n\n"
            f"Submission ID: {sid}\n"
            f"User: {user_id}\n"
            f"Task: {title}\n\n"
            f"Use /pending to review."
        )
    except Exception:
        logging.exception("Admin notification failed")

ADMIN ADD TASK

async def addtask(update: Update, context: ContextTypes.DEFAULT_TYPE):

if update.effective_user.id not in ADMIN_IDS:
    return

try:
    text = update.message.text.replace("/addtask", "", 1).strip()
    reward, title = text.split("|", 1)

    reward = int(reward.strip())
    title = title.strip()

    if reward <= 0 or not title:
        raise ValueError()

    conn = db()
    cur = conn.cursor()

    cur.execute(
        "INSERT INTO tasks (title, reward) VALUES (?, ?)",
        (title, reward)
    )

    conn.commit()
    conn.close()

    await update.message.reply_text(
        f"✅ TASK ADDED\n\n"
        f"Task: {title}\n"
        f"Reward: {reward} Points"
    )

except Exception:
    await update.message.reply_text(
        "Format:\n/addtask 50 | Watch advertisement"
    )

PENDING TASKS

async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE):

if update.effective_user.id not in ADMIN_IDS:
    return

conn = db()
cur = conn.cursor()

cur.execute("""
SELECT s.id, s.user_id, t.title
FROM submissions s
JOIN tasks t ON s.task_id=t.id
WHERE s.status='pending'
""")

submissions = cur.fetchall()
conn.close()

if not submissions:
    await update.message.reply_text("No pending submissions.")
    return

for sid, uid, title in submissions:

    keyboard = [[
        InlineKeyboardButton(
            "✅ Approve",
            callback_data=f"approve_{sid}"
        ),
        InlineKeyboardButton(
            "❌ Reject",
            callback_data=f"reject_{sid}"
        )
    ]]

    await update.message.reply_text(
        f"Submission: {sid}\n"
        f"User: {uid}\n"
        f"Task: {title}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

APPROVE / REJECT

async def review(update: Update, context: ContextTypes.DEFAULT_TYPE):

query = update.callback_query
await query.answer()

if query.from_user.id not in ADMIN_IDS:
    return

action, sid = query.data.split("_")
sid = int(sid)

conn = db()
cur = conn.cursor()

cur.execute("""
SELECT s.user_id, s.status, t.reward,
       u.referred_by, u.referral_paid
FROM submissions s
JOIN tasks t ON s.task_id=t.id
JOIN users u ON u.user_id=s.user_id
WHERE s.id=?
""", (sid,))

row = cur.fetchone()

if not row or row[1] != "pending":
    conn.close()
    await query.edit_message_text("Already reviewed.")
    return

user_id, status, reward, referrer, referral_paid = row

if action == "approve":

    cur.execute(
        "UPDATE submissions SET status='approved' WHERE id=?",
        (sid,)
    )

    cur.execute(
        "UPDATE users SET balance=balance+? WHERE user_id=?",
        (reward, user_id)
    )

    if referrer and not referral_paid:

        cur.execute(
            "UPDATE users SET balance=balance+? WHERE user_id=?",
            (REFERRAL_BONUS, referrer)
        )

        cur.execute(
            "UPDATE users SET referral_paid=1 WHERE user_id=?",
            (user_id,)
        )

    conn.commit()
    conn.close()

    await context.bot.send_message(
        user_id,
        f"🎉 TASK APPROVED!\n"
        f"You earned {int(reward)} Points."
    )

    if referrer and not referral_paid:
        await context.bot.send_message(
            referrer,
            f"🎁 Referral bonus: {REFERRAL_BONUS} Points!"
        )

    await query.edit_message_text("✅ TASK APPROVED")

else:

    cur.execute(
        "UPDATE submissions SET status='rejected' WHERE id=?",
        (sid,)
    )

    conn.commit()
    conn.close()

    await context.bot.send_message(
        user_id,
        "Your task submission was rejected."
    )

    await query.edit_message_text("❌ TASK REJECTED")

HELP

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
await update.message.reply_text(
"CEYAMINING BOT\n\n"
"/start - Main menu\n"
"/help - Help\n\n"
"Earn points by completing approved tasks."
)

MAIN

def main():

if not TOKEN:
    raise ValueError("BOT_TOKEN is missing!")

if not ADMIN_IDS:
    raise ValueError("ADMIN_IDS is missing!")

init_db()

app = Application.builder().token(TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("help", help_command))
app.add_handler(CommandHandler("addtask", addtask))
app.add_handler(CommandHandler("pending", pending))

app.add_handler(
    CallbackQueryHandler(done_task, pattern=r"^done_\d+$")
)

app.add_handler(
    CallbackQueryHandler(review, pattern=r"^(approve|reject)_\d+$")
)

app.add_handler(CallbackQueryHandler(buttons))

print("CEYAMINING POINTS BOT IS RUNNING!")

app.run_polling()

if name == "main":
main()
