"""闲鱼飞书回写单元测试（不联网）。

重点：``record_id`` 优先定位、缺字段补建、失败要如实返回而非静默成功。
"""
from __future__ import annotations

import pytest

from spider.goofish.data import feishu_backfill as bf
from spider.goofish.data import feishu_queue as q


class _FakeClient:
    def __init__(self, *, update_ok=True, records=None, existing_fields=None):
        self.update_ok = update_ok
        self.records = records or []
        self.existing_fields = existing_fields or []
        self.updated = []
        self.created_fields = []

    def update_record_with_error(self, record_id, fields):
        self.updated.append((record_id, fields))
        if self.update_ok:
            return {'record_id': record_id, 'fields': fields}, None
        return None, '飞书返回 1254045 字段不存在'

    def get_all_records(self):
        return self.records

    def list_fields(self):
        return list(self.existing_fields)

    def create_field(self, name, ftype, property=None):
        self.created_fields.append((name, ftype, property))
        return {'field_name': name, 'type': ftype}


@pytest.fixture
def fake(monkeypatch):
    client = _FakeClient()

    def _factory():
        return client

    monkeypatch.setattr(bf, '_client', _factory)
    return client


class TestBuildItemUrl:
    def test_builds_from_id(self):
        assert bf.build_item_url('1037851181072') == 'https://www.goofish.com/item?id=1037851181072'

    def test_empty_returns_empty(self):
        assert bf.build_item_url('') == ''
        assert bf.build_item_url(None) == ''


class TestBackfill:
    def test_uses_record_id_when_given(self, fake):
        result = bf.backfill_upload_result(
            record_id='rec1', title='随便', item_id='100', upload_time='2026-11-08 10:00:00',
        )
        assert result['ok'] is True
        assert result['record_id'] == 'rec1'
        record_id, fields = fake.updated[0]
        assert record_id == 'rec1'
        assert fields[q.FIELD_STATUS] == q.STATUS_UPLOADED
        assert fields[q.FIELD_ITEM_ID] == '100'
        assert fields[q.FIELD_UPLOAD_LINK] == 'https://www.goofish.com/item?id=100'
        assert fields[q.FIELD_UPLOAD_TIME] == '2026-11-08 10:00:00'

    def test_falls_back_to_title_lookup(self, fake):
        fake.records = [{'record_id': 'recByTitle', 'fields': {q.FIELD_TITLE: '匠品眉笔'}}]
        result = bf.backfill_upload_result(title='匠品眉笔', item_id='200')
        assert result['ok'] is True
        assert fake.updated[0][0] == 'recByTitle'

    def test_missing_record_and_title_fails(self, fake):
        result = bf.backfill_upload_result(item_id='200')
        assert result['ok'] is False
        assert 'record_id' in result['error']
        assert fake.updated == []

    def test_title_not_found_fails(self, fake):
        fake.records = [{'record_id': 'x', 'fields': {q.FIELD_TITLE: '别的'}}]
        result = bf.backfill_upload_result(title='不存在', item_id='200')
        assert result['ok'] is False
        assert '未找到' in result['error']

    def test_explicit_item_url_wins(self, fake):
        result = bf.backfill_upload_result(
            record_id='rec1', item_id='100', item_url='https://custom/url',
        )
        assert result['item_url'] == 'https://custom/url'
        assert fake.updated[0][1][q.FIELD_UPLOAD_LINK] == 'https://custom/url'

    def test_update_failure_is_reported(self, monkeypatch):
        client = _FakeClient(update_ok=False)
        monkeypatch.setattr(bf, '_client', lambda: client)
        result = bf.backfill_upload_result(record_id='rec1', item_id='100')
        assert result['ok'] is False
        assert '字段不存在' in result['error']

    def test_no_item_id_still_writes_status(self, fake):
        result = bf.backfill_upload_result(record_id='rec1', item_url='https://x/y')
        assert result['ok'] is True
        fields = fake.updated[0][1]
        assert q.FIELD_ITEM_ID not in fields
        assert fields[q.FIELD_STATUS] == q.STATUS_UPLOADED


class TestMarkSkipped:
    def test_sets_skipped_status(self, fake):
        result = bf.mark_skipped(record_id='rec1', reason='无图')
        assert result['ok'] is True
        assert fake.updated[0][1][q.FIELD_STATUS] == q.STATUS_SKIPPED


class TestEnsureFields:
    def test_creates_missing_fields(self, monkeypatch):
        client = _FakeClient(existing_fields=[{'field_name': '上架状态'}])
        monkeypatch.setattr(bf, '_client', lambda: client)
        result = bf.ensure_backfill_fields()
        assert result == {'上架链接': True, '上架时间': True, '闲鱼商品ID': True, '上架状态': True}
        created = [name for name, _t, _p in client.created_fields]
        assert '上架链接' in created
        assert '上架时间' in created
        assert '闲鱼商品ID' in created

    def test_field_creation_failure_reported(self, monkeypatch):
        class Failing(_FakeClient):
            def create_field(self, name, ftype, property=None):
                raise RuntimeError('boom')

        monkeypatch.setattr(bf, '_client', lambda: Failing())
        result = bf.ensure_backfill_fields()
        assert all(v is False for v in result.values())
