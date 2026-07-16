# 🚀 Тестовое задание: Платеж прошел

Решение тестового задания на позицию. Сервис гарантирует консистентность, предотвращает двойные списания и корректно обрабатывает гонки (race conditions) при помощи транзакций БД и блокировок `FOR UPDATE`.

## 🛠️ Стек технологий
- **Python 3.11**
- **FastAPI** (Асинхронный веб-фреймворк)
- **SQLAlchemy + aiosqlite** (ORM + Асинхронный драйвер SQLite)


## 📁 Структура проекта
```text
fintech-test/
├── app/
│   ├── __init__.py
│   ├── main.py          # Роуты (API)
│   ├── models.py        # Таблицы БД
│   ├── schemas.py       # Pydantic-модели
│   ├── database.py      # Подключение к БД
│   └── payment_worker.py # Фоновая отправка
├── requirements.txt
├── Dockerfile
├── compose.yaml
└── README.md
```

## 🚀 Как запустить
В терменале выполните команду:
docker compose up --build -d

# Команды проверялись на Windows cmd "командная строка"

### 🦴 Проверяем готовность сервиса:
    curl -i http://localhost:8080/health

### 💳 СОЗДАЕМ ПЛАТЕЖ::
    curl -i -X POST http://localhost:8080/operations -H "Content-Type: application/json" -d "{\"operationId\": \"test-op-99\", \"amount\": \"1000.00\", \"currency\": \"RUB\"}"

### 🏦 ОТПРАВЛЯЕМ В БАНК:
    curl -i -X POST http://localhost:8080/operations/test-op-99/submit

### 📊 ПРОВЕРЯЕМ ФИНАЛЬНЫЙ СТАТУС:
    curl -i http://localhost:8080/operations/test-op-99

### 📜 ПРОВЕРЯЕМ ИСТОРИЮ:
    curl -i http://localhost:8080/operations/test-op-99/events