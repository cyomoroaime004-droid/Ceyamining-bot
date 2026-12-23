import os
import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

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
FIREBASE_KEY = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")

WELCOME_BONUS = 10
REFERRAL_BONUS = 10
DAILY_BONUS = 5

KIGALI = ZoneInfo("Africa/Kigali")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)

# =================================
# FIREBASE
# =================================

if not FIREBASE_KEY:
    raise ValueError("FIREBASE_SERVICE_ACCOUNT_JSON missing!")

cred = credentials.Certificate(json.loads(FIREBASE_KEY))

if not firebase_admin._apps:
    firebase_admin.initialize_app(cred)

db = firestore.client()
users = db.collection("users")


# =================================
# MAIN MENU
# =================================

def main_menu():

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

    return InlineKeyboardMarkup(keyboard)


def back_menu():

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔙 Main Menu",
                callback_data="home"
            )
        ]
    ])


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

    referrer_data = None

    if referrer_ref:
        referrer = referrer_ref.get(
            transaction=transaction
        )

        if referrer.exists:
            referrer_data = referrer.to_dict()

    data = {
        "user_id": user_id,
        "balance": WELCOME_BONUS,
        "referrals": 0,
        "referred_by": None,
        "referral_paid": False,
        "daily_checkin": None,
        "created_at": datetime.now(
            timezone.utc
        ).isoformat()
    }

    if referrer_data:

        data["referred_by"] = int(referrer_ref.id)
        data["referral_paid"] = True

        transaction.update(
            referrer_ref,
            {
                "balance": firestore.Increment(
                    REFERRAL_BONUS
                ),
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

    today = datetime.now(KIGALI).date().isoformat()

    if data.get("daily_checkin") == today:
        return "already"

    transaction.update(
        user_ref,
        {
            "balance": firestore.Increment(DAILY_BONUS),
            "daily_checkin": today
        }
    )

    return DAILY_BONUS


# =================================
# START COMMAND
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

        logger.exception("Registration error")

        await update.message.reply_text(
            "⚠️ Registration failed. Please try again."
        )

        return

    await update.message.reply_text(

        "🚀 WELCOME TO CEYAMINING!\n\n"

        "🎁 Welcome Bonus: 10 Points\n"
        "👥 Referral Bonus: 10 Points\n"
        "📅 Daily Check-in: 5 Points\n\n"

        "⭐ Start collecting points today!\n\n"

        "Choose an option:",

        reply_markup=main_menu()

    )


# =================================
# BUTTON HANDLER
# =================================

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query

    await query.answer()

    user_id = query.from_user.id

    user_ref = users.document(str(user_id))

    action = query.data

    # HOME

    if action == "home":

        await query.edit_message_text(

            "🚀 CEYAMINING MAIN MENU\n\n"
            "Choose an option below:",

            reply_markup=main_menu()

        )

    # CHECK-IN

    elif action == "checkin":

        try:

            result = checkin_transaction(
                db.transaction(),
                user_ref
            )

            if result is None:

                await query.edit_message_text(
                    "Account not found. Use /start.",
                    reply_markup=back_menu()
                )

                return

            if result == "already":

                await query.edit_message_text(

                    "✅ YOU ALREADY CHECKED IN!\n\n"
                    "Come back tomorrow for another bonus.",

                    reply_markup=back_menu()

                )

                return

            await query.edit_message_text(

                "🎉 CHECK-IN SUCCESS!\n\n"
                f"⭐ You earned {DAILY_BONUS} Points!\n\n"
                "Come back tomorrow!",

                reply_markup=back_menu()

            )

        except Exception:

            logger.exception("Check-in error")

            await query.edit_message_text(

                "⚠️ Something went wrong. Try again.",

                reply_markup=back_menu()

            )

    # INVITE

    elif action == "invite":

        try:

            bot = await context.bot.get_me()

            link = (
                f"https://t.me/{bot.username}"
                f"?start={user_id}"
            )

            snapshot = user_ref.get()

            if not snapshot.exists:

                await query.edit_message_text(
                    "Account not found. Use /start.",
                    reply_markup=back_menu()
                )

                return

            user = snapshot.to_dict()

            referrals = user.get("referrals", 0)

            await query.edit_message_text(

                "👥 INVITE FRIENDS\n\n"

                "🔗 YOUR REFERRAL LINK:\n"
                f"{link}\n\n"

                f"👥 Total Referrals: {referrals}\n"
                f"🎁 Reward: {REFERRAL_BONUS} Points\n\n"

                "Share your link with friends!",

                reply_markup=back_menu()

            )

        except Exception:

            logger.exception("Invite error")

            await query.edit_message_text(
                "Unable to load referral information.",
                reply_markup=back_menu()
            )

    # BALANCE

    elif action == "balance":

        try:

            snapshot = user_ref.get()

            if not snapshot.exists:

                await query.edit_message_text(
                    "Account not found. Use /start.",
                    reply_markup=back_menu()
                )

                return

            user = snapshot.to_dict()

            await query.edit_message_text(

                "💰 YOUR CEYAMINING ACCOUNT\n\n"

                f"⭐ Balance: {user.get('balance', 0)} Points\n"
                f"👥 Referrals: {user.get('referrals', 0)}\n\n"

                "Keep collecting points every day!",

                reply_markup=back_menu()

            )

        except Exception:

            logger.exception("Balance error")

            await query.edit_message_text(
                "Unable to load balance.",
                reply_markup=back_menu()
            )

    # LEADERBOARD

    elif action == "leaderboard":

        try:

            docs = users.order_by(
                "balance",
                direction=firestore.Query.DESCENDING
            ).limit(10).stream()

            message = "🏆 CEYAMINING TOP 10\n\n"

            position = 1

            for doc in docs:

                data = doc.to_dict()

                message += (
                    f"{position}. User {doc.id[-4:]}"
                    f" - {data.get('balance', 0)} Points\n"
                )

                position += 1

            if position == 1:
                message += "No users yet."

            await query.edit_message_text(

                message,

                reply_markup=back_menu()

            )

        except Exception:

            logger.exception("Leaderboard error")

            await query.edit_message_text(
                "Unable to load leaderboard.",
                reply_markup=back_menu()
            )


# =================================
# HELP
# =================================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(

        "🚀 CEYAMINING HELP\n\n"

        "/start - Start bot\n"
        "/help - Help\n\n"

        "🎁 Welcome Bonus: 10 Points\n"
        "👥 Referral Bonus: 10 Points\n"
        "📅 Daily Check-in: 5 Points\n\n"

        "Invite friends and collect points!"

    )


# =================================
# ERROR HANDLER
# =================================

async def error_handler(update, context):

    logger.error(
        "Telegram error: %s",
        context.error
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

    app.add_error_handler(error_handler)

    logger.info("CEYAMINING BOT STARTED!")

    app.run_polling()


if __name__ == "__main__":
    main()
