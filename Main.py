import os
import json
import logging

import firebase_admin
from firebase_admin import credentials, firestore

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

# =========================
# CONFIGURATION
# =========================

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_IDS = [
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip()
]

REFERRAL_BONUS = 10

logging.basicConfig(level=logging.INFO)

# =========================
# FIREBASE ADMIN SDK
# =========================

firebase_key = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")

if firebase_key:
    cred = credentials.Certificate(json.loads(firebase_key))

elif os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
    cred = credentials.Certificate(
        os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    )

else:
    raise ValueError("Firebase credentials missing!")

if not firebase_admin._apps:
    firebase_admin.initialize_app(cred)

db = firestore.client()

users = db.collection("users")
tasks = db.collection("tasks")
submissions = db.collection("submissions")


# =========================
# REGISTER USER
# =========================

@firestore.transactional
def register_transaction(transaction, user_ref, referrer_ref, user_id):

    user = user_ref.get(transaction=transaction)

    if user.exists:
        return

    referrer = None

    if referrer_ref:
        referrer = referrer_ref.get(transaction=transaction)

    data = {
        "user_id": user_id,
        "balance": 0,
        "referrals": 0,
        "referred_by": None,
        "referral_paid": False
    }

    if referrer and referrer.exists:
        data["referred_by"] = int(referrer.id)

        transaction.update(
            referrer_ref,
            {"referrals": firestore.Increment(1)}
        )

    transaction.set(user_ref, data)


def register_user(user_id, referrer=None):

    user_ref = users.document(str(user_id))

    referrer_ref = None

    if referrer and referrer != user_id:
        referrer_ref = users.document(str(referrer))

    transaction = db.transaction()

    register_transaction(
        transaction,
        user_ref,
        referrer_ref,
        user_id
    )


# =========================
# START
# =========================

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


