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
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()
]

DB = "ceyamining.db"
REFERRAL_BONUS = 0.10
MIN_WITHDRAW = 1.00

logging.basicConfig(level=logging.INFO)


# DATABASE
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

    cur.execute("""
    CREATE TABLE IF NOT EXISTS withdrawals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        amount REAL,
        method TEXT,
        status TEXT DEFAULT 'pending'
    )
    """)

    conn.commit()
    conn.close()


# USER REGISTRATION
def register_user(user_id, referrer=None):
    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT user_id FROM users WHERE user_id=?",
        (user_id,)
    )

    if cur.fetchone() is None:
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


def get_balance(user_id):
    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT balance, referrals FROM users WHERE user_id=?",
        (user_id,)
    )

    result = cur.fetchone()
    conn.close()

    return result or (0, 0)


# START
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
        "Complete tasks and earn rewards.\n"
        "Invite friends and grow your community!",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# BUTTONS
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
                    f"{title} - ${reward:.2f}",
                    callback_data=f"done_{task_id}"
                )
            ])

        await query.edit_message_text(
            "📋 AVAILABLE TASKS\n\n"
            "Choose a task and submit it for verification.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif query.data == "invite":

        bot = await context.bot.get_me()

        link = f"https://t.me/{bot.username}?start={user_id}"

        balance, referrals = get_balance(user_id)

        await query.edit_message_text(
            "👥 INVITE FRIENDS\n\n"
            f"Your link:\n{link}\n\n"
            f"Referrals: {referrals}\n"
            f"Referral reward: ${REFERRAL_BONUS:.2f}\n\n"
            "Referral rewards are credited after an invited "
            "user completes an approved task."
        )

    elif query.data == "balance":

        balance, referrals = get_balance(user_id)

        await query.edit_message_text(
            "💰 YOUR BALANCE\n\n"
            f"Balance: ${balance:.2f}\n"
            f"Referrals: {referrals}"
        )

    elif query.data == "withdraw":

        await query.edit_message_text(
            "💳 WITHDRAWAL\n\n"
            f"Minimum withdrawal: ${MIN_WITHDRAW:.2f}\n\n"
            "Use:\n"
            "/withdraw AMOUNT METHOD\n\n"
            "Example:\n"
            "/withdraw 5 MobileMoney\n\n"
            "Requests require admin approval."
        )

    else:

        await query.edit_message_text(
            "ℹ️ CEYAMINING HELP\n\n"
            "/start - Main menu\n"
            "/help - Help\n"
            "/withdraw - Withdrawal request"
        )


# TASK SUBMISSION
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
        await query.edit_message_text("Task is unavailable.")
        return

    try:
        cur.execute(
            "INSERT INTO submissions (user_id, task_id) VALUES (?, ?)",
            (user_id, task_id)
        )
        conn.commit()

    except sqlite3.IntegrityError:
        conn.close()
        await query.edit_message_text(
            "You have already submitted this task."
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
        "Your submission is awaiting verification."
    )

    for admin in ADMIN_IDS:
        try:
            await context.bot.send_message(
                admin,
                f"NEW TASK SUBMISSION\n\n"
                f"User: {user_id}\n"
                f"Task: {title}\n"
                f"Submission ID: {task_id}\n\n"
                "Use /pending to review submissions."
            )
        except Exception:
            logging.exception("Admin notification failed")


# ADD TASK
async def addtask(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id not in ADMIN_IDS:
        return

    try:
        text = update.message.text.replace("/addtask", "", 1).strip()
        reward, title = text.split("|", 1)

        reward = float(reward.strip())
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
            f"✅ Task added!\n{title}\nReward: ${reward:.2f}"
        )

    except Exception:
        await update.message.reply_text(
            "Format:\n/addtask 0.50 | Watch advertisement"
        )


# PENDING SUBMISSIONS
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


# APPROVE / REJECT TASK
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
    SELECT s.user_id, s.status, t.reward, u.referred_by, u.referral_paid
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
            f"🎉 Your task was approved!\nReward: ${reward:.2f}"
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


# WITHDRAW
async def withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE):

    user_id = update.effective_user.id

    try:
        amount = float(context.args[0])
        method = " ".join(context.args[1:])

        if amount < MIN_WITHDRAW or not method:
            raise ValueError()

    except (ValueError, IndexError):
        await update.message.reply_text(
            f"Usage: /withdraw 5 MobileMoney\n"
            f"Minimum: ${MIN_WITHDRAW:.2f}"
        )
        return

    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT balance FROM users WHERE user_id=?",
        (user_id,)
    )

    result = cur.fetchone()

    if not result:
        conn.close()
        await update.message.reply_text("Use /start first.")
        return

    cur.execute("""
    SELECT COALESCE(SUM(amount), 0)
    FROM withdrawals
    WHERE user_id=? AND status='pending'
    """, (user_id,))

    pending_amount = cur.fetchone()[0]

    available = result[0] - pending_amount

    if amount > available:
        conn.close()
        await update.message.reply_text(
            f"Insufficient available balance: ${available:.2f}"
        )
        return

    cur.execute(
        "INSERT INTO withdrawals (user_id, amount, method) VALUES (?, ?, ?)",
        (user_id, amount, method)
    )

    wid = cur.lastrowid

    conn.commit()
    conn.close()

    await update.message.reply_text(
        "✅ Withdrawal request submitted.\n"
        f"Amount: ${amount:.2f}\n"
        "Awaiting admin approval."
    )

    for admin in ADMIN_IDS:
        try:
            await context.bot.send_message(
                admin,
                f"WITHDRAWAL REQUEST\n\n"
                f"ID: {wid}\n"
                f"User: {user_id}\n"
                f"Amount: ${amount:.2f}\n"
                f"Method: {method}\n\n"
                f"Use /approvewithdraw {wid}"
            )
        except Exception:
            logging.exception("Withdrawal notification failed")


