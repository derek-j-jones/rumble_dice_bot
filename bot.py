import os
import sqlite3
import logging

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.error import TelegramError


# ============================================================
# НАЛАШТУВАННЯ
# ============================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не знайдено")

if not ADMIN_CHAT_ID:
    raise RuntimeError("ADMIN_CHAT_ID не знайдено")

ADMIN_CHAT_ID = int(ADMIN_CHAT_ID)

DATABASE_FILE = "bot_data.db"


# ============================================================
# ЛОГИ
# ============================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# ============================================================
# БАЗА ДАНИХ
# ============================================================

def init_database():
    connection = sqlite3.connect(DATABASE_FILE)

    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS message_links (
            admin_message_id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL
        )
    """)

    connection.commit()
    connection.close()


def save_message_link(admin_message_id, user_id):
    connection = sqlite3.connect(DATABASE_FILE)

    cursor = connection.cursor()

    cursor.execute("""
        INSERT OR REPLACE INTO message_links
        (admin_message_id, user_id)
        VALUES (?, ?)
    """, (admin_message_id, user_id))

    connection.commit()
    connection.close()


def get_user_id(admin_message_id):
    connection = sqlite3.connect(DATABASE_FILE)

    cursor = connection.cursor()

    cursor.execute("""
        SELECT user_id
        FROM message_links
        WHERE admin_message_id = ?
    """, (admin_message_id,))

    result = cursor.fetchone()

    connection.close()

    if result:
        return result[0]

    return None


# ============================================================
# /start
# ============================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_chat.type != "private":
        return

    await update.message.reply_text(
        "Вітаємо у Таверні Гримлячі Кістки!\n\n"
        "Напишіть своє повідомлення сюди — "
        "його отримають адміністратори."
    )


# ============================================================
# /help
# ============================================================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_chat.type != "private":
        return

    await update.message.reply_text(
        "Просто напишіть повідомлення цьому боту, "
        "і воно буде передане адміністраторам."
    )


# ============================================================
# ПОВІДОМЛЕННЯ ВІД КОРИСТУВАЧА
# ============================================================

async def receive_user_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    message = update.message

    if not message:
        return

    # Приймаємо повідомлення тільки з приватних чатів
    if message.chat.type != "private":
        return

    user_id = message.from_user.id

    try:

        # Пересилаємо повідомлення в адмінський чат
        forwarded_message = await context.bot.forward_message(
            chat_id=ADMIN_CHAT_ID,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
        )

        # Запам'ятовуємо:
        #
        # ID повідомлення в адмінському чаті
        #            ↓
        # ID користувача
        #
        save_message_link(
            forwarded_message.message_id,
            user_id
        )

        logger.info(
            "Повідомлення %s від користувача %s переслано.",
            forwarded_message.message_id,
            user_id,
        )

    except TelegramError as error:

        logger.error(
            "Помилка пересилання повідомлення: %s",
            error
        )


# ============================================================
# ВІДПОВІДЬ АДМІНА
# ============================================================

async def admin_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    message = update.message

    if not message:
        return

    # Працюємо ТІЛЬКИ в нашому адмінському чаті
    if message.chat.id != ADMIN_CHAT_ID:
        return

    # Адмін повинен відповісти через Reply
    if not message.reply_to_message:
        return

    replied_message_id = message.reply_to_message.message_id

    # Шукаємо, кому належить повідомлення,
    # на яке відповів адмін
    user_id = get_user_id(replied_message_id)

    if user_id is None:

        logger.warning(
            "Не знайдено користувача для повідомлення %s",
            replied_message_id
        )

        return

    try:

        # Копіюємо повідомлення адміна користувачу.
        #
        # Важливо:
        # copy_message не показує користувача-адміна.
        # Для отримувача повідомлення прийде від БОТА.
        await message.copy(
            chat_id=user_id
        )

        logger.info(
            "Відповідь відправлено користувачу %s",
            user_id
        )

    except TelegramError as error:

        logger.error(
            "Не вдалося відправити відповідь користувачу %s: %s",
            user_id,
            error
        )


# ============================================================
# ОБРОБКА ПОМИЛОК
# ============================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):

    logger.error(
        "Помилка:",
        exc_info=context.error
    )


# ============================================================
# ЗАПУСК БОТА
# ============================================================

def main():

    # Створюємо базу даних
    init_database()

    # Створюємо бота
    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    # --------------------------------------------------------
    # КОМАНДИ
    # --------------------------------------------------------

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    # --------------------------------------------------------
    # ПОВІДОМЛЕННЯ АДМІНІВ
    # --------------------------------------------------------

    application.add_handler(
        MessageHandler(
            filters.Chat(chat_id=ADMIN_CHAT_ID)
            & ~filters.COMMAND,
            admin_reply
        )
    )

    # --------------------------------------------------------
    # ПОВІДОМЛЕННЯ КОРИСТУВАЧІВ
    # --------------------------------------------------------

    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE
            & ~filters.COMMAND,
            receive_user_message
        )
    )

    # Обробник помилок
    application.add_error_handler(error_handler)

    logger.info("================================")
    logger.info("БОТ ЗАПУЩЕНИЙ")
    logger.info("================================")

    # Запускаємо бота
    application.run_polling()


# ============================================================
# START
# ============================================================

if __name__ == "__main__":
    main()