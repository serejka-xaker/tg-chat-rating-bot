from config import TOKEN, OWNER_ID, CHAT_ID
import asyncio
import logging
from aiogram import Bot, Dispatcher, types, Router, F
from aiogram.filters.command import Command
from aiogram.enums import ChatMemberStatus
import aiosqlite
from aiogram.exceptions import TelegramMigrateToChat
from aiogram.filters import Command, CommandObject
from aiogram.types import BotCommand, BotCommandScopeDefault, BotCommandScopeChat,BotCommandScopeAllPrivateChats,BotCommandScopeAllGroupChats
from aiogram.types import (
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    InlineKeyboardButton,
    CallbackQuery,
    MessageReactionUpdated
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import re
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.state import State, StatesGroup
from datetime import datetime
from babel.dates import format_date
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext


DB_NAME = 'users.db'
DB_NAME_MESSAGES = 'messages.db'
DB_GOOD_WORDS = 'good_words.db'
DB_BAD_WORDS = 'bad_words.db'



async def initialize_db():
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                rating INTEGER DEFAULT 0
            )
        ''')
        await db.commit()


async def add_user(telegram_id):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute('SELECT * FROM users WHERE telegram_id = ?', (telegram_id,)) as cursor:
            if not await cursor.fetchone():
                await db.execute('INSERT INTO users (telegram_id, rating) VALUES (?, ?)', (telegram_id, 0))  # Начальный рейтинг 0
        await db.commit()


async def get_user_rating(telegram_id):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute('SELECT rating FROM users WHERE telegram_id = ?', (telegram_id,)) as cursor:
            rating = await cursor.fetchone()
            return rating[0] if rating else 0


async def update_user_rating_inc(telegram_id, increment):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute('SELECT * FROM users WHERE telegram_id = ?', (telegram_id,)) as cursor:
            if await cursor.fetchone():
                await db.execute('UPDATE users SET rating = rating + ? WHERE telegram_id = ?', (increment, telegram_id))
            else:
                await db.execute('INSERT INTO users (telegram_id, rating) VALUES (?, ?)', (telegram_id, 0))
        await db.commit()


async def get_all_users_ratings():
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute('SELECT telegram_id, rating FROM users ORDER BY rating DESC') as cursor:
            users = await cursor.fetchall()
            return users



async def update_user_rating(telegram_id: int, new_rating: int):
    """Изменяет рейтинг пользователя в базе данных."""
    async with aiosqlite.connect(DB_NAME) as db:
        try:
            async with db.execute("UPDATE users SET rating = ? WHERE telegram_id = ?", (new_rating, telegram_id)) as cursor:
                rows_affected = cursor.rowcount

                if rows_affected > 0:
                    return True, ""
                else:
                    error_message = f"Ошибка: Пользователь с telegram_id '{telegram_id}' не найден."
                    logging.error(error_message)
                    return False, error_message

        except aiosqlite.IntegrityError as e:
            error_message = f"Ошибка целостности данных: {e}."
            logging.error(error_message, exc_info=True)
            return False, error_message
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}."
            logging.error(error_message, exc_info=True)
            return False, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при обновлении рейтинга: {str(e)}."
            logging.error(error_message, exc_info=True)
            return False, error_message



async def delete_user(telegram_id: int):
    """Удаляет пользователя из базы данных по telegram_id."""
    async with aiosqlite.connect(DB_NAME) as db:
        try:
            async with db.execute("DELETE FROM users WHERE telegram_id = ?", (telegram_id,)) as cursor:
                rows_affected = cursor.rowcount

                if rows_affected > 0:
                    return True, ""
                else:
                    error_message = f"Ошибка: Пользователь с telegram_id '{telegram_id}' не найден."
                    logging.error(error_message)
                    return False, error_message

        except aiosqlite.IntegrityError as e:
            error_message = f"Ошибка целостности данных при удалении пользователя: {e}. "
            logging.error(error_message, exc_info=True)
            return False, error_message
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных при удалении пользователя: {str(e)}. "
            logging.error(error_message, exc_info=True)
            return False, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при удалении пользователя: {str(e)}."
            logging.error(error_message, exc_info=True)
            return False, error_message


async def clear_users_db():
    users = await get_all_users_ratings()
    for user in users:
        telegram_id = user[0]
        try:
            chat_member = await bot.get_chat_member(CHAT_ID, telegram_id)
            if chat_member.status != ChatMemberStatus.MEMBER: 
                await delete_user(telegram_id)
        except TelegramBadRequest:
            await delete_user(telegram_id)








async def initialize_db_messages():
    try:
        async with aiosqlite.connect(DB_NAME_MESSAGES) as db:
            await db.execute('''
                CREATE TABLE IF NOT EXISTS messages (
                    message_id INTEGER PRIMARY KEY,
                    telegram_id INTEGER,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            await db.commit()
    except Exception as e:
        logging.error(f"Ошибка при инициализации БД сообщений: {e}")


async def clear_old_messages():
    async with aiosqlite.connect(DB_NAME_MESSAGES) as db:
        await db.execute('DELETE FROM messages WHERE created_at < DATETIME("now", "-1 month")')
        await db.commit()


async def get_telegram_id_by_message_id(message_id):
    async with aiosqlite.connect(DB_NAME_MESSAGES) as db:
        async with db.execute('SELECT telegram_id FROM messages WHERE message_id = ?', (message_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                return row[0]  # Возвращает telegram_id
            return None  


async def add_message(message_id, telegram_id):
    async with aiosqlite.connect(DB_NAME_MESSAGES) as db:
        await db.execute('INSERT INTO messages (message_id, telegram_id, created_at) VALUES (?, ?, CURRENT_TIMESTAMP)', (message_id, telegram_id))
        await db.commit()






async def create_bad_words_db():
    """Создает базу данных с таблицей для плохих слов."""
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS bad_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE NOT NULL
            )
        ''')
        await db.commit()



async def add_bad_word(word: str) -> bool:
    """Добавляет новое плохое слово в базу данных.

    Возвращает True, если слово успешно добавлено, и False в противном случае.
    """
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        try:
            await db.execute("INSERT INTO bad_words (word) VALUES (?)", (word,))
            await db.commit()
            return True,""
        except aiosqlite.IntegrityError:  # Обработка ошибки уникальности
            error_message = f"Ошибка: Слово '{word}' уже существует в базе данных плохих слов."
            logging.error(error_message)
            return False,error_message
        except Exception as e:  # Обработка других исключений
            error_message = f"Ошибка при добавлении слова '{word}': {e} в базу данных плохих слов"
            logging.error(error_message)
            return False,error_message


async def update_bad_word(old_word: str, new_word: str):
    """Изменяет слово в базе данных.

    Возвращает True, если слово успешно изменено, и False в противном случае.
    """
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        try:
            cursor = await db.execute("UPDATE bad_words SET word = ? WHERE word = ?", (new_word, old_word))
            rows_affected = cursor.rowcount
            
            if rows_affected > 0:
                await db.commit()
                return True, ""  # Успех, без сообщения об ошибке
            else:
                error_message = f"Ошибка: Слово '{old_word}' не найдено в базе данных."
                logging.error(error_message)
                return False, error_message

        except aiosqlite.IntegrityError:
            error_message = f"Ошибка: Слово '{new_word}' уже существует в базе данных."
            logging.error(error_message)
            return False, error_message
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            return False, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при обновлении слова '{old_word}': {str(e)}"
            logging.error(error_message)
            return False, error_message

        

async def delete_bad_word(word: str):
    """Удаляет слово из базы данных.

    Возвращает True, если слово успешно удалено, и False вместе с сообщением об ошибке в противном случае.
    """
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        try:
            cursor = await db.execute("DELETE FROM bad_words WHERE word = ?", (word,))
            rows_affected = cursor.rowcount
            
            if rows_affected > 0:
                await db.commit()
                return True, ""  # Успех, без сообщения об ошибке
            else:
                error_message = f"Ошибка: Слово '{word}' не найдено в базе данных."
                logging.error(error_message)
                return False, error_message

        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            return False, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при удалении слова '{word}': {str(e)}"
            logging.error(error_message)
            return False, error_message


async def get_all_bad_words():
    """Получает все плохие слова из базы данных.

    Возвращает список слов, если операция успешна, и пустой список в случае ошибки,
    а также сообщение об ошибке.
    """
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        try:
            cursor = await db.execute("SELECT word FROM bad_words")
            words = await cursor.fetchall()

            # Преобразование списка кортежей в список строк
            return [word[0] for word in words], ""
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            words = get_default_bad_words()
            return words, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при получении слов: {str(e)}"
            logging.error(error_message)
            words = get_default_bad_words()
            return words, error_message


def get_default_bad_words():
    with open('bad_words.txt', 'r', encoding='utf-8') as file:
        words = file.readlines()
    stop_words = [word.strip().lower() for word in words]
    return stop_words






async def create_good_words_db():
    """Создает базу данных с таблицей для хороших слов."""
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS good_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE NOT NULL
            )
        ''')
        await db.commit()


async def add_good_word(word: str) -> bool:
    """Добавляет новое плохое слово в базу данных.

    Возвращает True, если слово успешно добавлено, и False в противном случае.
    """
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        try:
            await db.execute("INSERT INTO good_words (word) VALUES (?)", (word,))
            await db.commit()
            return True,""
        except aiosqlite.IntegrityError:  # Обработка ошибки уникальности
            error_message = f"Ошибка: Слово '{word}' уже существует в базе данных хороших слов."
            logging.error(error_message)
            return False,error_message
        except Exception as e:  # Обработка других исключений
            error_message = f"Ошибка при добавлении слова '{word}': {e} в базу данных хороших слов"
            logging.error(error_message)
            return False,error_message


async def update_good_word(old_word: str, new_word: str):
    """Изменяет слово в базе данных.

    Возвращает True, если слово успешно изменено, и False в противном случае.
    """
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        try:
            cursor = await db.execute("UPDATE good_words SET word = ? WHERE word = ?", (new_word, old_word))
            rows_affected = cursor.rowcount
            
            if rows_affected > 0:
                await db.commit()
                return True, ""  # Успех, без сообщения об ошибке
            else:
                error_message = f"Ошибка: Слово '{old_word}' не найдено в базе данных."
                logging.error(error_message)
                return False, error_message

        except aiosqlite.IntegrityError:
            error_message = f"Ошибка: Слово '{new_word}' уже существует в базе данных."
            logging.error(error_message)
            return False, error_message
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            return False, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при обновлении слова '{old_word}': {str(e)}"
            logging.error(error_message)
            return False, error_message

        

async def delete_good_word(word: str):
    """Удаляет слово из базы данных.

    Возвращает True, если слово успешно удалено, и False вместе с сообщением об ошибке в противном случае.
    """
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        try:
            cursor = await db.execute("DELETE FROM good_words WHERE word = ?", (word,))
            rows_affected = cursor.rowcount
            
            if rows_affected > 0:
                await db.commit()
                return True, ""  # Успех, без сообщения об ошибке
            else:
                error_message = f"Ошибка: Слово '{word}' не найдено в базе данных."
                logging.error(error_message)
                return False, error_message

        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            return False, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при удалении слова '{word}': {str(e)}"
            logging.error(error_message)
            return False, error_message


async def get_all_good_words():
    """Получает все плохие слова из базы данных.

    Возвращает список слов, если операция успешна, и пустой список в случае ошибки,
    а также сообщение об ошибке.
    """
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        try:
            cursor = await db.execute("SELECT word FROM good_words")
            words = await cursor.fetchall()

            # Преобразование списка кортежей в список строк
            return [word[0] for word in words], ""
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            words = get_default_good_words()
            return words, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при получении слов: {str(e)}"
            logging.error(error_message)
            return False, error_message


def get_default_good_words():
    with open('good_words.txt', 'r', encoding='utf-8') as file:
        words = file.readlines()
    good_words = [word.strip().lower() for word in words]
    return good_words



router = Router()



async def main():
    global router,bot,dp
    logging.basicConfig(level=logging.INFO, filename="bot_log.log",filemode="w",format="%(asctime)s %(levelname)s %(message)s")
    bot = Bot(token=TOKEN) 
    dp = Dispatcher()
    dp.include_router(router)
    await initialize_db()
    await initialize_db_messages()
    await init_lists()
    await create_good_words_db()
    await create_bad_words_db()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(clear_old_messages, CronTrigger(day=1, hour=0, minute=0),misfire_grace_time=600)
    scheduler.add_job(every_day_rating_message, CronTrigger(hour=20, minute=0),misfire_grace_time=600)
    scheduler.start()
    await set_commands()
    await dp.start_polling(bot,polling_timeout=30)
    



async def init_lists():
    global stop_words,good_words,up_emojis,down_emojis
    # with open('bad_words.txt', 'r', encoding='utf-8') as file:
    #     words = file.readlines()
    # stop_words = [word.strip().lower() for word in words]

    stop_words,error_msg_stop = await get_all_bad_words()
    good_words,error_msg_good = await get_all_good_words()

    # with open('good_words.txt', 'r', encoding='utf-8') as file:
    #     words = file.readlines()
    # good_words = [word.strip().lower() for word in words]
    
    up_emojis = ['❤', '🔥', '👌', '🥰', '🙏', '👍', '🤣', '👏', '😁', 
    '🤔', '🎉', '🤩', '🕊',  '😍', '🍌', '💯', 
    '🍓', '🍾', '💋', '😈', '😇', '🤝', '✍', '🤗', 
    '🫡', '🎅', '🎄', '☃', '💅', '🤪', '🦄', '😎', 
    '👾', '🤷‍♂️', '🤷','💘','👨‍💻', '👀', '🎃', '🙉',
    '🗿', '❤‍🔥','🙈', '👻', '🤓','🤯','⚡','🐳','🌚',
    '🌭','🏆','🆒','😘','💊','🙊','🤷‍♂']
    down_emojis = ['💩', '😱', '🤬', '😢', '🤮', '😴', '😨', '😡',  
    '😭', '🥴', '🤡️','💔','🥱', '👎', '🤨','😐','🖕']


async def set_commands():
    commands_chat = [BotCommand(command='users', description='Вывести рейтинг всех пользователей'),
                BotCommand(command='up', description='Повысить рейтинг пользователя'),
                BotCommand(command='down', description='Понизить рейтинг пользователя'),
                BotCommand(command='ban', description='Забанить пользователя в чате'),
                BotCommand(command='delete', description='Удалить сообщение в чате')]
    
    commands = [BotCommand(command='start', description='Запуск бота'),
                BotCommand(command='get_bads', description='Вывести стоп-слова'),
                BotCommand(command='add_bad', description='Добавить стоп-слово'),
                BotCommand(command='edit_bad', description='Изменить стоп-слово'),
                BotCommand(command='delete_bad', description='Удалить стоп-слово'),
                BotCommand(command='get_goods', description='Вывести стоп-слова'),
                BotCommand(command='add_good', description='Добавить слово благодарности'),
                BotCommand(command='edit_good', description='Изменить слово благодарности'),
                BotCommand(command='delete_good', description='Удалить слово благодарности'),
                BotCommand(command='get_users', description='Вывести рейтинг пользователей'),
                BotCommand(command='edit_user', description='Изменить рейтинг пользователя'),
                BotCommand(command='delete_user', description='Удалить пользователя'),]


    # await bot.set_my_commands(commands_chat, BotCommandScopeDefault())
    try:
        await bot.set_my_commands(commands_chat, BotCommandScopeAllGroupChats())
    except Exception as ex:
        logging.error(f"Ошибка при установке команд для личных сообщений: {ex}")
    try:
        await bot.set_my_commands(commands, BotCommandScopeAllPrivateChats())
    except Exception as ex:
        logging.error(f"Ошибка при установке команд для всех групповых чатов: {ex}")
    try:
        await bot.set_my_commands(commands_chat, BotCommandScopeChat(chat_id=CHAT_ID))
    except Exception as ex:
        logging.error(f"Ошибка при установке команд для группы: {ex}")
    

async def check_admin(user_id):
    admins_id = await get_admin_ids(CHAT_ID)
    if user_id in admins_id:
        return True
    else:
        return False
    

async def get_admin_ids(chat_id):
    global CHAT_ID
    try:
        admins = await bot.get_chat_administrators(chat_id)
        return [admin.user.id for admin in admins]
    except TelegramMigrateToChat as e:
        new_chat_id = e.migrate_to_chat_id
        CHAT_ID = new_chat_id
        admins = await bot.get_chat_administrators(new_chat_id)
        return [admin.user.id for admin in admins]


async def is_admin(user_id, chat_id):
    ADMIN_ROLES = [ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR]
    try:
        chat_member = await bot.get_chat_member(chat_id, user_id)
    except TelegramBadRequest:
        logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
    if chat_member.status in ADMIN_ROLES:
        return True
    return False


async def is_group_chat(chat_type):
    GROUPS = ['supergroup','group']
    if chat_type in GROUPS:
        return True
    return False

def extract_words(text):
    words = re.findall(r'\b\w+\b', text.lower())
    return words

async def get_emoji(number):
    match number:
        case 1:
            return '🥇'
        case 2:
            return '🥈'
        case 3:
            return '🥉'
        case _:
            return '⚡️'






# Хэндлер на команду /start
@router.message(Command("start"))
async def cmd_start(message: types.Message):
    if message.chat.type == 'private':
        user_id = message.from_user.id
        # Внутри cmd_start можно использовать переданный user_id
        is_admin = await check_admin(user_id)
        if not message.from_user.full_name:
            user_full_name = ''
        else:
            user_full_name = message.from_user.full_name
        if not is_admin:
            await message.answer(f"Здравствуйте, {user_full_name} я чат-бот HR Ирены Ивановой!")
            await message.answer("👑")
        else:
            builder = InlineKeyboardBuilder()
            builder.add(InlineKeyboardButton(
            text="📊 Редактировать рейтинг пользователей",
            callback_data="edit_rating"))
            
            builder.row(
            InlineKeyboardButton(
            text="🚫 Редактировать стоп-слова",
            callback_data="edit_stopwords"))

            builder.row(
            InlineKeyboardButton(
            text="🙏 Редактировать слова благодарности",
            callback_data="edit_goodwords"))
            
            await message.answer(
            f"Здравствуйте, администратор {user_full_name}!",
            reply_markup=builder.as_markup())



@router.callback_query(F.data == "back_to_start")
async def back_to_start(callback: CallbackQuery):
    # Удаляем текущее сообщение с кнопкой
    await callback.message.delete()

    # Получаем информацию о пользователе
    user_id = callback.from_user.id
    user_full_name = callback.from_user.full_name or 'Гость'

    is_admin = await check_admin(user_id)

    if not is_admin:
        await callback.message.answer(f"Здравствуйте, {user_full_name}, я чат-бот HR Ирены Ивановой!")
        await callback.message.answer("👑")
    else:
        builder = InlineKeyboardBuilder()
        builder.add(InlineKeyboardButton(
            text="📊 Редактировать рейтинг пользователей",
            callback_data="edit_rating"))
        
        builder.row(InlineKeyboardButton(
            text="🚫 Редактировать стоп-слова",
            callback_data="edit_stopwords"))

        builder.row(InlineKeyboardButton(
            text="🙏 Редактировать слова благодарности",
            callback_data="edit_goodwords"))

        await callback.message.answer(
            f"Здравствуйте, администратор {user_full_name}!",
            reply_markup=builder.as_markup())


@router.callback_query(F.data == "edit_goodwords")
async def edit_goodwords_callback(callback: CallbackQuery):
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="back_to_start"))  # Кнопка назад

        await callback.message.answer('Для редактирования слов благодарности доступны следующие команды:\n/get_goods - Вывести слова благодарности\n/add_good <слово> - Добавить слово благодарности\n/edit_good <старое слово> <новое слово> - Изменить слово благодарности\n/delete_good <слово> - Удалить слово благодарности', reply_markup=builder.as_markup())
        await callback.message.delete()            

         
