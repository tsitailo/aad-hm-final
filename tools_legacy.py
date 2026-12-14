"""Reused з ДЗ1/ДЗ2: Pydantic tools (args_schema) і ChromaDB RAG, адаптовані під customer support."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import chromadb
from langchain_core.tools import tool
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parent
CHROMA_DIR = ROOT / "chroma_db"
COLLECTION_NAME = "support_kb"


def ok(data) -> str:
    return json.dumps({"ok": True, "data": data}, ensure_ascii=False)


def err(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


# ── Pydantic tools (ДЗ1) ─────────────────────────────────────────────────────

class RefundInput(BaseModel):
    """Параметри розрахунку пропорційного повернення коштів."""

    amount: float = Field(description="Сума оплати за період, у грн", gt=0, le=1_000_000)
    days_in_period: int = Field(description="Скільки днів у оплаченому періоді (30 для місяця)", gt=0, le=366)
    days_used: int = Field(description="Скільки днів клієнт уже користувався сервісом", ge=0)

    @field_validator("days_used")
    @classmethod
    def used_not_over_period(cls, value: int, info) -> int:
        period = info.data.get("days_in_period")
        if period is not None and value > period:
            raise ValueError(f"days_used ({value}) більше за days_in_period ({period})")
        return value


@tool(args_schema=RefundInput)
def calculate_refund(amount: float, days_in_period: int, days_used: int) -> str:
    """Розрахувати суму повернення за невикористаний період.

    Формула: amount * (days_in_period - days_used) / days_in_period.
    Використовуйте, коли клієнт просить повернути кошти за невикористані дні.
    НЕ змінює жодних даних, лише рахує. Не підходить для питань про правила повернення (це база знань).
    """
    refund = round(amount * (days_in_period - days_used) / days_in_period, 2)
    return ok({"refund_uah": refund, "unused_days": days_in_period - days_used})


class SlaInput(BaseModel):
    """Рівень клієнта та пріоритет тікета."""

    tier: Literal["gold", "silver", "standard"] = Field(description="Рівень клієнта")
    priority: Literal["low", "medium", "high"] = Field(description="Пріоритет тікета")


_SLA_HOURS = {
    ("gold", "high"): 1, ("gold", "medium"): 1, ("gold", "low"): 2,
    ("silver", "high"): 2, ("silver", "medium"): 4, ("silver", "low"): 8,
    ("standard", "high"): 8, ("standard", "medium"): 24, ("standard", "low"): 48,
}


@tool(args_schema=SlaInput)
def check_sla(tier: str, priority: str) -> str:
    """Дізнатися максимальний час першої відповіді (SLA, години) для рівня клієнта і пріоритету тікета.

    Використовуйте для питань "за який час відповідять". Не змінює даних.
    """
    return ok({"tier": tier, "priority": priority, "first_response_hours": _SLA_HOURS[(tier, priority)]})


class PaymentLookupInput(BaseModel):
    """Пошук платежів клієнта за місяць."""

    customer_id: str = Field(description="ID клієнта у форматі C-XXX", pattern=r"^C-\d{3}$")
    month: str = Field(description="Місяць у форматі YYYY-MM", pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


_PAYMENTS = {
    ("C-100", "2025-09"): {"status": "failed", "amount_uah": 499.0, "reason": "card_declined"},
    ("C-100", "2025-08"): {"status": "paid", "amount_uah": 499.0, "reason": ""},
    ("C-101", "2025-09"): {"status": "paid", "amount_uah": 299.0, "reason": ""},
}


@tool(args_schema=PaymentLookupInput)
def lookup_payment(customer_id: str, month: str) -> str:
    """Знайти платіж клієнта за місяць (статус paid/failed/pending, сума, причина відмови).

    Використовуйте для скарг "не списано платіж" або "списали двічі". Лише читання.
    """
    payment = _PAYMENTS.get((customer_id, month))
    if payment is None:
        return err(f"Платіж {customer_id} за {month} не знайдено")
    return ok({"customer_id": customer_id, "month": month, **payment})


# ── ChromaDB RAG (ДЗ2) ───────────────────────────────────────────────────────

DOCUMENTS = [
    {"id": "refund-policy", "text": (
        "Правила повернення коштів: за невикористаний період повертається сума пропорційно "
        "невикористаним дням. Запит подається протягом 14 днів після оплати. Повернення "
        "надходить на ту саму картку за 3-5 робочих днів. Разові послуги не повертаються.")},
    {"id": "failed-payment", "text": (
        "Якщо платіж не пройшов: перевірте ліміти та баланс картки, 3-D Secure і термін дії. "
        "Система автоматично повторює спробу через 24 години, до трьох разів. Після третьої "
        "відмови підписку призупиняють, дані зберігаються 30 днів.")},
    {"id": "double-charge", "text": (
        "Подвійне списання: друге списання зазвичай є тимчасовим холдом банку і зникає за 3-7 днів. "
        "Якщо кошти не повернулися, створіть тікет у billing із номером операції.")},
    {"id": "password-reset", "text": (
        "Скидання пароля: сторінка входу, 'Забули пароль?', введіть email. Лист діє 30 хвилин. "
        "Після п'яти невдалих входів обліковий запис блокується на 15 хвилин.")},
    {"id": "firmware-update", "text": (
        "Оновлення прошивки: не вимикайте пристрій під час оновлення (до 15 хвилин). Якщо пристрій "
        "не вмикається після оновлення, затисніть кнопку живлення на 15 секунд для примусового "
        "перезапуску. Якщо не допомогло, виконайте відновлення через режим recovery.")},
    {"id": "sla", "text": (
        "Час відповіді підтримки: Gold до 1 години, Silver до 4 годин, Standard до 24 годин. "
        "Для тікетів високого пріоритету час скорочується вдвічі.")},
    {"id": "plans", "text": (
        "Тарифи: Standard 299 грн/міс, Silver 499 грн/міс, Gold 899 грн/міс. Зміна тарифу діє "
        "з наступного розрахункового періоду. Річна оплата дає знижку 15%.")},
    {"id": "data-privacy", "text": (
        "Конфіденційність: підтримка ніколи не просить пароль або повний номер картки. Дані клієнта "
        "видаляються за запитом протягом 30 днів.")},
]

_collection = None


def get_knowledge_base():
    """Постійна колекція ChromaDB; перебудовується, якщо змінилося число документів."""
    global _collection
    if _collection is not None and _collection.count() == len(DOCUMENTS):
        return _collection
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        current = client.get_collection(COLLECTION_NAME)
        if current.count() == len(DOCUMENTS):
            _collection = current
            return _collection
        client.delete_collection(COLLECTION_NAME)
    except Exception:  # noqa: BLE001 - колекції ще немає
        pass
    collection = client.create_collection(COLLECTION_NAME)
    collection.add(
        ids=[d["id"] for d in DOCUMENTS],
        documents=[d["text"] for d in DOCUMENTS],
        metadatas=[{"id": d["id"]} for d in DOCUMENTS],
    )
    _collection = collection
    return _collection


class SearchKnowledgeInput(BaseModel):
    """Запит до бази знань підтримки."""

    query: str = Field(description="Що знайти: правила повернення, скидання пароля, SLA, тарифи, прошивка")

    @field_validator("query")
    @classmethod
    def check_query(cls, value: str) -> str:
        text = value.strip()
        if len(text) < 3:
            raise ValueError(f"Запит занадто короткий: '{value}'")
        if len(text) > 400:
            raise ValueError("Запит довший за 400 символів")
        return text


@tool(args_schema=SearchKnowledgeInput)
def search_knowledge(query: str) -> str:
    """Пошук у базі знань підтримки (правила, інструкції, тарифи, SLA).

    Використовуйте для довідкових питань "як", "які правила", "що таке". Повертає до 3 уривків
    з id. НЕ використовуйте для даних конкретного клієнта чи тікета.
    """
    try:
        base = get_knowledge_base()
    except Exception as error:  # noqa: BLE001
        return err(f"База знань недоступна: {error}")
    found = base.query(query_texts=[query], n_results=min(3, base.count()))
    docs = (found.get("documents") or [[]])[0]
    ids = (found.get("ids") or [[]])[0]
    dists = (found.get("distances") or [[]])[0]
    if not docs:
        return err("У базі знань нічого не знайдено.")
    hits = [{"id": ids[i], "distance": round(dists[i], 3) if i < len(dists) else None, "text": t}
            for i, t in enumerate(docs)]
    return ok({"query": query, "hits": hits})


# Набори для агентів
BILLING_TOOLS = [lookup_payment, calculate_refund, check_sla, search_knowledge]
TECH_TOOLS = [check_sla, search_knowledge]
RESEARCH_TOOLS = [search_knowledge]

if __name__ == "__main__":
    print(f"documents: {get_knowledge_base().count()}")
    print(search_knowledge.invoke({"query": "правила повернення коштів"}))
