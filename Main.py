import json
import logging
import os
import threading

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import firebase_admin
from firebase_admin import credentials, firestore
from flask import Flask

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)


# =========================================================
# CONFIGURATION
# =========================================================

TOKEN = os.getenv("BOT_TOKEN")
FIREBASE_KEY = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")

WELCOME_BONUS = 10
REFERRAL_BONUS = 10
DAILY_BONUS = 5
LEADERBOARD_LIMIT = 10

web = Flask(__name__)

try:
    KIGALI = ZoneInfo("Africa/Kigali")
except ZoneInfoNotFoundError:
    KIGALI = timezone.utc


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)

logger = logging.getLogger("ceyamining")


# =========================================================
# WEB SERVER
# =========================================================

@web.route("/")
def home():
    return "CEYAMINING BOT IS ONLINE", 200


@web.route("/health")
def health():
    return "OK", 200


def run_web():
    port = int(os.environ.get("PORT", 10000))
    web.run(host="0.0.0.0", port=port)


# =========================================================
# FIREBASE
# =========================================================

def initialize_firebase():

    if not FIREBASE_KEY:
        raise RuntimeError(
            "Missing FIREBASE_SERVICE_ACCOUNT_JSON"
        )

    try:
        service_account = json.loads(FIREBASE_KEY)

    except json.JSONDecodeError as exc:
        raise RuntimeError("Invalid Firebase JSON") from exc

    if not firebase_admin._apps:
        cred = credentials.Certificate(service_account)
        firebase_admin.initialize_app(cred)

    return firestore.client()


db = initialize_firebase()
users = db.collection("users")


# =========================================================
# MENUS
# =========================================================

def main_menu():

    return InlineKeyboardMarkup([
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
        ],
        [
            InlineKeyboardButton(
                "ℹ️ Help",
                callback_data="help"
            )
        ],
    ])


def back_menu():

    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔙 Main Menu",
                callback_data="home"
            )
        ]
    ])


async def show_page(query, text, reply_markup=None):

    try:
        await query.edit_message_text(
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )

    except Exception:
        logger.exception("Message edit failed")

        try:
            await query.message.reply_text(
                text=text,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )

        except Exception:
            logger.exception("Replacement message failed")


# =========================================================
# REGISTRATION
# =========================================================

@firestore.transactional
def _register_transaction(
    transaction,
    new_user_ref,
    referrer_ref,
    profile
):

    existing = new_user_ref.get(transaction=transaction)

    if existing.exists:
        return "existing"

    referrer = None

    if referrer_ref is not None:
        referrer = referrer_ref.get(transaction=transaction)

    now = datetime.now(timezone.utc).isoformat()

    user_data = {
        "user_id": int(profile["user_id"]),
        "first_name": profile.get("first_name") or "Telegram User",
        "username": profile.get("username"),
        "balance": WELCOME_BONUS,
        "referrals": 0,
        "referred_by": None,
        "daily_checkin": None,
        "created_at": now,
        "updated_at": now,
    }

    if referrer is not None and referrer.exists:

        user_data["referred_by"] = int(referrer_ref.id)

        transaction.update(
            referrer_ref,
            {
                "balance": firestore.Increment(REFERRAL_BONUS),
                "referrals": firestore.Increment(1),
                "updated_at": now,
            },
        )

    transaction.set(new_user_ref, user_data)

    return "created"


def register_user(telegram_user, referrer_id=None):

    user_id = int(telegram_user.id)

    user_ref = users.document(str(user_id))

    referrer_ref = None

    if referrer_id and int(referrer_id) != user_id:

        referrer_ref = users.document(str(int(referrer_id)))

    profile = {
        "user_id": user_id,
        "first_name": telegram_user.first_name or "Telegram User",
        "username": telegram_user.username,
    }

    return _register_transaction(
        db.transaction(),
        user_ref,
        referrer_ref,
        profile,
    )


# =========================================================
# DAILY CHECK-IN
# =========================================================

@firestore.transactional
def _checkin_transaction(transaction, user_ref, today):

    snapshot = user_ref.get(transaction=transaction)

    if not snapshot.exists:
        return "missing"

    data = snapshot.to_dict() or {}

    if data.get("daily_checkin") == today:
        return "already"

    transaction.update(
        user_ref,
        {
            "balance": firestore.Increment(DAILY_BONUS),
            "daily_checkin": today,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )

    return "success"


def claim_daily_bonus(user_id):

    today = datetime.now(KIGALI).date().isoformat()

    return _checkin_transaction(
        db.transaction(),
        users.document(str(user_id)),
        today,
    )


# =========================================================
# START COMMAND
# =========================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    telegram_user = update.effective_user

    if telegram_user is None or update.message is None:
        return

    referrer_id = None

    if context.args:

        try:
            candidate = int(context.args[0])

            if candidate > 0 and candidate != telegram_user.id:
                referrer_id = candidate

        except (TypeError, ValueError):
            logger.info("Invalid referral parameter")

    try:

        status = register_user(
            telegram_user,
            referrer_id
        )

        if status == "created":

            welcome = (
                "🎉 Your account has been created!\n"
                f"🎁 Welcome bonus: {WELCOME_BONUS} points\n"
            )

        else:

            welcome = "👋 Welcome back to CEYAMINING!\n"

        await update.message.reply_text(
            "🚀 CEYAMINING\n\n"
            + welcome
            + f"👥 Referral reward: {REFERRAL_BONUS} points\n"
            + f"📅 Daily check-in: {DAILY_BONUS} points\n\n"
            + "Choose an option:",
            reply_markup=main_menu(),
        )

    except Exception:

        logger.exception("Registration failed")

        await update.message.reply_text(
            "⚠️ Account error. Please try again later."
        )


# =========================================================
# HELP
# =========================================================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "ℹ️ CEYAMINING HELP\n\n"
        "/start — Open bot\n"
        "/help — Show help\n\n"
        f"🎁 Welcome bonus: {WELCOME_BONUS} points\n"
        f"👥 Referral bonus: {REFERRAL_BONUS} points\n"
        f"📅 Daily check-in: {DAILY_BONUS} points\n\n"
        "Points are not cash. Never share passwords or verification codes.",
        reply_markup=main_menu(),
    )


