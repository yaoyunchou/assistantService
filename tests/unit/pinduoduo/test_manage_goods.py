"""店铺商品下架执行器单测。

锁定「不该下架时绝不动手」的规则 —— 下架不可逆，这些断言是最后一道防线。
用假 page 对象模拟 Playwright，不启动浏览器。
"""
from __future__ import annotations

import pytest

from spider.pinduoduo.flows import manage_goods as mg


class FakePage:
    """最小 Playwright Page 替身：只实现 run_offsale 用到的接口。"""

    def __init__(self, url='', body='', eval_result=None):
        self.url = url
        self._body = body
        self._eval_result = eval_result if eval_result is not None else {'success': True, 'offline': [], 'log': []}
        self.goto_calls = []
        self.eval_calls = []

    def goto(self, url, **kw):
        self.goto_calls.append(url)
        self.url = url

    def wait_for_timeout(self, ms):
        pass

    def inner_text(self, sel):
        return self._body

    def evaluate(self, script, arg=None):
        self.eval_calls.append((script, arg))
        return self._eval_result


@pytest.fixture(autouse=True)
def _clear_shop_whitelist(monkeypatch):
    """默认测试里白名单为空（不限店铺），个别用例自行覆盖。"""
    monkeypatch.setattr(mg.Config, 'PINDUODUO_GOODS_SYNC_ALLOWED_SHOPS', '', raising=False)
    monkeypatch.setattr(mg.Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 20, raising=False)
    monkeypatch.setattr(mg.Config, 'PINDUODUO_GOODS_SYNC_APPLY', False, raising=False)


def _target(gid='1014468726352', shop='大鱼精选数码'):
    return {'goods_id': gid, 'shop': shop, 'name': '测试商品'}


# ── 前置校验 ────────────────────────────────────────────────
class TestPrecheck:
    def test_apply_switch_off_blocks_real_run(self):
        """开关关闭时「实跑」必须被拒，演练要放行。"""
        r = mg.precheck([_target()], confirm=True)
        assert r['ok'] is False
        assert 'PINDUODUO_GOODS_SYNC_APPLY' in r['error']

    def test_dry_run_allowed_when_switch_off(self):
        r = mg.precheck([_target()], confirm=False)
        assert r['ok'] is True
        assert len(r['usable']) == 1

    def test_shop_whitelist_blocks(self):
        r = mg.precheck([_target(shop='其它店')], confirm=False, allowed=['大鱼精选数码'])
        assert r['ok'] is True
        assert len(r['usable']) == 0
        assert r['blocked'][0]['reason'].startswith('店铺不在白名单')

    def test_shop_whitelist_allows(self):
        r = mg.precheck([_target(shop='大鱼精选数码')], confirm=False, allowed=['大鱼精选数码'])
        assert len(r['usable']) == 1

    def test_empty_whitelist_means_all_shops(self):
        r = mg.precheck([_target(shop='任意店')], confirm=False, allowed=[])
        assert len(r['usable']) == 1

    def test_missing_goods_id_blocked(self):
        r = mg.precheck([{'shop': 'S', 'goods_id': ''}], confirm=False)
        assert len(r['usable']) == 0
        assert '缺少 goods_id' in r['blocked'][0]['reason']

    def test_duplicate_ids_deduped(self):
        r = mg.precheck([_target(), _target()], confirm=False)
        assert len(r['usable']) == 1
        assert r['blocked'][0]['reason'] == '重复的商品ID'

    def test_over_limit_rejected_not_truncated(self, monkeypatch):
        """超上限要整体拒绝，而不是悄悄只跑前 N 个 —— 隐式截断会误导判断。"""
        monkeypatch.setattr(mg.Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 2, raising=False)
        targets = [_target(gid=str(1000 + i)) for i in range(3)]
        r = mg.precheck(targets, confirm=False)
        assert r['ok'] is False
        assert '超过单次上限' in r['error']

    def test_exactly_at_limit_passes(self, monkeypatch):
        monkeypatch.setattr(mg.Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 2, raising=False)
        targets = [_target(gid=str(1000 + i)) for i in range(2)]
        r = mg.precheck(targets, confirm=False)
        assert r['ok'] is True


