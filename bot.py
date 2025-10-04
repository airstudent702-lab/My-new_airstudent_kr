
# -*- coding: utf-8 -*-
import logging
import json
import time
import asyncio
import io
from concurrent.futures import ThreadPoolExecutor

# Telegram Libraries
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
    ConversationHandler,
    CallbackQueryHandler,
)
from telegram.error import BadRequest

# Other Libraries
import httpx

# --- Configuration ---
BOT_TOKEN = "8054989436:AAEPG9tfceCB5c59TZm87p4zHRxG7fGPpHM"
API_URL = "https://jwt-api-bot.vercel.app/token"
# <<<< MAX_CONCURRENT_REQUESTS লাইনটি মুছে ফেলা হয়েছে >>>>

# --- Developer and Support Links ---
DEVELOPER_URL = "https://t.me/airstudent4"
SUPPORT_CHANNEL_URL = "https://t.me/+nRznbJd6h9UyMmE1"

# --- Logging Setup ---
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- Conversation States ---
SELECTING_FILE, CHOOSE_PROCESSING_OPTION, GETTING_CUSTOM_AMOUNT = range(3)

# --- Texts and Messages ---
# (এখানে টেক্সট অপরিবর্তিত আছে)
WELCOME_MESSAGE = "👋 Welcome, {user_mention}!\nআমি Free Fire Guest ID JWT Generator Bot.\n\nশুরু করতে আপনার `.json` ফাইলটি আপলোড করুন।"
FILE_PROMPT_MESSAGE = "অনুগ্রহ করে আপনার `.json` ফাইলটি পাঠান।"
INVALID_FILE_MESSAGE = "❌ শুধুমাত্র `.json` ফাইল গ্রহণ করা হবে। আবার চেষ্টা করুন।"
EMPTY_FILE_MESSAGE = "❌ আপনার ফাইলটি খালি। দয়া করে অ্যাকাউন্টের তথ্যসহ ফাইল পাঠান।"
FILE_SUCCESS_MESSAGE = "✅ আপনার ফাইলে {count} টি অ্যাকাউন্ট পাওয়া গেছে।\nআপনি কতগুলো অ্যাকাউন্ট প্রসেস করতে চান তা বেছে নিন:"
CUSTOM_AMOUNT_PROMPT = "আপনি কতগুলো অ্যাকাউন্ট প্রসেস করতে চান তার সংখ্যা লিখুন:"
INVALID_NUMBER_MESSAGE = "❌ এটি একটি ভুল সংখ্যা। আবার চেষ্টা করুন।"
PROCESSING_MESSAGE = "⚙️ {count} টি অ্যাকাউন্টের টোকেন জেনারেট করা হচ্ছে..."
CANCEL_MESSAGE = "⛔ অনুরোধ বাতিল করা হয়েছে। আবার শুরু করতে /start লিখুন।"
GENERIC_ERROR_MESSAGE = "🤔 কিছু একটা সমস্যা হয়েছে। আবার শুরু করতে /start লিখুন।"
PROGRESS_UPDATE_TEXT = "⚙️ প্রসেস চলছে: {processed}/{total}\n[{bar}] {percent}%\n🕒 সময়: {elapsed}"
FINAL_SUMMARY_TEXT = "✅ কাজ সম্পন্ন!\n\n- মোট অ্যাকাউন্ট: {total}\n- ✔️ সফল: {success_count}\n- ❌ ত্রুটি: {error_count}\n- ⏱️ মোট সময়: {total_time}"
SUCCESSFUL_TOKENS_CAPTION = "🎉 আপনার JWT টোকেনগুলো প্রস্তুত!"
ERROR_LOG_CAPTION = "📄 ত্রুটিগুলোর লগ ফাইল।"
PROCESS_PAUSED_MESSAGE = "⏸️ প্রসেসটি সাময়িকভাবে थांबানো হয়েছে।"
PROCESS_RESUMED_MESSAGE = "▶️ প্রসেসটি আবার চালু করা হয়েছে।"
PROCESS_CANCELLED_MESSAGE = "⏹️ আপনার অনুরোধে প্রসেসটি বাতিল করা হয়েছে।"

# --- Callback Data Constants ---
PAUSE = "pause_process"
RESUME = "resume_process"
CANCEL_PROCESS = "cancel_process"


