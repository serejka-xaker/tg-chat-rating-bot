import aiosqlite
import aiofiles
import asyncio

DB_GOOD_WORDS = 'good_words.db'  # Укажите путь к вашей базе данных
GOOD_WORDS_FILE = 'good_words.txt'  # Укажите путь к вашему файлу с хорошими словами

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

async def insert_good_words_from_file():
    """Вставляет хорошие слова из файла в базу данных."""
    async with aiosqlite.connect(DB_GOOD_WORDS) as db:
        async with aiofiles.open(GOOD_WORDS_FILE, mode='r', encoding='utf-8') as file:
            async for line in file:
                word = line.strip()
                if word:  # Проверяем, что строка не пустая
                    try:
                        await db.execute('INSERT INTO good_words (word) VALUES (?)', (word,))
                    except aiosqlite.Error:
                        pass  # Игнорируем, если слово уже существует
            await db.commit()

async def main():
    await create_good_words_db()
    await insert_good_words_from_file()

if __name__ == '__main__':
    asyncio.run(main())
