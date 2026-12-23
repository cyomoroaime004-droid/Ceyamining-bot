import os
import json
import logging
from datetime import datetime, timezone, date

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

# =================================
# CONFIGURATION
# =================================

TOKEN = os.getenv("BOT_TOKEN")

WELCOME_BONUS = 10
REFERRAL_BONUS = 10
DAILY_BONUS = 5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)

# =================================
# FIREBASE
# =================================

firebase_key = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")

if not firebase_key:
    raise ValueError("FIREBASE_SERVICE_ACCOUNT_JSON missing!")

cred = credentials.Certificate(json.loads(firebase_key))

if not firebase_admin._apps:
    firebase_admin.initialize_app(cred)

db = firestore.client()

users = db.collection("users")


# =================================
# REGISTER USER
# =================================

@firestore.transactional
def register_transaction(
    transaction,
    user_ref,
    referrer_ref,
    user_id
):

    user = user_ref.get(transaction=transaction)

    if user.exists:
        return False

    referrer = None

    if referrer_ref:
        referrer = referrer_ref.get(transaction=transaction)

    data = {
        "user_id": user_id,
        "balance": WELCOME_BONUS,
        "referrals": 0,
        "referred_by": None,
        "referral_paid": False,
        "welcome_bonus": True,
        "daily_checkin": None,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    if referrer and referrer.exists:
        data["referred_by"] = int(referrer.id)

        transaction.update(
            referrer_ref,
            {
                "referrals": firestore.Increment(1)
            }
        )

    transaction.set(user_ref, data)

    return True


def register_user(user_id, referrer=None):

    user_ref = users.document(str(user_id))

    referrer_ref = None

    if referrer and referrer != user_id:
        referrer_ref = users.document(str(referrer))

    transaction = db.transaction()

    return register_transaction(
        transaction,
        user_ref,
        referrer_ref,
        user_id
    )


# =================================
# DAILY CHECK-IN
# =================================

@firestore.transactional
def checkin_transaction(transaction, user_ref):

    user = user_ref.get(transaction=transaction)

    if not user.exists:
        return None

    data = user.to_dict()

    today = date.today().isoformat()

    if data.get("daily_checkin") == today:
        return "already"

    referrer = data.get("referred_by")

    referrer_ref = (
        users.document(str(referrer))
        if referrer else None
    )

    referrer_data = None

    if referrer_ref:
        referrer_snapshot = referrer_ref.get(
            transaction=transaction
        )

        if referrer_snapshot.exists:
            referrer_data = referrer_snapshot.to_dict()

    transaction.update(
        user_ref,
        {
            "balance": firestore.Increment(DAILY_BONUS),
            "daily_checkin": today
        }
    )

    if referrer_data and not data.get("referral_paid", False):

        transaction.update(
            referrer_ref,
            {
                "balance": firestore.Increment(REFERRAL_BONUS)
            }
        )

        transaction.update(
            user_ref,
            {
                "referral_paid": True
            }
        )

    return {
        "reward": DAILY_BONUS,
        "referral": bool(
            referrer_data and not data.get("referral_paid", False)
        )
    }


# =================================
# START
# =================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    user_id = update.effective_user.id

    referrer = None

    if context.args:
        try:
            referrer = int(context.args[0])
        except ValueError:
            pass

    try:
        register_user(user_id, referrer)

    except Exception:
        logger.exception("Registration failed")

        await update.message.reply_text(
            "Registration failed. Please try again later."
        )
        return

    keyboard = [

        [
            InlineKeyboardButton(
                "🎁 Daily Check-in",
                callback_data="checkin"
            )
        ],

        [
            InlineKeyboardButton(
                "👥 Invite Friends",
                callback_data="invite"
            )
        ],

        [
            InlineKeyboardButton(
                "💰 My Balance",
                callback_data="balance"
            )
        ],

        [
            InlineKeyboardButton(
                "🏆 Leaderboard",
                callback_data="leaderboard"
            )
        ]

    ]

    await update.message.reply_text(

        "🚀 WELCOME TO CEYAMINING!\n\n"

        "🎁 Welcome Bonus: 10 Points\n"
        "👥 Referral Bonus: 10 Points\n"
        "📅 Daily Check-in: 5 Points\n\n"

        "Choose an option below:",

        reply_markup=InlineKeyboardMarkup(keyboard)

    )


# =================================
# BUTTONS
# =================================

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query

    await query.answer()

    user_id = query.from_user.id

    user_ref = users.document(str(user_id))

    if query.data == "checkin":

        try:

            result = checkin_transaction(
                db.transaction(),
                user_ref
            )

            if result is None:

                await query.edit_message_text(
                    "Account not found. Use /start."
                )
                return

            if result == "already":

                await query.edit_message_text(
                    "✅ You already collected today's bonus!\n"
                    "Come back tomorrow."
                )
                return

            message = (
                "🎉 DAILY CHECK-IN SUCCESS!\n\n"
                f"⭐ You earned {DAILY_BONUS} Points."
            )

            if result["referral"]:

                message += (
                    "\n\n🎁 Your inviter also received "
                    f"{REFERRAL_BONUS} Points!"
                )

            await query.edit_message_text(message)

        except Exception:

            logger.exception("Check-in failed")

            await query.edit_message_text(
                "Something went wrong. Try again."
            )

    elif query.data == "invite":

        bot = await context.bot.get_me()

        link = (
            f"https://t.me/{bot.username}"
            f"?start={user_id}"
        )

        user = user_ref.get().to_dict()

        referrals = user.get("referrals", 0)

        await query.edit_message_text(

            "👥 INVITE FRIENDS\n\n"

            "Your referral link:\n"
            f"{link}\n\n"

            f"Total referrals: {referrals}\n"
            f"Reward: {REFERRAL_BONUS} Points\n\n"

            "Share your link with friends!"

        )

    elif query.data == "balance":

        user = user_ref.get().to_dict()

        if not user:

            await query.edit_message_text(
                "Account not found."
            )
            return

        await query.edit_message_text(

            "💰 YOUR CEYAMINING ACCOUNT\n\n"

            f"⭐ Balance: {user.get('balance', 0)} Points\n"
            f"👥 Referrals: {user.get('referrals', 0)}\n\n"

            "Keep checking in every day!"

        )

    elif query.data == "leaderboard":

        docs = users.order_by(
            "balance",
            direction=firestore.Query.DESCENDING
        ).limit(10).stream()

        message = "🏆 TOP 10 USERS\n\n"

        position = 1

        for doc in docs:

            data = doc.to_dict()

            message += (
                f"{position}. User {doc.id} - "
                f"{data.get('balance', 0)} Points\n"
            )

            position += 1

        await query.edit_message_text(message)


# =================================
# HELP
# =================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    await update.message.reply_text(

        "🚀 CEYAMINING HELP\n\n"

        "/start - Start bot\n"
        "/help - Help\n\n"

        "🎁 Welcome Bonus: 10 Points\n"
        "👥 Referral Bonus: 10 Points\n"
        "📅 Daily Check-in: 5 Points\n\n"

        "Collect points every day!"

    )


# =================================
# MAIN
# =================================

def main():

    if not TOKEN:
        raise ValueError("BOT_TOKEN missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("help", help_command)
    )

    app.add_handler(
        CallbackQueryHandler(buttons)
    )

    logger.info("CEYAMINING BOT STARTED!")

    app.run_polling()


if __name__ == "__main__":
    main()
