"""User review of original document content, retained in the append-only audit log.

A decision applies to one association and one immutable document ID. Replacing a
PDF or attaching different bytes therefore requires a new review. No CORE record
is published and no engineering value is approved by this module.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy import select, insert, text

from . import schema as s
from .db import engine

router = APIRouter()
ACTION = 'review_document_content'
TARGETS = {
    'water_registry_file': (s.water_registry_file, 'water_registry_file'),
    'stage_file': (s.stage_file, 'stage_file'),
}


def states(c, kind, keys):
    """Return the latest decision per association, including its document revision."""
    if kind not in TARGETS:
        raise ValueError('Неизвестный тип документа.')
    ids = list(dict.fromkeys(int(k) for k in keys))
    if not ids:
        return {}
    e = s.event
    rows = c.execute(
        select(e.c.entity_id, e.c.occurred_at, e.c.details)
        .where(e.c.action == ACTION, e.c.entity == TARGETS[kind][1], e.c.entity_id.in_(ids))
        .order_by(e.c.id.desc())
    )
    result = {}
    for key, occurred_at, details in rows:
        if key in result:
            continue
        details = details or {}
        result[key] = {
            'decision': details.get('decision'),
            'document_id': details.get('document_id'),
            'reviewed_at': occurred_at,
        }
    return result


def current(state, document_id):
    """Hide a stale decision made for another version of the document."""
    if state and state.get('document_id') == document_id:
        return state
    return {'decision': None, 'document_id': document_id, 'reviewed_at': None}


def stage_state(state, document_id, format):
    # A successfully attached PDF or TXT has already passed file validation. Its
    # status is automatic, irrespective of any historical review event.
    if format in ('pdf', 'txt'):
        return {'decision': 'approved', 'document_id': document_id,
                'reviewed_at': None, 'automatic': True}
    return current(state, document_id)


def save(kind, key, decision, expected_document_id):
    if kind not in TARGETS:
        raise ValueError('Неизвестный тип документа.')
    if decision not in ('approved', 'pending'):
        raise ValueError('Недопустимое решение проверки.')
    table, _ = TARGETS[kind]
    with engine().begin() as c:
        query = select(table.c.document_id).where(table.c.id == key)
        if kind == 'stage_file':
            # Stage links are immutable; grp_app deliberately has no UPDATE
            # grant, so FOR UPDATE would fail. Serialize audit decisions
            # using a separate (negative key) advisory-lock namespace.
            c.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': -key})
        else:
            query = query.with_for_update()
        row = c.execute(query).one_or_none()
        if row is None:
            raise ValueError('Документ или его связь не найдены.')
        if row.document_id is None:
            raise ValueError('Документ больше не прикреплён. Обновите страницу.')
        if row.document_id != expected_document_id:
            raise ValueError('Документ был заменён. Обновите страницу перед проверкой.')
        if kind == 'stage_file':
            format = c.scalar(select(s.document.c.format).where(s.document.c.id == row.document_id))
            if format in ('pdf', 'txt'):
                if decision != 'approved':
                    raise ValueError('PDF и TXT принимаются автоматически. Ручная проверка не требуется.')
                return {'ok': True, 'kind': kind, 'id': key,
                        'content_review': stage_state(None, row.document_id, format)}
        if kind == 'water_registry_file':
            errors = c.execute(select(table.c.analysis['errors'].as_integer()).where(table.c.id == key)).scalar_one_or_none()
            if errors:
                raise ValueError('Сначала исправьте блокирующие ошибки реестра. Подтверждение недоступно.')
        before = current(states(c, kind, [key]).get(key), row.document_id)
        if before['decision'] != decision:
            c.execute(insert(s.event).values(
                actor='local_user', action=ACTION, entity=TARGETS[kind][1], entity_id=key,
                details={
                    'document_id': row.document_id,
                    'decision': decision,
                    'previous': before['decision'],
                },
            ))
        answer = current(states(c, kind, [key]).get(key), row.document_id)
    return {'ok': True, 'kind': kind, 'id': key, 'content_review': answer}


class ReviewInput(BaseModel):
    decision: Literal['approved', 'pending']
    expected_document_id: int = Field(gt=0)


@router.post('/api/document-reviews/{kind}/{key}')
def review_document(kind: str, key: int, data: ReviewInput):
    try:
        return save(kind, key, data.decision, data.expected_document_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