# =================================================================================
# API Token Fetcher (No changes needed here)
# =================================================================================
def fetch_token_sync(account: dict) -> dict:
    uid = account.get("uid")
    password = account.get("password")
    if not uid or not password:
        return {"uid": uid or "N/A", "error": "অসম্পূর্ণ তথ্য (UID বা Password নেই)"}
    try:
        with httpx.Client() as client:
            response = client.get(API_URL, params={"uid": uid, "password": password}, timeout=30.0)
            response.raise_for_status()
        data = response.json()
        if "token" in data:
            return {"uid": uid, "token": data["token"]}
        else:
            return {"uid": uid, "error": data.get("error", "API থেকে কোনো টোকেন পাওয়া যায়নি")}
    except httpx.HTTPStatusError as e:
        return {"uid": uid, "error": f"API Error: {e.response.status_code}"}
    except httpx.RequestError as e:
        return {"uid": uid, "error": f"নেটওয়ার্ক সমস্যা: {e}"}
    except Exception as e:
        logger.error(f"UID {uid} এর জন্য অপ্রত্যাশিত ত্রুটি: {e}")
        return {"uid": uid, "error": "একটি অপ্রত্যাশিত ত্রুটি ঘটেছে"}

# =================================================================================
# Helper Functions (No changes needed)
# =================================================================================
def generate_control_keyboard(is_paused: bool) -> InlineKeyboardMarkup:
    if is_paused:
        control_button = InlineKeyboardButton("▶️ Resume", callback_data=RESUME)
    else:
        control_button = InlineKeyboardButton("⏸️ Pause", callback_data=PAUSE)
    keyboard = [[control_button, InlineKeyboardButton("⏹️ Cancel", callback_data=CANCEL_PROCESS)]]
    return InlineKeyboardMarkup(keyboard)

def cleanup_chat_data(context: ContextTypes.DEFAULT_TYPE):
    keys_to_remove = ['pause_event', 'is_cancelled', 'status_message_id']
    for key in keys_to_remove:
        if key in context.chat_data:
            del context.chat_data[key]