# =========================================================
# BUTTONS
# =========================================================

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):

    query = update.callback_query

    if query is None:
        return

    await query.answer()

    user_id = query.from_user.id

    user_ref = users.document(str(user_id))

    action = query.data

    # HOME

    if action == "home":

        await show_page(
            query,
            "🚀 CEYAMINING MAIN MENU\n\nChoose an option:",
            main_menu(),
        )

        return

    # HELP

    if action == "help":

        await show_page(
            query,
            "ℹ️ CEYAMINING HELP\n\n"
            "/start — Open bot\n"
            "/help — Show help\n\n"
            "Points are not cash.",
            back_menu(),
        )

        return

    # DAILY CHECK-IN

    if action == "checkin":

        try:

            result = claim_daily_bonus(user_id)

            if result == "missing":

                message = "Account not found. Use /start first."

            elif result == "already":

                message = "✅ Already checked in today!"

            else:

                message = f"🎉 You earned {DAILY_BONUS} points!"

            await show_page(
                query,
                message,
                back_menu(),
            )

        except Exception:

            logger.exception("Check-in failed")

            await show_page(
                query,
                "Check-in failed. Try again later.",
                back_menu(),
            )

        return

    # INVITE FRIENDS

    if action == "invite":

        try:

            snapshot = user_ref.get()

            if not snapshot.exists:

                await show_page(
                    query,
                    "Use /start first.",
                    back_menu(),
                )

                return

            bot_info = await context.bot.get_me()

            referral_link = (
                f"https://t.me/{bot_info.username}?start={user_id}"
            )

            data = snapshot.to_dict() or {}

            await show_page(
                query,
                "👥 INVITE FRIENDS\n\n"
                f"🔗 Your referral link:\n{referral_link}\n\n"
                f"👥 Successful referrals: {data.get('referrals', 0)}\n"
                f"🎁 Reward: {REFERRAL_BONUS} points",
                back_menu(),
            )

        except Exception:

            logger.exception("Invite failed")

            await show_page(
                query,
                "Unable to load referral link.",
                back_menu(),
            )

        return

    # BALANCE

    if action == "balance":

        try:

            snapshot = user_ref.get()

            if not snapshot.exists:

                await show_page(
                    query,
                    "Use /start first.",
                    back_menu(),
                )

                return

            data = snapshot.to_dict() or {}

            await show_page(
                query,
                "💰 YOUR ACCOUNT\n\n"
                f"⭐ Balance: {data.get('balance', 0)} points\n"
                f"👥 Referrals: {data.get('referrals', 0)}",
                back_menu(),
            )

        except Exception:

            logger.exception("Balance failed")

            await show_page(
                query,
                "Unable to load balance.",
                back_menu(),
            )

        return

    # LEADERBOARD

    if action == "leaderboard":

        try:

            documents = (
                users.order_by(
                    "balance",
                    direction=firestore.Query.DESCENDING,
                )
                .limit(LEADERBOARD_LIMIT)
                .stream()
            )

            lines = ["🏆 CEYAMINING TOP 10\n"]

            count = 0

            for count, document in enumerate(documents, start=1):

                data = document.to_dict() or {}

                name = str(data.get("first_name") or "User")

                name = name.replace("\n", " ")[:30]

                lines.append(
                    f"{count}. {name} — {data.get('balance', 0)} points"
                )

            if count == 0:
                lines.append("No users yet.")

            await show_page(
                query,
                "\n".join(lines),
                back_menu(),
            )

        except Exception:

            logger.exception("Leaderboard failed")

            await show_page(
                query,
                "Unable to load leaderboard.",
                back_menu(),
            )

        return

    await show_page(
        query,
        "Unknown option.",
        main_menu(),
    )


# =========================================================
# ERROR HANDLER
# =========================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):

    logger.error(
        "Telegram application error",
        exc_info=context.error,
    )


# =========================================================
# MAIN
# =========================================================

def main():

    if not TOKEN:
        raise RuntimeError(
            "Missing BOT_TOKEN environment variable"
        )

    threading.Thread(
        target=run_web,
        daemon=True,
    ).start()

    application = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CallbackQueryHandler(buttons)
    )

    application.add_error_handler(error_handler)

    logger.info("CEYAMINING BOT STARTING")

    application.run_polling()


if __name__ == "__main__":
    import asyncio

    asyncio.set_event_loop(asyncio.new_event_loop())
    main()
