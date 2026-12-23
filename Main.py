import json
import logging
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import firebase_admin
from firebase_admin import credentials, firestore
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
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

try:
    KIGALI = ZoneInfo("Africa/Kigali")
except ZoneInfoNotFoundError:
    # Add "tzdata" to requirements.txt so this fallback is rarely needed.
    KIGALI = timezone.utc

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)
logger = logging.getLogger("ceyamining")


# =========================================================
# FIREBASE INITIALIZATION
# =========================================================

def initialize_firebase():
    if not FIREBASE_KEY:
        raise RuntimeError("Missing environment variable: FIREBASE_SERVICE_ACCOUNT_JSON")

    try:
        service_account = json.loads(FIREBASE_KEY)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "FIREBASE_SERVICE_ACCOUNT_JSON must contain valid JSON."
        ) from exc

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
        [InlineKeyboardButton("🎁 Daily Check-in", callback_data="checkin")],
        [InlineKeyboardButton("👥 Invite Friends", callback_data="invite")],
        [InlineKeyboardButton("💰 My Balance", callback_data="balance")],
        [InlineKeyboardButton("🏆 Leaderboard", callback_data="leaderboard")],
        [InlineKeyboardButton("ℹ️ Help", callback_data="help")],
    ])


def back_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Main Menu", callback_data="home")]
    ])


async def show_page(query, text, reply_markup=None):
    """Edit the current bot message, falling back to a new message if needed."""
    try:
        await query.edit_message_text(
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except Exception:
        logger.exception("Could not edit Telegram message")
        try:
            await query.message.reply_text(
                text=text,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        except Exception:
            logger.exception("Could not send replacement Telegram message")


# =========================================================
# USER REGISTRATION + REFERRALS
# =========================================================

@firestore.transactional
def _register_transaction(transaction, new_user_ref, referrer_ref, profile):
    existing_user = new_user_ref.get(transaction=transaction)

    if existing_user.exists:
        return "existing"

    referrer_snapshot = None
    if referrer_ref is not None:
        referrer_snapshot = referrer_ref.get(transaction=transaction)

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

    if referrer_snapshot is not None and referrer_snapshot.exists:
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
# COMMANDS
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
            logger.info("Ignoring invalid referral parameter")

    try:
        status = register_user(telegram_user, referrer_id)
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
            "⚠️ We could not open your account right now. Please try /start again."
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = (
        "ℹ️ CEYAMINING HELP\n\n"
        "/start — Open the bot\n"
        "/help — Show this help message\n\n"
        f"🎁 Welcome bonus: {WELCOME_BONUS} points (once per account)\n"
        f"👥 Referral bonus: {REFERRAL_BONUS} points for a newly registered friend\n"
        f"📅 Daily check-in: {DAILY_BONUS} points (once per Kigali calendar day)\n\n"
        "Points shown in this bot are points, not cash. "
        "Do not send money or share passwords or verification codes."
    )
    await update.message.reply_text(message, reply_markup=main_menu())


# =========================================================
# BUTTON HANDLER
# =========================================================

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None:
        return

    await query.answer()
    user_id = query.from_user.id
    user_ref = users.document(str(user_id))
    action = query.data

    if action == "home":
        await show_page(
            query,
            "🚀 CEYAMINING MAIN MENU\n\nChoose an option below:",
            main_menu(),
        )
        return

    if action == "help":
        await show_page(
            query,
            "ℹ️ CEYAMINING HELP\n\n"
            "/start — Open the bot\n"
            "/help — Show help\n\n"
            f"🎁 Welcome bonus: {WELCOME_BONUS} points (once)\n"
            f"👥 Referral bonus: {REFERRAL_BONUS} points for a new user\n"
            f"📅 Daily check-in: {DAILY_BONUS} points once per Kigali day\n\n"
            "Points are not cash. Never share passwords or Telegram codes.",
            back_menu(),
        )
        return

    if action == "checkin":
        try:
            result = claim_daily_bonus(user_id)
            if result == "missing":
                text = "Account not found. Please use /start first."
            elif result == "already":
                text = "✅ You have already checked in today.\nCome back tomorrow!"
            else:
                text = f"🎉 Check-in successful!\nYou earned {DAILY_BONUS} points."
            await show_page(query, text, back_menu())
        except Exception:
            logger.exception("Daily check-in failed")
            await show_page(
                query,
                "⚠️ Check-in could not be completed. Please try again later.",
                back_menu(),
            )
        return

    if action == "invite":
        try:
            snapshot = user_ref.get()
            if not snapshot.exists:
                await show_page(query, "Account not found. Please use /start.", back_menu())
                return

            bot_info = await context.bot.get_me()
            if not bot_info.username:
                raise RuntimeError("The Telegram bot has no username configured.")

            user_data = snapshot.to_dict() or {}
            referral_link = f"https://t.me/{bot_info.username}?start={user_id}"
            referrals = int(user_data.get("referrals", 0))

            await show_page(
                query,
                "👥 INVITE FRIENDS\n\n"
                f"🔗 Your referral link:\n{referral_link}\n\n"
                f"👥 Successful referrals: {referrals}\n"
                f"🎁 Reward per new registered user: {REFERRAL_BONUS} points\n\n"
                "A reward is given only when a new user opens the bot using your link.",
                back_menu(),
            )
        except Exception:
            logger.exception("Referral page failed")
            await show_page(query, "Unable to load your referral link right now.", back_menu())
        return

    if action == "balance":
        try:
            snapshot = user_ref.get()
            if not snapshot.exists:
                await show_page(query, "Account not found. Please use /start.", back_menu())
                return

            data = snapshot.to_dict() or {}
            balance = int(data.get("balance", 0))
            referrals = int(data.get("referrals", 0))

            await show_page(
                query,
                "💰 YOUR CEYAMINING ACCOUNT\n\n"
                f"⭐ Balance: {balance} points\n"
                f"👥 Successful referrals: {referrals}\n\n"
                "Keep collecting points every day!",
                back_menu(),
            )
        except Exception:
            logger.exception("Balance lookup failed")
            await show_page(query, "Unable to load your balance right now.", back_menu())
        return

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
                display_name = data.get("first_name") or "User"
                # Avoid exposing Telegram user IDs in the public leaderboard.
                display_name = str(display_name).replace("\n", " ")[:30]
                points = int(data.get("balance", 0))
                lines.append(f"{count}. {display_name} — {points} points")

            if count == 0:
                lines.append("No users yet.")

            await show_page(query, "\n".join(lines), back_menu())
        except Exception:
            logger.exception("Leaderboard failed")
            await show_page(query, "Unable to load the leaderboard right now.", back_menu())
        return

    await show_page(query, "Unknown option. Please return to the main menu.", main_menu())


# =========================================================
# ERROR HANDLER
# =========================================================

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(
        "Unhandled Telegram application error",
        exc_info=context.error,
    )


# =========================================================
# START APPLICATION
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError("Missing environment variable: BOT_TOKEN")

    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CallbackQueryHandler(buttons))
    application.add_error_handler(error_handler)

    logger.info("CEYAMINING bot is starting")
    application.run_polling()


if __name__ == "__main__":
    main()
    
