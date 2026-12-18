"""Схемы запросов API агента."""
from pydantic import BaseModel


class ChatRequest(BaseModel):
    """Сообщение пользователя агенту."""
    dialog_id: str
    text: str
    idempotency_key: str


class ConfirmRequest(BaseModel):
    """Техническое подтверждение конкретного предложения."""
    proposal_id: str
    key: str


class MemoryWrite(BaseModel):
    """Явное сохранение факта памяти."""
    key: str
    value: str


class TicketCreate(BaseModel):
    """Создание обращения в доменном API."""
    service_id: str
    subject: str
    description: str
    priority: str
    idempotency_key: str


class Proposal(BaseModel):
    """Неизменяемый проект обращения, ожидающий подтверждения."""
    proposal_id: str
    dialog_id: str
    content: dict
