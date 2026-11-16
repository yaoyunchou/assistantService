"""闲鱼飞书队列解析单元测试（不联网）。

覆盖三类真实坑：
1. 飞书单选字段被包装成 ``{"name": ...}``
2. 富文本/链接字段是 dict 或段列表，不能直接 str()
3. 状态筛选：只有「待上架」进队列
"""
from __future__ import annotations

import pytest

from spider.goofish.data import feishu_queue as q


def _record(record_id: str, **fields):
    return {'record_id': record_id, 'fields': fields}


class TestTextCoercion:
    def test_plain_string(self):
        assert q._text('  标题  ') == '标题'

    def test_number_int(self):
        assert q._text(39) == '39'

    def test_number_float_integer(self):
        assert q._text(39.0) == '39'

    def test_rich_text_segments(self):
        """飞书富文本是段落列表，需要拼接。"""
        assert q._text([{'type': 'text', 'text': '匠品'}, {'type': 'text', 'text': '眉笔'}]) == '匠品眉笔'

    def test_url_dict_prefers_text(self):
        value = {'link': 'https://www.goofish.com/item?id=1', 'text': 'https://www.goofish.com/item?id=1'}
        assert q._text(value) == 'https://www.goofish.com/item?id=1'

    def test_none_is_empty(self):
        assert q._text(None) == ''


class TestSelectCoercion:
    def test_string_passthrough(self):
        assert q._select('待上架') == '待上架'

    def test_wrapped_option(self):
        assert q._select({'name': '全新', 'id': 'optyTqpbi8'}) == '全新'

    def test_list_of_one(self):
        assert q._select([{'name': '包邮'}]) == '包邮'


class TestBooleans:
    @pytest.mark.parametrize('raw', ['包邮', '是', 'true', '1', 'y'])
    def test_shipping_true(self, raw):
        assert q._to_bool(raw, False) is True

    @pytest.mark.parametrize('raw', ['不包邮', '否', 'false', '0', 'n'])
    def test_shipping_false(self, raw):
        assert q._to_bool(raw, True) is False

    def test_empty_uses_default(self):
        assert q._to_bool('', True) is True
        assert q._to_bool(None, False) is False

    def test_unknown_uses_default(self):
        assert q._to_bool('待定', True) is True


class TestPrice:
    def test_strips_currency_symbols(self):
        assert q._number_text('¥39.00') == '39.00'

    def test_number(self):
        assert q._number_text(39) == '39'


class TestAttachments:
    def test_filters_items_without_token(self):
        raw = [
            {'file_token': 'abc', 'name': '01.jpg'},
            {'name': 'broken.jpg'},
            'not-a-dict',
        ]
        assert [a['file_token'] for a in q._attachments(raw)] == ['abc']

    def test_non_list(self):
        assert q._attachments(None) == []
        assert q._attachments({'file_token': 'x'}) == []


class TestRecordToProduct:
    def _sample(self, **override):
        fields = {
            q.FIELD_TITLE: '匠品眉笔',
            q.FIELD_PRICE: 39,
            q.FIELD_CONDITION: {'name': '全新'},
            q.FIELD_CATEGORY: '眉笔',
            q.FIELD_SHIPPING: '包邮',
            q.FIELD_DESCRIPTION: '描述文本',
            q.FIELD_URL: {'link': 'https://www.goofish.com/item?id=1', 'text': 'https://www.goofish.com/item?id=1'},
            q.FIELD_STATUS: '待上架',
        }
        fields.update(override)
        return _record('rec1', **fields)

    def test_maps_all_fields(self):
        product = q._record_to_product(self._sample(), with_images=False)
        assert product is not None
        assert product.title == '匠品眉笔'
        assert product.price == '39'
        assert product.condition == '全新'
        assert product.category == '眉笔'
        assert product.free_shipping is True
        assert product.record_id == 'rec1'
        assert product.product_url == 'https://www.goofish.com/item?id=1'
        assert product.source_status == '待上架'

    def test_missing_title_returns_none(self):
        assert q._record_to_product(self._sample(**{q.FIELD_TITLE: ''}), with_images=False) is None

    def test_missing_condition_falls_back_to_default(self):
        product = q._record_to_product(self._sample(**{q.FIELD_CONDITION: None}), with_images=False)
        assert product.condition == q.DEFAULT_CONDITION

    def test_no_images_when_disabled(self):
        record = self._sample(**{q.FIELD_IMAGES: [{'file_token': 't1', 'name': '01.jpg'}]})
        product = q._record_to_product(record, with_images=False)
        assert product.images == []


class TestStatusFilter:
    def test_only_pending_status_enters_queue(self, monkeypatch):
        records = [
            _record('r1', **{q.FIELD_TITLE: 'A', q.FIELD_PRICE: 10, q.FIELD_STATUS: '待上架'}),
            _record('r2', **{q.FIELD_TITLE: 'B', q.FIELD_PRICE: 20, q.FIELD_STATUS: '已上架'}),
            _record('r3', **{q.FIELD_TITLE: 'C', q.FIELD_PRICE: 30, q.FIELD_STATUS: '已跳过'}),
        ]
        monkeypatch.setattr(q, '_client', lambda: type('C', (), {'get_all_records': lambda self: records})())
        pending = q.load_pending_products(with_images=False)
        assert [p.title for p in pending] == ['A']

    def test_summary_covers_all_statuses(self, monkeypatch):
        records = [
            _record('r1', **{q.FIELD_TITLE: 'A', q.FIELD_PRICE: 10, q.FIELD_STATUS: '待上架'}),
            _record('r2', **{q.FIELD_TITLE: 'B', q.FIELD_PRICE: 20, q.FIELD_STATUS: '已上架'}),
        ]
        monkeypatch.setattr(q, '_client', lambda: type('C', (), {'get_all_records': lambda self: records})())
        rows = q.list_queue_summary()
        assert [r['status'] for r in rows] == ['待上架', '已上架']


class TestLookups:
    def _patch(self, monkeypatch, records):
        monkeypatch.setattr(q, '_client', lambda: type('C', (), {'get_all_records': lambda self: records})())

    def test_by_title_exact(self, monkeypatch):
        self._patch(monkeypatch, [
            _record('r1', **{q.FIELD_TITLE: '匠品眉笔'}),
            _record('r2', **{q.FIELD_TITLE: '匠品眉笔 栗色'}),
        ])
        product = q.load_product_by_title('匠品眉笔 栗色', with_images=False)
        assert product and product.record_id == 'r2'

    def test_by_keyword_substring(self, monkeypatch):
        self._patch(monkeypatch, [_record('r1', **{q.FIELD_TITLE: '匠品女士丝滑眉笔'})])
        product = q.load_product_by_keyword('丝滑', with_images=False)
        assert product and product.record_id == 'r1'

    def test_by_title_missing(self, monkeypatch):
        self._patch(monkeypatch, [_record('r1', **{q.FIELD_TITLE: 'A'})])
        assert q.load_product_by_title('不存在') is None


class TestMissingConfig:
    def test_raises_when_table_not_configured(self, monkeypatch):
        monkeypatch.setattr(q, 'GOOFISH_QUEUE_APP_TOKEN', '')
        with pytest.raises(RuntimeError, match='GOOFISH_QUEUE'):
            q._client()
