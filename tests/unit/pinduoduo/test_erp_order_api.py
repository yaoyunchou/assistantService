"""单元测试：拼多多 ERP 订单同源 fetch 映射与 DOM 兜底逻辑。"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from spider.pinduoduo import erp_audit, erp_order_api


def _sample_order(**overrides):
    base = {
        'orderId': 123382648386,
        'orderSn': 'FH261031195182648386',
        'decryptPlatformOrderSn': '261031-445875514893656',
        'mallId': 293945707,
        'mallName': '大鱼精选数码',
        'orderStatus': 'WAIT_CHECK',
        'finalStatus': 'WAIT_CHECK',
        'orderAmount': 1480,
        'payAmount': 1180,
        'isPrintTracking': True,
        'shippingName': '极兔速递',
        'trackingNumber': 'JT123456789',
        'shippingTime': '2026-12-23 10:15:00',
        'orderGoodsList': [
            {
                'goodsName': '乐沙儿麦香小麻花',
                'skuName': '麦香小麻花400g',
                'goodsNumber': 2,
                'imageUrl': 'https://img.pddpic.com/a/b.jpeg?imageMogr2/thumbnail/100x',
            }
        ],
    }
    base.update(overrides)
    return base


def test_map_audit_item_to_row():
    row = erp_order_api.map_audit_item_to_row(_sample_order())
    assert row['orderNo'] == '261031-445875514893656'
    assert row['shopName'] == '大鱼精选数码'
    assert row['actualAmount'] == '¥14.80'
    assert len(row['goods']) == 1
    g = row['goods'][0]
    assert g['imgSrc'] == 'https://img.pddpic.com/a/b.jpeg'
    assert g['title'] == '乐沙儿麦香小麻花'
    assert g['spec'] == '麦香小麻花400g'
    assert g['qty'] == 2


def test_fetch_delivering_list_uses_checked_status():
    """待发货页列表是已审核待打印（CHECKED），不是历史 WAIT_SHIP。"""
    fake_page = MagicMock()
    fake_page.evaluate.return_value = {
        'ok': True,
        'items': [_sample_order(orderStatus='CHECKED', finalStatus='CHECKED', isPrintTracking=False)],
        'total': 1,
        'pages': 1,
        'errors': [],
    }
    res = erp_order_api.fetch_delivering_list_via_api(fake_page)
    payload = fake_page.evaluate.call_args[0][1]['basePayload']
    assert payload['orderStatus'] == 'CHECKED'
    assert res['ok'] is True
    assert res['count'] == 1


def test_map_delivering_item_to_row():
    row = erp_order_api.map_delivering_item_to_row(_sample_order())
    assert row['orderNo'] == '261031-445875514893656'
    assert row['goods'][0]['qty'] == 2
    assert 'rawText' not in row['goods'][0]


def test_map_delivered_item_to_row():
    row = erp_order_api.map_delivered_item_to_row(_sample_order(orderStatus='SHIPPED'))
    assert row['orderNo'] == '261031-445875514893656'
    assert row['erpOrderNo'] == 'FH261031195182648386'
    assert row['express'] == '极兔速递 JT123456789'
    assert row['printStatus'] == '已打印快递单'
    assert row['shippingTime'] == '2026-12-23 10:15:00'
    assert row['actualAmount'] == '¥14.80'


def test_map_audit_amount_uses_merchant_receive_not_buyer_pay():
    """平台优惠由平台补给商家：实收用 orderAmount，不用买家实付 payAmount。"""
    row = erp_order_api.map_audit_item_to_row(_sample_order(
        goodsAmount=6742,
        orderAmount=6742,
        payAmount=5242,
        platformDiscount=1500,
        sellerDiscount=0,
    ))
    assert row['actualAmount'] == '¥67.42'


def test_map_audit_amount_falls_back_to_pay_amount():
    row = erp_order_api.map_audit_item_to_row(_sample_order(orderAmount=None, payAmount=1180))
    assert row['actualAmount'] == '¥11.80'


def test_is_fetch_api_enabled(monkeypatch):
    monkeypatch.delenv('PINDUODUO_ERP_USE_FETCH_API', raising=False)
    assert erp_order_api.is_fetch_api_enabled() is True
    monkeypatch.setenv('PINDUODUO_ERP_USE_FETCH_API', '0')
    assert erp_order_api.is_fetch_api_enabled() is False
    monkeypatch.setenv('PINDUODUO_ERP_USE_FETCH_API', 'false')
    assert erp_order_api.is_fetch_api_enabled() is False
    monkeypatch.setenv('PINDUODUO_ERP_USE_FETCH_API', '1')
    assert erp_order_api.is_fetch_api_enabled() is True


def test_fetch_delivered_today_filters_by_date():
    fake_page = MagicMock()
    fake_page.evaluate.return_value = {
        'ok': True,
        'items': [
            _sample_order(orderId=1, shippingTime='2026-12-23 09:00:00'),
            _sample_order(orderId=2, shippingTime='2026-12-22 23:59:59'),
        ],
        'total': 2,
        'pages': 1,
        'errors': [],
    }
    res = erp_order_api.fetch_delivered_today_printed_via_api(
        fake_page, only_printed=True, today_str='2026-12-23'
    )
    assert res['ok'] is True
    assert res['count'] == 1
    assert res['rows'][0]['shippingTime'] == '2026-12-23 09:00:00'
    # Verify stopBeforeDate and throttleMs were passed to page.evaluate
    args = fake_page.evaluate.call_args[0][1]
    assert args['stopBeforeDate'] == '2026-12-23'
    assert 200 <= args['throttleMs'] <= 400


def test_fetch_pending_audit_rows_uses_fetch_first():
    fake_page = MagicMock()
    fake_page.url = 'https://mms.pinduoduo.com/erp/order/audit'
    fake_page.evaluate.return_value = {
        'ok': True,
        'items': [_sample_order()],
        'total': 1,
        'pages': 1,
        'errors': [],
    }
    with patch.object(erp_audit, '_open_audit_page', return_value=None) as m_open, \
         patch.object(erp_audit, '_wait_audit_table') as m_wait:
        res = erp_audit.fetch_pending_audit_rows(fake_page)

    m_open.assert_called_once()
    m_wait.assert_not_called()
    assert res['success'] is True
    assert res['source'] == 'erp_fetch_api'
    assert len(res['rows']) == 1


def test_fetch_pending_audit_rows_falls_back_to_dom_on_fetch_error():
    fake_page = MagicMock()
    fake_page.url = 'https://mms.pinduoduo.com/erp/order/audit'
    fake_page.context = MagicMock()

    def _side_effect(script, args):
        if script == erp_order_api._FETCH_ORDERS_JS:
            return {'ok': False, 'items': [], 'errors': ['page1: HTTP 403']}
        return {'ok': True, 'count': 1, 'rows': [{'orderNo': 'DOM-1', 'goods': []}], 'log': []}

    fake_page.evaluate.side_effect = _side_effect
    with patch.object(erp_audit, '_open_audit_page', return_value=None), \
         patch.object(erp_audit, '_wait_audit_table', return_value=None) as m_wait:
        res = erp_audit.fetch_pending_audit_rows(fake_page)

    m_wait.assert_called_once()
    assert res['success'] is True
    assert res['rows'][0]['orderNo'] == 'DOM-1'
