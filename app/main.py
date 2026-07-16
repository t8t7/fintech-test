from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from typing import List
from fastapi import BackgroundTasks
from fastapi.responses import JSONResponse
from app.payment_worker import send_to_provider
from fastapi import Response

from app.database import engine, Base, get_db
from app import models, schemas

app = FastAPI(title="Payment Candidate Service")

# Создание таблиц при запуске (в реальном проде юзают alembic, но для тестового этого хватит)


@app.on_event("startup")
async def startup_event():
    async with engine.begin() as conn:
        # Внимание: если файл базы есть, таблицы не пересоздаются (данные сохраняются)
        await conn.run_sync(Base.metadata.create_all)


@app.get("/health", status_code=status.HTTP_200_OK)
async def health_check():
    return {"status": "ok"}


@app.post("/operations", response_model=schemas.OperationResponse, status_code=status.HTTP_201_CREATED)
async def create_operation(op_in: schemas.OperationCreate, db: AsyncSession = Depends(get_db)):
    # 1. Создаем объект операции
    new_op = models.Operation(
        id=op_in.operationId,
        amount=op_in.amount,  # SQLite сохранит как Numeric, FastAPI вернет как строку
        currency=op_in.currency,
        description=op_in.description,
        status="CREATED"
    )

    # 2. Создаем событие в историю
    new_event = models.Event(
        operation_id=op_in.operationId,
        type="CREATED",
        from_status=None,
        to_status="CREATED",
        message="Operation created"
    )

    db.add(new_op)
    db.add(new_event)

    # 3. Сохраняем в БД и ловим ошибку дубликата
    try:
        await db.commit()
        await db.refresh(new_op)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Operation with this operationId already exists")

    # Конвертируем ответ в нужный формат
    return {
        "operationId": new_op.id,
        "amount": str(new_op.amount),  # Строго строка по ТЗ
        "currency": new_op.currency,
        "description": new_op.description,
        "status": new_op.status,
        "providerPaymentId": new_op.provider_payment_id
    }


@app.get("/operations/{id}", response_model=schemas.OperationResponse)
async def get_operation(id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(models.Operation).where(models.Operation.id == id))
    op = result.scalars().first()

    if not op:
        raise HTTPException(status_code=404, detail="Operation not found")

    return {
        "operationId": op.id,
        "amount": str(op.amount),
        "currency": op.currency,
        "description": op.description,
        "status": op.status,
        "providerPaymentId": op.provider_payment_id
    }


@app.get("/operations/{id}/events", response_model=List[schemas.EventResponse])
async def get_operation_events(id: str, db: AsyncSession = Depends(get_db)):
    # Проверяем, есть ли операция
    op_result = await db.execute(select(models.Operation).where(models.Operation.id == id))
    if not op_result.scalars().first():
        raise HTTPException(status_code=404, detail="Operation not found")

    # Получаем историю, отсортированную по возрастанию ID (как просили в ТЗ)
    events_result = await db.execute(
        select(models.Event).where(
            models.Event.operation_id == id).order_by(models.Event.id)
    )
    events = events_result.scalars().all()

    return events


@app.post("/operations/{id}/submit")
async def submit_operation(
    id: str, 
    background_tasks: BackgroundTasks, 
    db: AsyncSession = Depends(get_db)
):
    async with db.begin(): # Открываем явную транзакцию
        # Строгое чтение с блокировкой строки (FOR UPDATE)
        # Это спасет от состояния гонки, если дернуть роут 5 раз одновременно
        result = await db.execute(
            select(models.Operation).where(models.Operation.id == id).with_for_update()
        )
        op = result.scalars().first()

        if not op:
            raise HTTPException(status_code=404, detail="Operation not found")

        # Если статус уже обрабатывается или завершен — не создаем новое намерение (Требование ТЗ)
        if op.status in ["PROCESSING", "COMPLETED", "REJECTED"]:
            return JSONResponse(
                status_code=200,
                content={
                    "operationId": op.id,
                    "amount": str(op.amount),
                    "currency": op.currency,
                    "description": op.description,
                    "status": op.status,
                    "providerPaymentId": op.provider_payment_id
                }
            )

        # Если статус CREATED — переводим в PROCESSING
        if op.status == "CREATED":
            op.status = "PROCESSING"
            
            new_event = models.Event(
                operation_id=op.id,
                type="PROCESSING",
                from_status="CREATED",
                to_status="PROCESSING",
                message="Intent to send saved, background processing started"
            )
            db.add(new_event)
            
            # Данные будут закомичены в БД по выходу из блока `async with db.begin()`
            # Это гарантирует, что "намерение сохранено до внешнего вызова" (Требование ТЗ)
    
    # ВАЖНО: Добавляем фоновую задачу ТОЛЬКО после успешного коммита транзакции
    # Если приложение упадет на этом месте, при рестарте мы найдем статус PROCESSING и запустим воркер снова
    background_tasks.add_task(send_to_provider, op.id, str(op.amount), op.currency)

    # Возвращаем 202 Accepted как просят в ТЗ
    return JSONResponse(
        status_code=202,
        content={
            "operationId": op.id,
            "amount": str(op.amount),
            "currency": op.currency,
            "description": op.description,
            "status": "PROCESSING",
            "providerPaymentId": op.provider_payment_id
        }
    )
@app.post("/receipts")
async def process_receipt(receipt: schemas.ReceiptRequest, db: AsyncSession = Depends(get_db)):
    async with db.begin():
        # 1. Блокируем операцию
        result = await db.execute(
            select(models.Operation).where(models.Operation.id == receipt.operationId).with_for_update()
        )
        op = result.scalars().first()

        # Если операции нет, по REST API это 404
        if not op:
            raise HTTPException(status_code=404, detail="Operation not found")

        # 2. Проверка providerPaymentId
        if op.provider_payment_id is None:
            # Если еще нет (квитанция пришла до ответа провайдера) - устанавливаем
            op.provider_payment_id = receipt.providerPaymentId
        elif op.provider_payment_id != receipt.providerPaymentId:
            # Если не совпадает после установления связи - 409
            raise HTTPException(status_code=409, detail="Provider Payment ID mismatch")

        # 3. Логика изменения статуса
        if op.status in ["COMPLETED", "REJECTED"]:
            # Операция уже в финальном статусе
            if op.status == receipt.result:
                # Повтор той же квитанции -> 204
                return Response(status_code=204)
            else:
                # Поздняя квитанция с противоположным результатом -> фиксируется как проигнорированная, статус не меняет
                new_event = models.Event(
                    operation_id=op.id,
                    type="IGNORED_RECEIPT",
                    from_status=op.status,
                    to_status=op.status,
                    message=f"Ignored conflicting receipt with result {receipt.result}"
                )
                db.add(new_event)
                return Response(status_code=204)
        
        elif op.status == "PROCESSING":
            # Нормальный флоу: переводим в финальный статус
            old_status = op.status
            op.status = receipt.result
            
            new_event = models.Event(
                operation_id=op.id,
                type=receipt.result,
                from_status=old_status,
                to_status=receipt.result,
                message=receipt.message
            )
            db.add(new_event)
            return Response(status_code=204)
            
        else:
            # Теоретически, коллбек может прийти когда статус CREATED, 
            # но по ТЗ провайдер не знает об операции до submit. 
            # Оставим защиту на всякий случай
            return Response(status_code=204)