# =========================
# BUTTONS
# =========================

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query

    await query.answer()

    user_id = query.from_user.id

    if query.data == "tasks":

        docs = tasks.where("active", "==", True).stream()

        keyboard = []

        for doc in docs:

            task = doc.to_dict()

            keyboard.append([
                InlineKeyboardButton(
                    f"{task['title']} - {int(task['reward'])} Points",
                    callback_data=f"done_{doc.id}"
                )
            ])

        if not keyboard:
            await query.edit_message_text(
                "📋 NO TASKS AVAILABLE RIGHT NOW."
            )
            return

        await query.edit_message_text(
            "📋 AVAILABLE TASKS\n\nChoose a task:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif query.data == "invite":

        bot = await context.bot.get_me()

        link = f"https://t.me/{bot.username}?start={user_id}"

        user = users.document(str(user_id)).get().to_dict()

        referrals = user.get("referrals", 0) if user else 0

        await query.edit_message_text(
            "👥 INVITE FRIENDS\n\n"
            f"Your referral link:\n{link}\n\n"
            f"Total referrals: {referrals}\n"
            f"Referral reward: {REFERRAL_BONUS} Points"
        )

    elif query.data == "balance":

        user = users.document(str(user_id)).get().to_dict()

        if not user:
            await query.edit_message_text("Account not found.")
            return

        await query.edit_message_text(
            "🏆 YOUR ACCOUNT\n\n"
            f"⭐ Total Points: {int(user.get('balance', 0))}\n"
            f"👥 Referrals: {user.get('referrals', 0)}"
        )

    else:

        await query.edit_message_text(
            "ℹ️ CEYAMINING HELP\n\n"
            "/start - Main menu\n"
            "/help - Help\n"
            "Complete tasks to collect points."
        )


# =========================
# TASK SUBMISSION
# =========================

async def done_task(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query

    await query.answer()

    user_id = query.from_user.id

    task_id = query.data.split("_", 1)[1]

    task_ref = tasks.document(task_id)

    task = task_ref.get()

    if not task.exists or not task.to_dict().get("active", True):

        await query.edit_message_text("Task unavailable.")
        return

    user_ref = users.document(str(user_id))

    if not user_ref.get().exists:
        register_user(user_id)

    submission_id = f"{user_id}_{task_id}"

    submission_ref = submissions.document(submission_id)

    if submission_ref.get().exists:

        await query.edit_message_text(
            "You already submitted this task."
        )
        return

    task_data = task.to_dict()

    submission_ref.create({
        "user_id": user_id,
        "task_id": task_id,
        "title": task_data["title"],
        "reward": task_data["reward"],
        "status": "pending"
    })

    await query.edit_message_text(
        f"✅ Task submitted: {task_data['title']}\n\n"
        "Awaiting admin verification."
    )

    for admin in ADMIN_IDS:

        try:

            await context.bot.send_message(
                admin,
                "NEW TASK SUBMISSION\n\n"
                f"Submission ID: {submission_id}\n"
                f"User: {user_id}\n"
                f"Task: {task_data['title']}\n\n"
                "Use /pending to review."
            )

        except Exception:

            logging.exception("Admin notification failed")


# =========================
# ADMIN ADD TASK
# =========================

async def addtask(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id not in ADMIN_IDS:
        return

    try:

        text = update.message.text.replace(
            "/addtask", "", 1
        ).strip()

        reward, title = text.split("|", 1)

        reward = int(reward.strip())
        title = title.strip()

        if reward <= 0 or not title:
            raise ValueError()

        doc = tasks.document()

        doc.set({
            "title": title,
            "reward": reward,
            "active": True
        })

        await update.message.reply_text(
            "✅ TASK ADDED\n\n"
            f"Task: {title}\n"
            f"Reward: {reward} Points"
        )

    except Exception:

        await update.message.reply_text(
            "Format:\n/addtask 50 | Watch advertisement"
        )


# =========================
# PENDING TASKS
# =========================

async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id not in ADMIN_IDS:
        return

    docs = submissions.where(
        "status", "==", "pending"
    ).stream()

    found = False

    for doc in docs:

        found = True

        data = doc.to_dict()

        keyboard = [[

            InlineKeyboardButton(
                "✅ Approve",
                callback_data=f"approve_{doc.id}"
            ),

            InlineKeyboardButton(
                "❌ Reject",
                callback_data=f"reject_{doc.id}"
            )

        ]]

        await update.message.reply_text(

            f"Submission: {doc.id}\n"
            f"User: {data['user_id']}\n"
            f"Task: {data['title']}",

            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    if not found:

        await update.message.reply_text(
            "No pending submissions."
        )


# =========================
# APPROVE / REJECT
# =========================

@firestore.transactional
def review_transaction(
    transaction,
    submission_ref,
    user_ref,
    referrer_ref,
    action
):

    submission = submission_ref.get(transaction=transaction)

    if not submission.exists:
        return None

    data = submission.to_dict()

    if data["status"] != "pending":
        return None

    user = user_ref.get(transaction=transaction)

    if not user.exists:
        return None

    user_data = user.to_dict()

    if action == "approve":

        transaction.update(
            submission_ref,
            {"status": "approved"}
        )

        transaction.update(
            user_ref,
            {"balance": firestore.Increment(data["reward"])}
        )

        referrer = user_data.get("referred_by")

        if referrer and not user_data.get("referral_paid", False):

            if referrer_ref and referrer_ref.get(
                transaction=transaction
            ).exists:

                transaction.update(
                    referrer_ref,
                    {"balance": firestore.Increment(REFERRAL_BONUS)}
                )

            transaction.update(
                user_ref,
                {"referral_paid": True}
            )

        return {
            "status": "approved",
            "user_id": data["user_id"],
            "reward": data["reward"],
            "referrer": referrer
        }

    transaction.update(
        submission_ref,
        {"status": "rejected"}
    )

    return {
        "status": "rejected",
        "user_id": data["user_id"]
    }


async def review(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query

    await query.answer()

    if query.from_user.id not in ADMIN_IDS:
        return

    action, submission_id = query.data.split("_", 1)

    submission_ref = submissions.document(submission_id)

    snapshot = submission_ref.get()

    if not snapshot.exists:
        await query.edit_message_text("Submission not found.")
        return

    data = snapshot.to_dict()

    user_id = data["user_id"]

    user_ref = users.document(str(user_id))

    user = user_ref.get()

    if not user.exists:
        await query.edit_message_text("User not found.")
        return

    referrer = user.to_dict().get("referred_by")

    referrer_ref = (
        users.document(str(referrer))
        if referrer else None
    )

    transaction = db.transaction()

    result = review_transaction(
        transaction,
        submission_ref,
        user_ref,
        referrer_ref,
        action
    )

    if not result:

        await query.edit_message_text(
            "Already reviewed or submission unavailable."
        )
        return

    if result["status"] == "approved":

        await context.bot.send_message(
            user_id,
            f"🎉 TASK APPROVED!\n"
            f"You earned {int(result['reward'])} Points."
        )

        if result["referrer"]:

            await context.bot.send_message(
                result["referrer"],
                f"🎁 Referral bonus: {REFERRAL_BONUS} Points!"
            )

        await query.edit_message_text(
            "✅ TASK APPROVED"
        )

    else:

        await context.bot.send_message(
            user_id,
            "Your task submission was rejected."
        )

        await query.edit_message_text(
            "❌ TASK REJECTED"
        )


# =========================
# HELP
# =========================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "CEYAMINING BOT\n\n"
        "/start - Main menu\n"
        "/help - Help\n\n"
        "Earn points by completing approved tasks."
    )


# =========================
# MAIN
# =========================

def main():

    if not TOKEN:
        raise ValueError("BOT_TOKEN is missing!")

    if not ADMIN_IDS:
        raise ValueError("ADMIN_IDS is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(CommandHandler("help", help_command))

    app.add_handler(CommandHandler("addtask", addtask))

    app.add_handler(CommandHandler("pending", pending))

    app.add_handler(
        CallbackQueryHandler(
            done_task,
            pattern=r"^done_.+$"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            review,
            pattern=r"^(approve|reject)_.+$"
        )
    )

    app.add_handler(
        CallbackQueryHandler(buttons)
    )

    print("CEYAMINING FIREBASE BOT IS RUNNING!")

    app.run_polling()


if __name__ == "__main__":
    main()




    