# ── 执行流程 ────────────────────────────────────────────────
class TestRunOffSale:
    def test_blocks_when_login_form(self):
        """登录页上不能瞎点，必须直接失败。"""
        page = FakePage(url='', body='请使用拼多多APP扫码登录 账号登录')
        r = mg.run_offsale(page, [_target()], confirm=False)
        assert r['success'] is False
        assert '未登录' in r['error']
        assert page.eval_calls == []  # 没注入脚本

    def test_blocks_when_table_missing(self):
        """看不到商品表格就不动，避免在未知页面乱点。"""
        page = FakePage(url='', body='一些无关内容')
        r = mg.run_offsale(page, [_target()], confirm=False)
        assert r['success'] is False
        assert '未能确认' in r['error']

    def test_proceeds_when_table_visible_even_if_word_login_present(self):
        """回归：页面里出现「扫码/登录」字样不代表未登录（可能只是帮助入口），
        只要能看到商品表格就应继续。"""
        page = FakePage(url=mg.GOODS_PAGE_URL, body='商品信息 销售状态 下架 如需帮助请扫码登录查看教程')
        r = mg.run_offsale(page, [_target()], confirm=False)
        assert page.eval_calls != []
        assert r.get('error') != '拼多多 ERP 未登录（页面出现登录表单），请先在助手内扫码登录后再执行'

    def test_navigates_to_goods_page(self):
        page = FakePage(url='', body='商品信息 销售状态')
        r = mg.run_offsale(page, [_target()], confirm=False)
        assert mg.GOODS_PAGE_URL in page.goto_calls
        assert r['dry_run'] is True

    def test_reuses_page_when_already_on_goods_page(self):
        page = FakePage(url=mg.GOODS_PAGE_URL, body='商品信息 销售状态')
        mg.run_offsale(page, [_target()], confirm=False)
        assert page.goto_calls == []

    def test_injects_expected_args(self):
        page = FakePage(url=mg.GOODS_PAGE_URL, body='商品信息 销售状态')
        mg.run_offsale(page, [_target()], confirm=False)
        assert len(page.eval_calls) == 1
        _, arg = page.eval_calls[0]
        assert arg['ids'] == ['1014468726352']
        assert arg['confirm'] is False
        assert arg['shops'] == ['大鱼精选数码']
        assert 'PDD_OFFSALE' in arg['source']  # 脚本正文被传入

    def test_confirm_true_passes_through(self, monkeypatch):
        monkeypatch.setattr(mg.Config, 'PINDUODUO_GOODS_SYNC_APPLY', True, raising=False)
        page = FakePage(url=mg.GOODS_PAGE_URL, body='商品信息 销售状态')
        mg.run_offsale(page, [_target()], confirm=True)
        _, arg = page.eval_calls[0]
        assert arg['confirm'] is True

    def test_merge_script_result(self):
        page = FakePage(
            url=mg.GOODS_PAGE_URL, body='商品信息 销售状态',
            eval_result={'success': True, 'offline': [{'goodsId': '1', 'verified': True}],
                         'skipped': [], 'failed': [], 'log': ['ok']},
        )
        r = mg.run_offsale(page, [_target()], confirm=False)
        assert r['success'] is True
        assert len(r['offline']) == 1
        assert 'ok' in r['log']

    def test_all_blocked_returns_error(self):
        page = FakePage(url=mg.GOODS_PAGE_URL, body='商品信息 销售状态')
        r = mg.run_offsale(page, [_target(shop='其它店')], confirm=False, allowed=['大鱼精选数码'])
        assert r['success'] is False
        assert '没有可执行' in r['error']
        assert page.eval_calls == []

    def test_exception_captured(self):
        class Boom(FakePage):
            def evaluate(self, *a, **kw):
                raise RuntimeError('页面崩了')

        page = Boom(url=mg.GOODS_PAGE_URL, body='商品信息 销售状态')
        r = mg.run_offsale(page, [_target()], confirm=False)
        assert r['success'] is False
        assert '页面崩了' in r['error']


# ── 摘要 ────────────────────────────────────────────────────
class TestSummarize:
    def test_dry_run_label(self):
        s = mg.summarize({'apply': False, 'offline': [{'goodsId': '1', 'dryRun': True}],
                          'skipped': [], 'failed': [], 'blocked': []})
        assert '演练' in s

    def test_apply_label(self):
        s = mg.summarize({'apply': True, 'offline': [{'goodsId': '1', 'verified': True}],
                          'skipped': [], 'failed': [], 'blocked': []})
        assert '实跑' in s
        assert '下架成功 1' in s

    def test_includes_error(self):
        s = mg.summarize({'apply': True, 'error': '开关未开', 'offline': [],
                          'skipped': [], 'failed': [], 'blocked': []})
        assert '开关未开' in s


# ── 脚本文件本身 ────────────────────────────────────────────
class TestScriptContent:
    def test_script_file_exists_and_loads(self):
        src = mg._load_script()
        assert 'PDD_OFFSALE' in src
        assert 'beast-core-modal-ok-button' in src

    def test_script_never_clicks_bulk_button(self):
        """回归：脚本必须只点行内「下架」，不能碰顶部「批量上下架」。"""
        src = mg._load_script()
        assert '批量上下架' not in src

    def test_script_requires_dialog_text_before_confirm(self):
        """回归：必须核对弹窗文本含「是否下架」，防止误确认其他操作。"""
        src = mg._load_script()
        assert '是否下架' in src

    def test_script_searches_by_id_first(self):
        """回归：必须先按商品ID搜索再定位，避免翻页误点同页其它商品。"""
        src = mg._load_script()
        assert 'searchGoods' in src
        assert '商品名称或ID' in src

    def test_script_uses_native_value_setter(self):
        """回归：React 受控输入必须用原生 setter 触发 onChange，否则搜索无效。"""
        src = mg._load_script()
        assert 'HTMLInputElement.prototype' in src
        assert "'input'" in src
