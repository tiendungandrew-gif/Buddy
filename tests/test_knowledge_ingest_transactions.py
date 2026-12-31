import io
import zipfile
from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.repositories.knowledge import published_version_filter
from backend.services.knowledge import ingest


@pytest.mark.asyncio
@pytest.mark.parametrize('fail_second', [False, True])
async def test_zip_has_one_transaction(monkeypatch, fail_second):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as bundle:
        bundle.writestr('first.txt', 'Quy định nội bộ. ' * 20)
        bundle.writestr('second.txt', 'Quy định đào tạo. ' * 20)
        bundle.writestr('ignored.xls', b'unsupported')
    session = AsyncMock()
    pending = []
    committed = []

    async def member(session, **kwargs):
        if fail_second and pending:
            raise RuntimeError('Embedding unavailable for second file')
        pending.append(kwargs['filename'])
        return {'id': str(uuid4()), 'chunks': 1}

    async def commit():
        committed.extend(pending)
        pending.clear()

    async def rollback():
        pending.clear()

    monkeypatch.setattr(ingest, '_import_document', member)
    session.commit.side_effect = commit
    session.rollback.side_effect = rollback
    arguments = dict(changeset_id=uuid4(), filename='bundle.zip', data=archive.getvalue(),
                     topic_key='test', version='1', effective_from=date(2026, 1, 1),
                     source_organization='BX', actor_user_id=uuid4())
    if fail_second:
        with pytest.raises(RuntimeError):
            await ingest.import_archive(session, **arguments)
        assert committed == pending == []
        session.commit.assert_not_awaited()
        session.rollback.assert_awaited_once()
    else:
        result = await ingest.import_archive(session, **arguments)
        assert result['count'] == 2
        assert result['skipped'] == ['ignored.xls']
        assert committed == ['first.txt', 'second.txt']
        session.commit.assert_awaited_once()
        session.rollback.assert_not_awaited()


def test_published_versions_follow_effective_date(db):
    """Exercise the shared SQL against PostgreSQL without altering persistent tables."""
    import psycopg

    from backend.config import get_settings

    with psycopg.connect(get_settings().database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute('''CREATE TEMP TABLE documents (
                id uuid, status text, topic_key text, scope jsonb, title text,
                source_organization text, source_uri text, effective_from date,
                created_at timestamptz)''')
            rows = [
                ('superseded', '2026-01-01', '2026-01-01'),
                ('superseded', '2026-10-10', '2026-10-01'),
                ('active', '2026-11-01', '2026-10-02'),
                ('staging', '2026-10-05', '2026-10-03'),
            ]
            for status, effective, created in rows:
                cursor.execute('''INSERT INTO documents VALUES
                    (%s,%s,'policy','{}','Policy','BX',NULL,%s,%s)''',
                    (uuid4(), status, effective, created))
            query = ('SELECT d.effective_from::text FROM documents d WHERE '
                     + published_version_filter('%(as_of)s::date')
                     + ' AND d.effective_from <= %(as_of)s::date')
            for as_of, expected in [('2026-10-03', '2026-01-01'),
                                    ('2026-10-10', '2026-10-10'),
                                    ('2026-10-31', '2026-10-10'),
                                    ('2026-11-01', '2026-11-01')]:
                cursor.execute(query, {'as_of': as_of})
                assert cursor.fetchall() == [(expected,)]


def test_effective_version_selection_without_external_database():
    """Run the shared predicate for future versions, draft exclusion and identity isolation."""
    import sqlite3

    with sqlite3.connect(':memory:') as connection:
        connection.execute('''CREATE TABLE documents (
            id text, status text, topic_key text, scope text, title text,
            source_organization text, source_uri text, effective_from text,
            created_at text)''')
        for index, (status, effective) in enumerate([
            ('superseded', '2026-01-01'), ('superseded', '2026-10-10'),
            ('active', '2026-11-01'), ('staging', '2026-10-05')
        ]):
            connection.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?)',
                               (str(index), status, 'policy', '{}', 'Policy', 'BX', None,
                                effective, f'2026-10-0{index + 1}'))
        connection.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?)',
                           ('other', 'active', 'other-topic', '{}', 'Policy', 'BX', None,
                            '2026-10-02', '2026-10-02'))
        query = ('SELECT d.effective_from FROM documents d WHERE '
                 + published_version_filter(':as_of')
                 + " AND d.effective_from <= :as_of AND d.topic_key='policy'")
        for as_of, expected in [('2026-10-03', '2026-01-01'),
                                ('2026-10-10', '2026-10-10'),
                                ('2026-10-31', '2026-10-10'),
                                ('2026-11-01', '2026-11-01')]:
            assert connection.execute(query, {'as_of': as_of}).fetchall() == [(expected,)]


@pytest.mark.asyncio
async def test_zip_extracts_each_member_once(monkeypatch):
    """Vòng kiểm tra đã trích văn bản thì dùng lại lúc nhập — trích hai lần là OCR + proofread LLM hai lần."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as bundle:
        bundle.writestr('first.txt', 'Quy định nội bộ. ' * 20)
        bundle.writestr('second.txt', 'Quy định đào tạo. ' * 20)
    extracted, received = [], {}

    def extract(name, data, proofread=False):
        extracted.append(name)
        return f'văn bản của {name}'

    async def member(session, **kwargs):
        received[kwargs['filename']] = kwargs['content']
        return {'id': str(uuid4()), 'chunks': 1}

    monkeypatch.setattr(ingest, 'extract_document', extract)
    monkeypatch.setattr(ingest, '_import_document', member)
    await ingest.import_archive(
        AsyncMock(), changeset_id=uuid4(), filename='bundle.zip', data=archive.getvalue(), topic_key='test',
        version='1', effective_from=date(2026, 1, 1), source_organization='BX', actor_user_id=uuid4(),
    )
    assert extracted == ['first.txt', 'second.txt']
    assert received == {'first.txt': 'văn bản của first.txt', 'second.txt': 'văn bản của second.txt'}
