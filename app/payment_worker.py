import os
import asyncio
import random
import logging
import httpx
from sqlalchemy import select
from app.database import AsyncSessionLocal
from app import models

# Настроим простые структурированные логи (как просили в ТЗ)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

PROVIDER_URL = os.getenv("PROVIDER_URL", "http://provider-simulator:8081")

async def send_to_provider(operation_id: str, amount: str, currency: str):
    url = f"{PROVIDER_URL}/payments"
    headers = {
        "Idempotency-Key": operation_id,
        "X-Correlation-ID": operation_id,
        "Content-Type": "application/json"
    }
    payload = {
        "operationId": operation_id,
        "amount": amount,
        "currency": currency
    }

    max_retries = 5
    base_delay = 1.0

    async with httpx.AsyncClient() as client:
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"[operationId={operation_id}] [attempt={attempt}] Отправка запроса провайдеру...")
                response = await client.post(url, json=payload, headers=headers, timeout=10.0)
                
                # Провайдер ответил успехом (202 Accepted)
                if response.status_code == 202:
                    data = response.json()
                    provider_payment_id = data.get("providerPaymentId")
                    logger.info(f"[operationId={operation_id}] [providerPaymentId={provider_payment_id}] Успешный ответ от провайдера.")
                    
                    # Сохраняем providerPaymentId в БД
                    await _save_provider_id(operation_id, provider_payment_id)
                    return
                
                # Если 503 — делаем ретрай. Если другая ошибка (например 400) — прерываем, это не сетевой сбой.
                if response.status_code != 503:
                    logger.error(f"[operationId={operation_id}] [attempt={attempt}] Провайдер вернул ошибку {response.status_code}: {response.text}")
                    return

            except httpx.RequestError as exc:
                logger.warning(f"[operationId={operation_id}] [attempt={attempt}] Сетевая ошибка: {exc}")

            # Логика Backoff + Jitter (задержка увеличивается + добавляется случайность)
            if attempt < max_retries:
                sleep_time = (base_delay * (2 ** (attempt - 1))) + random.uniform(0, 1)
                logger.info(f"[operationId={operation_id}] Ждем {sleep_time:.2f} сек. перед следующей попыткой...")
                await asyncio.sleep(sleep_time)
        
        logger.error(f"[operationId={operation_id}] Превышено количество попыток отправки.")

async def _save_provider_id(operation_id: str, provider_payment_id: str):
    """Отдельная функция для сохранения provider_payment_id в новой транзакции"""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            # Достаем операцию с блокировкой на изменение
            result = await session.execute(
                select(models.Operation).where(models.Operation.id == operation_id).with_for_update()
            )
            op = result.scalars().first()
            
            if op:
                # Важно: ТЗ гласит "если providerPaymentId ещё не сохранён, он устанавливается".
                # Он мог быть уже установлен коллбеком, который пришел быстрее HTTP-ответа!
                if not op.provider_payment_id:
                    op.provider_payment_id = provider_payment_id
                # Статус здесь НЕ МЕНЯЕМ (по ТЗ финал определяет только callback)