# ADMIN APPROVE WITHDRAWAL
async def approvewithdraw(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id not in ADMIN_IDS:
        return

    try:
        wid = int(context.args[0])
    except (IndexError, ValueError):
        await update.message.reply_text(
            "Use: /approvewithdraw ID"
        )
        return

    conn = db()
    cur = conn.cursor()

    cur.execute(
        "SELECT user_id, amount FROM withdrawals WHERE id=? AND status='pending'",
        (wid,)
    )

    row = cur.fetchone()

    if not row:
        conn.close()
        await update.message.reply_text("Request not found.")
        return

    user_id, amount = row

    cur.execute(
        "UPDATE users SET balance=balance-? WHERE user_id=? AND balance>=?",
        (amount, user_id, amount)
    )

    if cur.rowcount != 1:
        conn.close()
        await update.message.reply_text("Insufficient balance.")
        return

    cur.execute(
        "UPDATE withdrawals SET status='approved' WHERE id=?",
        (wid,)
    )

    conn.commit()
    conn.close()

    await update.message.reply_text("Withdrawal approved.")

    await context.bot.send_message(
        user_id,
        f"✅ Withdrawal approved: ${amount:.2f}\n"
        "Payment must now be processed."
    )


# HELP
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "CEYAMINING BOT\n\n"
        "/start - Main menu\n"
        "/help - Help\n"
        "/withdraw - Request withdrawal\n"
    )


# MAIN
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
    app.add_handler(CommandHandler("withdraw", withdraw))
    app.add_handler(CommandHandler("approvewithdraw", approvewithdraw))

    app.add_handler(
        CallbackQueryHandler(done_task, pattern=r"^done_\d+$")
    )

    app.add_handler(
        CallbackQueryHandler(review, pattern=r"^(approve|reject)_\d+$")
    )

    app.add_handler(CallbackQueryHandler(buttons))

    print("CEYAMINING BOT IS RUNNING!")

    app.run_polling()


if __name__ == "__main__":
    main()
