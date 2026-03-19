import aiosqlite
import aiofiles
import asyncio

DB_BAD_WORDS = 'bad_words.db'  # Укажите путь к вашей базе данных
BAD_WORDS_FILE = 'bad_words.txt'  # Укажите путь к вашему файлу со словами

async def create_bad_words_db():
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS bad_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE NOT NULL
            )
        ''')
        await db.commit()

async def insert_bad_words_from_file():
    async with aiosqlite.connect(DB_BAD_WORDS) as db:
        # Используем кодировку utf-8
        async with aiofiles.open(BAD_WORDS_FILE, mode='r', encoding='utf-8') as file:
            async for line in file:
                word = line.strip()
                if word:  # Проверяем, что строка не пустая
                    try:
                        await db.execute('INSERT INTO bad_words (word) VALUES (?)', (word,))
                    except aiosqlite.Error:
                        pass  # Игнорируем, если слово уже существует
            await db.commit()

async def main():
    await create_bad_words_db()
    await insert_bad_words_from_file()

if __name__ == '__main__':
    asyncio.run(main())