@router.callback_query(F.data == "edit_rating")
async def edit_rating_callback(callback: CallbackQuery):
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="back_to_start"))  # Кнопка назад

        await callback.message.answer('Для редактирования рейтинга доступны следующие команды:\n/get_users - Вывести рейтинг пользователей\n/edit_user <телеграм id> <новый рейтинг> - Изменить рейтинг пользователя\n/delete_user <телеграмм id> - Удалить пользователя', reply_markup=builder.as_markup())
        await callback.message.delete()
    


@router.callback_query(F.data == "edit_stopwords")
async def edit_stopwords_callback(callback: CallbackQuery):
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="back_to_start"))  # Кнопка назад

        await callback.message.answer('Для редактирования стоп-слов доступны следующие команды:\n/get_bads - Вывести стоп-слова\n/add_bad <слово> - Добавить стоп-слово\n/edit_bad <старое слово> <новое слово> - Изменить стоп-слово\n/delete_bad <слово> - Удалить стоп-слово', reply_markup=builder.as_markup())
        await callback.message.delete()




@router.message(Command("get_bads"))
async def message_get_bads(message: types.Message):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if is_admin:
        await show_bad_words(message, page=1)  # Начинаем с первой страницы


async def show_bad_words(message: types.Message, page: int = 1, per_page: int = 10):
    bads, total_count, error_message = await get_bad_words_page(page, per_page)

    if error_message:
        await message.answer(error_message)
        return

    if not bads:
        await message.answer("Стоп-слова отсутствуют в базе данных")
        return

    bads_str = "<b>Список стоп-слов (страница {} из {}):</b>\n".format(page, (total_count + per_page - 1) // per_page)
    for bad in bads:
        bads_str += f'• {bad}\n'

    builder = InlineKeyboardBuilder()
    if page > 1:
        builder.button(text="<< Назад", callback_data=f"bads_page_{page - 1}")
    if page * per_page < total_count:
        builder.button(text="Вперед >>", callback_data=f"bads_page_{page + 1}")

    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_stopwords"))

    sent_message = await message.answer(bads_str, reply_markup=builder.as_markup(), parse_mode='HTML')
    return sent_message


async def get_bad_words_page(page: int, per_page: int):
    offset = (page - 1) * per_page
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        try:
            cursor = await db.execute("SELECT COUNT(*) FROM bad_words")
            total_count = (await cursor.fetchone())[0]
            cursor = await db.execute("SELECT word FROM bad_words LIMIT ? OFFSET ?", (per_page, offset))
            words = await cursor.fetchall()
            return [word[0] for word in words], total_count, ""
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            return [], 0, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при получении слов: {str(e)}"
            logging.error(error_message)
            return [], 0, error_message


@router.callback_query(lambda c: c.data.startswith("bads_page_"))
async def callback_bads_page(callback_query: types.CallbackQuery):
    page = int(callback_query.data.split("_")[-1])
    chat_id = callback_query.message.chat.id

    # Получаем стоп-слова для текущей страницы
    bads, total_count, error_message = await get_bad_words_page(page, 10)  # per_page = 10

    if error_message:
        await callback_query.message.answer(error_message)
        return

    if not bads:
        await callback_query.message.answer("Стоп-слова отсутствуют в базе данных")
        return

    bads_str = "<b>Список стоп-слов (страница {} из {}):</b>\n".format(page, (total_count + 9) // 10)
    for bad in bads:
        bads_str += f'• {bad}\n'

    builder = InlineKeyboardBuilder()
    if page > 1:
        builder.button(text="<< Назад", callback_data=f"bads_page_{page - 1}")
    if page * 10 < total_count:
        builder.button(text="Вперед >>", callback_data=f"bads_page_{page + 1}")

    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_stopwords"))

    try:
        await bot.edit_message_text(
            text=bads_str,
            chat_id=chat_id,
            message_id=callback_query.message.message_id,  # Редактируем текущее сообщение
            reply_markup=builder.as_markup(),
            parse_mode='HTML'
        )
    except Exception as e:
        logging.error(f"Ошибка редактирования сообщения: {e}")
        await callback_query.message.answer(f"Ошибка: Не удалось обновить сообщение. {e}")  # Сообщаем пользователю об ошибке

    await callback_query.answer()





@router.message(Command("add_bad"))
async def message_add_bad(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    global stop_words
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_stopwords"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /add_bad <слово>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    words = command.args.split(" ")

    if len(words) == 1:
        word = words[0].lower()
    else:
        await message.answer(
        "Ошибка: неправильный формат команды. Пример:\n"
        "/add_bad <слово>")
        return

    success, error_message = await add_bad_word(word)
    if success:
        await message.answer(f"Стоп-слово <b>{word}</b> успешно добавлено!", reply_markup=builder.as_markup(), parse_mode='HTML') 
    else:
        await message.answer(f'Ошибка добавления слова: {error_message}')
    stop_words,error_message_bad = await get_all_bad_words()
    if error_message_bad:
        message.answer(f'Ошибка получения стоп-слов: {error_message_bad}')




    


@router.message(Command("edit_bad"))
async def message_edit_bad(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    global stop_words
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_stopwords"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /edit_bad <старое слово> <новое слово>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    try:
        old_word, new_word = command.args.split(" ", maxsplit=1)
        old_word = old_word.lower()
        new_word = new_word.lower()
    # Если получилось меньше двух частей, вылетит ValueError
    except ValueError:
        await message.answer(
            "Ошибка: неправильный формат команды. \nПример /edit_bad <старое слово> <новое слово>"
        )
        return
    
    success, error_message = await update_bad_word(old_word,new_word)
    if success:
        await message.answer(f"Слово <b>{old_word}</b> успешно заменено на <b>{new_word}</b>!", reply_markup=builder.as_markup(), parse_mode='HTML')
    else:
        await message.answer(f'Ошибка замены стоп-слова: {error_message}')
    stop_words,error_message_bad = await get_all_bad_words()
    if error_message_bad:
        message.answer(f'Ошибка получения стоп-слов: {error_message_bad}')




@router.message(Command("delete_bad"))
async def message_delete_bad(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    global stop_words
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_stopwords"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /delete_bad <слово>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    words = command.args.split(" ")

    if len(words) == 1:
        word = words[0].lower()
    else:
        await message.answer(
        "Ошибка: неправильный формат команды. Пример:\n"
        "/delete_bad <слово>")
        return
    
    success, error_message = await delete_bad_word(word)
    if success:
        await message.answer(f"Стоп-слово <b>{word}</b> успешно удалено!", reply_markup=builder.as_markup(), parse_mode='HTML')
    else:
        await message.answer(f'Ошибка удаления слова: {error_message}')
    stop_words,error_message_bad = await get_all_bad_words()
    if error_message_bad:
        message.answer(f'Ошибка получения стоп-слов: {error_message_bad}')








@router.message(Command("get_goods"))
async def message_get_goods(message: types.Message):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    await show_good_words(message, page=1)  # Начинаем с первой страницы


async def show_good_words(message: types.Message, page: int = 1, per_page: int = 10):
    goods, total_count, error_message = await get_good_words_page(page, per_page)

    if error_message:
        await message.answer(error_message)
        return

    if not goods:
        await message.answer("Слова благодарности отсутствуют в базе данных")
        return

    goods_str = "<b>Список слов благодарности (страница {} из {}):</b>\n".format(page, (total_count + per_page - 1) // per_page)
    for good in goods:
        goods_str += f'• {good}\n'

    builder = InlineKeyboardBuilder()
    if page > 1:
        builder.button(text="<< Назад", callback_data=f"goods_page_{page - 1}")
    if page * per_page < total_count:
        builder.button(text="Вперед >>", callback_data=f"goods_page_{page + 1}")

    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_goodwords"))

    sent_message = await message.answer(goods_str, reply_markup=builder.as_markup(), parse_mode='HTML')
    return sent_message


async def get_good_words_page(page: int, per_page: int):
    offset = (page - 1) * per_page
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        try:
            cursor = await db.execute("SELECT COUNT(*) FROM good_words")
            total_count = (await cursor.fetchone())[0]
            cursor = await db.execute("SELECT word FROM good_words LIMIT ? OFFSET ?", (per_page, offset))
            words = await cursor.fetchall()
            return [word[0] for word in words], total_count, ""
        except aiosqlite.OperationalError as e:
            error_message = f"Ошибка операционной базы данных: {str(e)}"
            logging.error(error_message)
            return [], 0, error_message
        except Exception as e:
            error_message = f"Неизвестная ошибка при получении слов: {str(e)}"
            logging.error(error_message)
            return [], 0, error_message


@router.callback_query(lambda c: c.data.startswith("goods_page_"))
async def callback_goods_page(callback_query: types.CallbackQuery):
    page = int(callback_query.data.split("_")[-1])
    chat_id = callback_query.message.chat.id

    # Получаем стоп-слова для текущей страницы
    goods, total_count, error_message = await get_good_words_page(page, 10)  # per_page = 10

    if error_message:
        await callback_query.message.answer(error_message)
        return

    if not goods:
        await callback_query.message.answer("Стоп-слова отсутствуют в базе данных")
        return

    goods_str = "<b>Список слов благодарности (страница {} из {}):</b>\n".format(page, (total_count + 9) // 10)
    for good in goods:
        goods_str += f'• {good}\n'

    builder = InlineKeyboardBuilder()
    if page > 1:
        builder.button(text="<< Назад", callback_data=f"goods_page_{page - 1}")
    if page * 10 < total_count:
        builder.button(text="Вперед >>", callback_data=f"goods_page_{page + 1}")

    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_goodwords"))

    try:
        await bot.edit_message_text(
            text=goods_str,
            chat_id=chat_id,
            message_id=callback_query.message.message_id,  # Редактируем текущее сообщение
            reply_markup=builder.as_markup(),
            parse_mode='HTML'
        )
    except Exception as e:
        logging.error(f"Ошибка редактирования сообщения: {e}")
        await callback_query.message.answer(f"Ошибка: Не удалось обновить сообщение. {e}")  # Сообщаем пользователю об ошибке

    await callback_query.answer()

    


@router.message(Command("add_good"))
async def message_add_good(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    global good_words 
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_goodwords"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /add_good <слово>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    words = command.args.split(" ")

    if len(words) == 1:
        word = words[0].lower()
    else:
        await message.answer(
        "Ошибка: неправильный формат команды. Пример:\n"
        "/add_good <слово>")
        return
    
    success, error_message = await add_good_word(word)
    if success:
        await message.answer(f"Слово благодарности <b>{word}</b> успешно добавлено!", reply_markup=builder.as_markup(),parse_mode='HTML')
    else:
        await message.answer(f'Ошибка добавления слова благодарности: {error_message}')
    good_words,error_message_good = await get_all_good_words()
    if error_message_good:
        message.answer(f'Ошибка получения слов благодарности: {error_message_good}')

    print(good_words)





@router.message(Command("edit_good"))
async def message_edit_good(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    global good_words
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_goodwords"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /edit_good <старое слово> <новое слово>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    try:
        old_word, new_word = command.args.split(" ", maxsplit=1)
        old_word = old_word.lower()
        new_word = new_word.lower()
    # Если получилось меньше двух частей, вылетит ValueError
    except ValueError:
        await message.answer(
            "Ошибка: неправильный формат команды. \nПример /edit_good <старое слово> <новое слово>"
        )
        return
    
    success, error_message = await update_good_word(old_word,new_word)
    if success:
        await message.answer(f"Слово <b>{old_word}</b> успешно заменено на <b>{new_word}</b>!", reply_markup=builder.as_markup(),parse_mode='HTML')
    else:
        await message.answer(f'Ошибка замены слова благодарности: {error_message}')
    good_words,error_message_good = await get_all_good_words()
    if error_message_good:
        message.answer(f'Ошибка получения слов благодарности: {error_message_good}')



@router.message(Command("delete_good"))
async def message_delete_good(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    global good_words
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_goodwords"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /delete_good <слово>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    words = command.args.split(" ")

    if len(words) == 1:
        word = words[0].lower()
    else:
        await message.answer(
        "Ошибка: неправильный формат команды. Пример:\n"
        "/delete_good <слово>")
        return
    
    success, error_message = await delete_good_word(word)
    if success:
        await message.answer(f"Слово благодарности <b>{word}</b> успешно удалено!", reply_markup=builder.as_markup(),parse_mode='HTML')
    else:
        await message.answer(f'Ошибка удаления слова благодарности: {error_message}')
    good_words,error_message_good = await get_all_good_words()
    if error_message_good:
        message.answer(f'Ошибка получения слов благодарности: {error_message_good}')





@router.message(Command("get_users"))
async def message_get_users_ratings(message: types.Message):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    await clear_users_db()  # Очищаем базу перед выводом
    await show_users_ratings(message, page=1)

async def show_users_ratings(message: types.Message, page: int = 1, per_page: int = 20):
    users, total_count, error_message = await get_users_ratings_page(page, per_page)
    
    if error_message:
        await message.answer(error_message)
        return

    if not users:
        await message.answer("🔴 Нет пользователей в базе данных.")
        return

    ratings_list = [f"✨✨ <b>Рейтинг пользователей (страница {page} из {(total_count + per_page - 1) // per_page}):</b> ✨✨\n"]
    index = (page - 1) * per_page + 1
    for user in users:
        user_id, rating = user
        
        try:
            chat_member = await bot.get_chat_member(CHAT_ID, user_id)
        except TelegramBadRequest:
            logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
            continue
        
        if chat_member.status == ChatMemberStatus.MEMBER:
            username = chat_member.user.username
            full_name = chat_member.user.full_name
            username_str = f"@{username}" if username else ""
            
            if index in [1, 2, 3]:
                emoji = await get_emoji(index)
                ratings_list.append(f"{emoji} — <code><b>{user_id}</b></code> — <b>{full_name}</b> {username_str} — <b>{rating}</b>\n")
            else:
                ratings_list.append(f"#{index} — <code><b>{user_id}</b></code> — <b>{full_name}</b> {username_str} — <b>{rating}</b>\n")
                
            index += 1
            
    builder = InlineKeyboardBuilder()
    if page > 1:
        builder.button(text="<< Назад", callback_data=f"users_page_{page - 1}")
    if page * per_page < total_count:
        builder.button(text="Вперед >>", callback_data=f"users_page_{page + 1}")
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_rating"))
    await message.answer("".join(ratings_list), reply_markup=builder.as_markup(), parse_mode='HTML')


async def get_users_ratings_page(page: int, per_page: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await clear_users_db()
        cursor = await db.execute("SELECT COUNT(*) FROM users")
        total_count = (await cursor.fetchone())[0]
        
        offset = (page - 1) * per_page
        cursor = await db.execute("SELECT telegram_id, rating FROM users ORDER BY rating DESC LIMIT ? OFFSET ?", (per_page, offset))
        users = await cursor.fetchall()
        
        return users, total_count, ""


@router.callback_query(lambda c: c.data.startswith("users_page_"))
async def callback_users_page(callback_query: types.CallbackQuery):
    page = int(callback_query.data.split("_")[-1])
    chat_id = callback_query.message.chat.id

    users, total_count, error_message = await get_users_ratings_page(page, 20)

    if error_message:
        await callback_query.message.answer(error_message)
        return

    if not users:
        await callback_query.message.answer("🔴 Нет пользователей в базе данных.")
        return

    ratings_list = [f"✨✨ <b>Рейтинг пользователей (страница {page} из {(total_count + 19) // 20}):</b> ✨✨\n"]
    index = (page - 1) * 20 + 1
    for user in users:
        user_id, rating = user
        
        try:
            chat_member = await bot.get_chat_member(CHAT_ID, user_id)
        except TelegramBadRequest:
            logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
            continue
        
        if chat_member.status == ChatMemberStatus.MEMBER:
            username = chat_member.user.username
            full_name = chat_member.user.full_name
            username_str = f"@{username}" if username else ""
            
            if index in [1, 2, 3]:
                emoji = await get_emoji(index)
                ratings_list.append(f"{emoji} — <code><b>{user_id}</b></code> — <b>{full_name}</b> {username_str} — <b>{rating}</b>\n")
            else:
                ratings_list.append(f"#{index} — <code><b>{user_id}</b></code> — <b>{full_name}</b> {username_str} — <b>{rating}</b>\n")
                
            index += 1

    builder = InlineKeyboardBuilder()
    if page > 1:
        builder.button(text="<< Назад", callback_data=f"users_page_{page - 1}")
    if page * 20 < total_count:
        builder.button(text="Вперед >>", callback_data=f"users_page_{page + 1}")
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_rating"))
    try:
        await bot.edit_message_text(
            text="".join(ratings_list),
            chat_id=chat_id,
            message_id=callback_query.message.message_id,
            reply_markup=builder.as_markup(),
            parse_mode='HTML'
        )
    except Exception as e:
        logging.error(f"Ошибка редактирования сообщения: {e}")
        await callback_query.message.answer(f"Ошибка: Не удалось обновить сообщение. {e}")

    await callback_query.answer()



@router.message(Command("edit_user"))
async def message_edit_user(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_rating"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /edit_user <телеграм id> <новый рейтинг>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    try:
        telegram_id, new_rating = command.args.split(" ", maxsplit=1)
    # Если получилось меньше двух частей, вылетит ValueError
    except ValueError:
        await message.answer(
            "Ошибка: неправильный формат команды. \nПример /edit_user <телеграм id> <новый рейтинг>"
        )
        return
    
    success, error_message = await update_user_rating(telegram_id,int(new_rating))
    if success:
        await message.answer(f"Рейтинг пользователя с телеграмм id <b>{telegram_id}</b> успешно заменён на <b>{new_rating}</b>!", reply_markup=builder.as_markup(),parse_mode='HTML')
    else:
        await message.answer(error_message)




@router.message(Command("delete_user"))
async def message_delete_user(
        message: Message,
        command: CommandObject
):
    user_id = message.from_user.id
    is_admin = await check_admin(user_id)
    if not is_admin:
        return
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text="Назад",
        callback_data="edit_rating"))
    # Если не переданы никакие аргументы, то
    # command.args будет None
    if command.args is None:
        await message.answer(
            "Ошибка: не переданы аргументы\nПример /delete_user <телеграмм id>"
        )
        return
    # Пробуем разделить аргументы на две части по первому встречному пробелу
    telegram_ids = command.args.split(" ")

    if len(telegram_ids) == 1:
        telegram_id = telegram_ids[0].lower()
    else:
        await message.answer(
        "Ошибка: неправильный формат команды. Пример:\n"
        "/delete_user <телеграмм id>")
        return
    
    success, error_message = await delete_user(telegram_id)
    if success:
        await message.answer(f"Пользователь с телеграмм id <b>{telegram_id}</b> успешно удален!", reply_markup=builder.as_markup(), parse_mode='HTML')
    else:
        await message.answer(error_message)




async def every_day_rating_message():
    logging.info('Запускаю функцию every_day_rating_message()')
    try:
        today = datetime.today()
        formatted_date = format_date(today, format='d MMMM y', locale='ru')
        formatted_date_str = str(formatted_date + " года")
        users = await get_all_users_ratings()
        if not users:
            await bot.send_message(CHAT_ID,"🔴 Нет пользователей в базе данных.")
        else:
            index = 1
            ratings_list = []
            ratings_list.append(f"✨✨ <b>Рейтинг пользователей на {formatted_date_str}:</b> ✨✨\n")      
            for user in users:
                if index > 20:
                    break
                user_id = user[0]
                rating = user[1]
                try:
                    chat_member = await bot.get_chat_member(CHAT_ID, user_id)
                except TelegramBadRequest:
                    logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
                    continue 
                if chat_member.status == ChatMemberStatus.MEMBER:
                    username = chat_member.user.username
                    full_name = chat_member.user.full_name
                    if username is not None and username != "":
                        username_str = f"@{username}"
                    else:
                        username_str = "" 
                    if index in [1,2,3]:
                        emoji = await get_emoji(index)
                        ratings_list.append(f"{emoji} <b>{full_name}</b> {username_str} — <b>{rating}</b>\n")
                    else:
                        ratings_list.append(f"#{index} <b>{full_name}</b> {username_str} — <b>{rating}</b>\n") 
                    
                    index += 1

            await bot.send_message(CHAT_ID,"".join(ratings_list), parse_mode='HTML')
    except Exception as ex:
        logging.error(f"Ошибка в функции every_day_rating_message(): {ex}", exc_info=True)    
    finally:
        logging.info('Завершаю функцию every_day_rating_message()')






@router.message(Command("users"))
async def show_ratings(message: types.Message):
    try:
        if await is_group_chat(message.chat.type):
            if message.chat.id == CHAT_ID:
                today = datetime.today()
                formatted_date = format_date(today, format='d MMMM y', locale='ru')
                formatted_date_str = str(formatted_date + " года")
                user_id = message.from_user.id
                admins_id = await get_admin_ids(CHAT_ID)
                if user_id in admins_id or await is_admin(user_id, CHAT_ID):
                    await bot.set_message_reaction(message.chat.id,message.message_id, reaction=[{"type": "emoji", "emoji": "👌"}])
                    users = await get_all_users_ratings()
                    if not users:
                        await message.answer("🔴 Нет пользователей в базе данных.")
                    else:
                        index = 1
                        ratings_list = []
                        ratings_list.append(f"✨✨ <b>Рейтинг пользователей на {formatted_date_str}:</b> ✨✨\n")
                        for user in users:
                            if index > 20:
                                break
                            user_id = user[0]
                            rating = user[1]
                            try:
                                chat_member = await bot.get_chat_member(CHAT_ID, user_id)
                            except TelegramBadRequest:
                                logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
                                continue
                            if chat_member.status == ChatMemberStatus.MEMBER:
                                username = chat_member.user.username
                                full_name = chat_member.user.full_name
                                if username is not None and username != "":
                                    username_str = f"@{username}"
                                else:
                                    username_str = "" 
                                if index in [1,2,3]:
                                    emoji = await get_emoji(index)
                                    ratings_list.append(f"{emoji} <b>{full_name}</b> {username_str} — <b>{rating}</b>\n")
                                else:
                                    ratings_list.append(f"#{index} <b>{full_name}</b> {username_str} — <b>{rating}</b>\n") 
                                
                                index += 1 
                        await message.answer("".join(ratings_list), parse_mode='HTML')  
    except Exception as ex:
        logging.error(f"Ошибка в работе команды /users: {ex}", exc_info=True)            



@router.message(Command("up"))
async def up_user(message: types.Message):
    if await is_group_chat(message.chat.type):
        if message.chat.id == CHAT_ID:
            user_id = message.from_user.id
            admins_id = await get_admin_ids(CHAT_ID)
            if user_id in admins_id or await is_admin(user_id, CHAT_ID):
                if not message.reply_to_message:
                    await message.reply("Пожалуйста, ответьте на сообщение пользователя, рейтинг которого хотите повысить командой /up.") 
                else:
                    reply_user_id = message.reply_to_message.from_user.id
                    if reply_user_id != OWNER_ID:
                        try:
                            chat_member = await bot.get_chat_member(message.chat.id, reply_user_id)
                        except TelegramBadRequest:
                            logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
                            return
                        if not chat_member.user.is_bot:
                            await add_user(reply_user_id)
                            await update_user_rating_inc(reply_user_id, 1)  # Увеличиваем рейтинг на 1
                            await bot.set_message_reaction(message.chat.id,message.message_id, reaction=[{"type": "emoji", "emoji": "👌"}])
                                # reply_user_full_name = message.reply_to_message.from_user.full_name
                                # new_rating = await get_user_rating(reply_user_id)
                                # await message.reply(f"Рейтинг пользователя <b>{reply_user_full_name}</b> повышен до: <b>{new_rating}</b>.", parse_mode='HTML')
                                # await message.answer("🌝")

                


@router.message(Command("down"))
async def down_user(message: types.Message):
    if await is_group_chat(message.chat.type):
        if message.chat.id == CHAT_ID:
            user_id = message.from_user.id
            admins_id = await get_admin_ids(CHAT_ID)
            if user_id in admins_id or await is_admin(user_id, CHAT_ID):
                if not message.reply_to_message:
                    await message.reply("Пожалуйста, ответьте на сообщение пользователя, рейтинг которого хотите понизить командой /down.")
                else:
                    reply_user_id = message.reply_to_message.from_user.id
                    if reply_user_id != OWNER_ID:
                        try:
                            chat_member = await bot.get_chat_member(message.chat.id, reply_user_id)
                        except TelegramBadRequest:
                            logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
                            return
                        if not chat_member.user.is_bot:
                            await add_user(reply_user_id)
                            await update_user_rating_inc(reply_user_id, -1) 
                            await bot.set_message_reaction(message.chat.id,message.message_id, reaction=[{"type": "emoji", "emoji": "👌"}])


                 



@router.message(Command("delete"))
async def delete_message(message: types.Message):
    if await is_group_chat(message.chat.type):
        if message.chat.id == CHAT_ID:
            user_id = message.from_user.id
            admins_id = await get_admin_ids(CHAT_ID)
            if user_id in admins_id or await is_admin(user_id, CHAT_ID):
                if not message.reply_to_message:
                    await message.reply("Пожалуйста, ответьте на сообщение, которое хотите удалить командой /delete.")
                else:
                    try:
                        reply_message_id = message.reply_to_message.message_id
                        await bot.delete_message(chat_id=message.chat.id, message_id=reply_message_id)
                        await bot.set_message_reaction(message.chat.id,message.message_id, reaction=[{"type": "emoji", "emoji": "👌"}])
                    except Exception as e:
                        logging.info(f"Не удалось удалить сообщение: {e}")

               


@router.message(Command("ban"))
async def ban_user(message: types.Message):
    if await is_group_chat(message.chat.type):
        if message.chat.id == CHAT_ID:
            user_id = message.from_user.id
            admins_id = await get_admin_ids(CHAT_ID)
            if user_id in admins_id or await is_admin(user_id, CHAT_ID):
                if not message.reply_to_message:
                    await message.reply("Пожалуйста, ответьте на сообщение пользователя, которого хотите заблокировать командой /ban.") 
                else:
                        reply_user_id = message.reply_to_message.from_user.id
                        try:
                            await bot.ban_chat_member(chat_id=message.chat.id,user_id=reply_user_id)
                            await bot.set_message_reaction(message.chat.id,message.message_id, reaction=[{"type": "emoji", "emoji": "👌"}])
                        except Exception as e:
                            logging.info(f"Не удалось удалить пользователя командой ban: {e}")

                 


@router.message(Command("check"))
async def check_user_role(message: types.Message):
    # if await is_group_chat(message.chat.type):
    logging.info(f'Message chat type {message.chat.type}')
    logging.info(f'Message chat id {message.chat.id}')
    logging.info(f'CHAT_ID {CHAT_ID}')
    reply_user_id = message.reply_to_message.from_user.id
    logging.info(f"reply user id {reply_user_id}")
    logging.info(f'OWNER_ID {OWNER_ID}')
    chat_member = await bot.get_chat_member(message.chat.id, reply_user_id)
    logging.info(f'Role {chat_member.status}')
    admins_id = await get_admin_ids(CHAT_ID)
    logging.info(f'Admins id {admins_id}')
    is_adm = await is_admin(reply_user_id, CHAT_ID)
    logging.info(f'Sravnenie chat member {chat_member.status == ChatMemberStatus.MEMBER}')
    logging.info(f'Is admin {is_adm}')
    logging.info(f'is group chat {await is_group_chat(message.chat.type)}')
    await message.delete()
    await every_day_rating_message()






                            
@router.message_reaction()
async def message_reaction_handler(message_reaction: MessageReactionUpdated):
    try:
        if await is_group_chat(message_reaction.chat.type) and message_reaction.chat.id == CHAT_ID:
            if message_reaction.user is not None:
                try:
                    chat_member = await bot.get_chat_member(message_reaction.chat.id, message_reaction.user.id)
                except TelegramBadRequest:
                        logging.warning(f"Пользователь с ID {message_reaction.user.id} не найден в чате.")
                        return
                if not chat_member.user.is_bot:
                    if message_reaction.new_reaction:
                        put_reaction_user_id = message_reaction.user.id
                        received_reaction_user_id = await get_telegram_id_by_message_id(message_reaction.message_id)
                                
                        if received_reaction_user_id is not None and received_reaction_user_id != OWNER_ID and received_reaction_user_id != put_reaction_user_id:
                            try:
                                received_reaction_chat_member = await bot.get_chat_member(message_reaction.chat.id, received_reaction_user_id)
                            except TelegramBadRequest:
                                logging.warning(f"Пользователь с ID {received_reaction_user_id} не найден в чате.")
                                return
                            if not received_reaction_chat_member.user.is_bot:
                                emoji = message_reaction.new_reaction[0].emoji
                                if emoji in up_emojis:
                                    await add_user(received_reaction_user_id)
                                    await update_user_rating_inc(received_reaction_user_id, 1)  # Увеличиваем рейтинг на 1
                                elif emoji in down_emojis:
                                    await add_user(received_reaction_user_id)
                                    await update_user_rating_inc(received_reaction_user_id, -1)  # Уменьшаем рейтинг на 1
    except Exception as ex:
        logging.error(f"Ошибка в обработке реакции: {ex}", exc_info=True)


@router.message()
async def echo_message(message: types.Message):
    try:
        user_id = message.from_user.id
        
        if user_id == OWNER_ID:
            return  # Если это владелец, выходим из функции
        
        try:
            chat_member = await bot.get_chat_member(message.chat.id, user_id)
        except TelegramBadRequest:
            logging.warning(f"Пользователь с ID {user_id} не найден в чате.")
            return
        if chat_member.user.is_bot:
            return  # Если это бот, выходим из функции
        
        
        if await is_group_chat(message.chat.type) and message.chat.id == CHAT_ID:
            message_id = message.message_id
            await add_message(message_id, user_id)

            if message.text:
                text_words = extract_words(message.text)
                message_sent = False

                for word in text_words:
                    if word in stop_words:
                        await bot.delete_message(message.chat.id, message_id)
                        await add_user(user_id)
                        await update_user_rating_inc(user_id, -1)
                        return

                    elif word in good_words:
                        if not message.reply_to_message:
                            if not message_sent:  # Проверяем, отправлено ли уже сообщение
                                await message.reply('Ответьте на сообщение человека, которого хотите поблагодарить')
                                message_sent = True  # Отмечаем, что сообщение отправлено
                                await bot.set_message_reaction(message.chat.id, message.message_id, reaction=[{"type": "emoji", "emoji": "🔥"}])

                        else:
                            reply_user_id = message.reply_to_message.from_user.id
                            if user_id != reply_user_id:
                                reply_chat_member = await bot.get_chat_member(message.chat.id, reply_user_id)
                                if not reply_chat_member.user.is_bot:
                                    await add_user(reply_user_id)
                                    await update_user_rating_inc(reply_user_id, 1)
                                    await bot.set_message_reaction(message.chat.id,message.message_id, reaction=[{"type": "emoji", "emoji": "🔥"}])
    except Exception as ex:
        logging.error(f"Ошибка в обработке сообщения: {ex}", exc_info=True)




if __name__ == "__main__":
    asyncio.run(main())