# =================================================================================
# Bot Handlers (Conversation and Processing)
# =================================================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if 'pause_event' in context.chat_data:
        cleanup_chat_data(context)
    keyboard = [
        [InlineKeyboardButton("📤 ফাইল আপলোড করুন", callback_data="upload_file_prompt")],
        [
            InlineKeyboardButton("👨‍💻 ডেভেলপার", url=DEVELOPER_URL),
            InlineKeyboardButton("📢 সাপোর্ট চ্যানেল", url=SUPPORT_CHANNEL_URL),
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_html(WELCOME_MESSAGE.format(user_mention=user.mention_html()), reply_markup=reply_markup)
    return SELECTING_FILE

async def upload_file_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(text=FILE_PROMPT_MESSAGE)
    return SELECTING_FILE

async def handle_file_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    document = update.message.document
    if not document or not document.file_name.lower().endswith('.json'):
        await update.message.reply_text(INVALID_FILE_MESSAGE)
        return SELECTING_FILE
    file = await document.get_file()
    file_bytes = await file.download_as_bytearray()
    try:
        accounts = json.loads(file_bytes.decode('utf-8'))
        if not isinstance(accounts, list):
            raise ValueError("JSON ফাইলটি একটি লিস্ট (array) হতে হবে।")
        if not accounts:
            await update.message.reply_text(EMPTY_FILE_MESSAGE)
            return SELECTING_FILE
        context.user_data['accounts'] = accounts
        account_count = len(accounts)
        keyboard = [
            [InlineKeyboardButton(f"সবগুলো প্রসেস করুন ({account_count})", callback_data="process_all")],
            [
                InlineKeyboardButton("প্রথম ১০টি", callback_data="top_10"),
                InlineKeyboardButton("নির্দিষ্ট পরিমাণ", callback_data="custom_amount"),
            ],
        ]
        await update.message.reply_text(
            FILE_SUCCESS_MESSAGE.format(count=account_count),
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return CHOOSE_PROCESSING_OPTION
    except (json.JSONDecodeError, ValueError) as e:
        await update.message.reply_text(f"❌ ফাইল প্রসেস করতে সমস্যা: {e}")
        return SELECTING_FILE

async def process_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    choice = query.data
    accounts = context.user_data.get('accounts')
    if not accounts:
        await query.edit_message_text(GENERIC_ERROR_MESSAGE)
        return ConversationHandler.END
    if choice == "process_all":
        accounts_to_process = accounts
    elif choice == "top_10":
        accounts_to_process = accounts[:10]
    elif choice == "custom_amount":
        await query.edit_message_text(CUSTOM_AMOUNT_PROMPT)
        return GETTING_CUSTOM_AMOUNT
    else:
        return ConversationHandler.END
    await query.edit_message_text(PROCESSING_MESSAGE.format(count=len(accounts_to_process)))
    asyncio.create_task(process_accounts_concurrently(update.effective_chat.id, context, accounts_to_process))
    return ConversationHandler.END

async def handle_custom_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        amount = int(update.message.text)
        all_accounts = context.user_data.get('accounts', [])
        total_accounts = len(all_accounts)
        if 0 < amount <= total_accounts:
            accounts_to_process = all_accounts[:amount]
            await update.message.reply_text(PROCESSING_MESSAGE.format(count=len(accounts_to_process)))
            asyncio.create_task(process_accounts_concurrently(update.effective_chat.id, context, accounts_to_process))
            return ConversationHandler.END
        else:
            await update.message.reply_text(f"দয়া করে ১ থেকে {total_accounts} এর মধ্যে একটি সংখ্যা দিন।")
            return GETTING_CUSTOM_AMOUNT
    except ValueError:
        await update.message.reply_text(INVALID_NUMBER_MESSAGE)
        return GETTING_CUSTOM_AMOUNT

async def process_accounts_concurrently(chat_id, context, accounts_to_process):
    """সমান্তরালভাবে অ্যাকাউন্টগুলো প্রসেস করে এবং Pause/Resume/Cancel সমর্থন করে।"""
    total = len(accounts_to_process)
    start_time = time.time()
    
    pause_event = asyncio.Event()
    pause_event.set() 
    context.chat_data['pause_event'] = pause_event
    context.chat_data['is_cancelled'] = False

    initial_keyboard = generate_control_keyboard(is_paused=False)
    status_message = await context.bot.send_message(
        chat_id=chat_id, 
        text="🚀 প্রসেসিং শুরু হচ্ছে...",
        reply_markup=initial_keyboard
    )
    context.chat_data['status_message_id'] = status_message.message_id
    
    successful_tokens, error_logs = [], []
    
    # <<<< এখানে মূল পরিবর্তনটি করা হয়েছে >>>>
    # max_workers এখন ডাইনামিকভাবে সেট হবে, অর্থাৎ যতগুলো অ্যাকাউন্ট, ততগুলো ওয়ার্কার।
    # তবে যদি কোনো অ্যাকাউন্ট না থাকে (total=0), তবে ডিফল্ট 1 সেট হবে যেন কোনো ত্রুটি না হয়।
    with ThreadPoolExecutor(max_workers=total if total > 0 else 1) as executor:
        loop = asyncio.get_event_loop()
        futures = [loop.run_in_executor(executor, fetch_token_sync, acc) for acc in accounts_to_process]
        
        for i, future in enumerate(asyncio.as_completed(futures)):
            await pause_event.wait()
            if context.chat_data.get('is_cancelled', False):
                break

            result = await future
            if "token" in result:
                successful_tokens.append(result)
            else:
                error_logs.append(f"UID: {result.get('uid', 'N/A')} | Error: {result.get('error', 'Unknown')}")
            
            elapsed_time = time.time() - start_time
            progress_percent = (i + 1) / total
            progress_bar = "█" * int(progress_percent * 10) + "░" * (10 - int(progress_percent * 10))
            status_text = PROGRESS_UPDATE_TEXT.format(
                processed=i + 1, total=total, bar=progress_bar,
                percent=int(progress_percent * 100),
                elapsed=time.strftime('%M:%S', time.gmtime(elapsed_time))
            )
            try:
                current_keyboard = generate_control_keyboard(is_paused=not pause_event.is_set())
                await status_message.edit_text(status_text, reply_markup=current_keyboard)
            except BadRequest:
                pass 
    
    try:
        await status_message.delete()
    except BadRequest:
        pass

    if not context.chat_data.get('is_cancelled', False):
        end_time = time.time()
        total_time_str = time.strftime('%M:%S', time.gmtime(end_time - start_time))
        final_summary = FINAL_SUMMARY_TEXT.format(
            total=total, success_count=len(successful_tokens),
            error_count=len(error_logs), total_time=total_time_str
        )
        await context.bot.send_message(chat_id=chat_id, text=final_summary)

        if successful_tokens:
            token_file_bytes = io.BytesIO(json.dumps(successful_tokens, indent=2).encode('utf-8'))
            token_file_bytes.name = "tokens.json"
            await context.bot.send_document(chat_id=chat_id, document=token_file_bytes, caption=SUCCESSFUL_TOKENS_CAPTION)

        if error_logs:
            error_file_bytes = io.BytesIO("\n".join(error_logs).encode('utf-8'))
            error_file_bytes.name = "errors.txt"
            await context.bot.send_document(chat_id=chat_id, document=error_file_bytes, caption=ERROR_LOG_CAPTION)

    cleanup_chat_data(context)

# --- Pause/Resume/Cancel Handlers ---
async def pause_process(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if 'pause_event' in context.chat_data:
        context.chat_data['pause_event'].clear()
        keyboard = generate_control_keyboard(is_paused=True)
        try:
            await query.edit_message_reply_markup(reply_markup=keyboard)
            await query.answer(text=PROCESS_PAUSED_MESSAGE)
        except BadRequest:
            await query.answer(text="Error updating message.", show_alert=True)
    else:
        await query.answer(text="কোনো প্রসেস চলছে না।", show_alert=True)

async def resume_process(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if 'pause_event' in context.chat_data:
        context.chat_data['pause_event'].set()
        keyboard = generate_control_keyboard(is_paused=False)
        try:
            await query.edit_message_reply_markup(reply_markup=keyboard)
            await query.answer(text=PROCESS_RESUMED_MESSAGE)
        except BadRequest:
            await query.answer(text="Error updating message.", show_alert=True)
    else:
        await query.answer(text="কোনো প্রসেস চলছে না।", show_alert=True)

async def force_cancel_process(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if 'pause_event' in context.chat_data:
        context.chat_data['is_cancelled'] = True
        context.chat_data['pause_event'].set()
        try:
            await context.bot.delete_message(chat_id=query.message.chat_id, message_id=context.chat_data['status_message_id'])
        except (BadRequest, KeyError):
            pass
        await query.answer(text=PROCESS_CANCELLED_MESSAGE, show_alert=True)
        await context.bot.send_message(chat_id=query.message.chat_id, text=PROCESS_CANCELLED_MESSAGE)
    else:
        await query.answer(text="কোনো প্রসেস চলছে না।", show_alert=True)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(CANCEL_MESSAGE)
    context.user_data.clear()
    cleanup_chat_data(context)
    return ConversationHandler.END

async def handle_invalid_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("দয়া করে একটি `.json` ফাইল আপলোড করুন অথবা /cancel লিখে বাতিল করুন।")

# =================================================================================
# Main Bot Setup
# =================================================================================
def main():
    if not BOT_TOKEN:
        logger.critical("Error: BOT_TOKEN সেট করা নেই!")
        return
    application = Application.builder().token(BOT_TOKEN).build()
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start), CallbackQueryHandler(upload_file_prompt, pattern="^upload_file_prompt$")],
        states={
            SELECTING_FILE: [MessageHandler(filters.Document.ALL, handle_file_upload), MessageHandler(filters.TEXT & ~filters.COMMAND, handle_invalid_messages)],
            CHOOSE_PROCESSING_OPTION: [CallbackQueryHandler(process_choice)],
            GETTING_CUSTOM_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_custom_amount)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    application.add_handler(conv_handler)
    application.add_handler(CallbackQueryHandler(pause_process, pattern=f"^{PAUSE}$"))
    application.add_handler(CallbackQueryHandler(resume_process, pattern=f"^{RESUME}$"))
    application.add_handler(CallbackQueryHandler(force_cancel_process, pattern=f"^{CANCEL_PROCESS}$"))
    
    logger.info("✅ বট চালু হয়েছে এবং চলছে...")
    application.run_polling()

if __name__ == "__main__":
    main()