import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import declarative_base

# БД будет лежать в папке data, которая примонтирована через Docker Volume
DB_PATH = "/app/data/app.db"
# Для локального запуска вне докера создадим путь по умолчанию
if not os.path.exists("/app/data"):
    DB_PATH = "sqlite+aiosqlite:///app.db"
else:
    DB_PATH = f"sqlite+aiosqlite:///{DB_PATH}"

engine = create_async_engine(DB_PATH, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

Base = declarative_base()


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
