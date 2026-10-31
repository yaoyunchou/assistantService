/**
 * 拼多多 ERP —— 店铺商品「下架」（单个 / 批量）
 * 页面：https://mms.pinduoduo.com/erp/goods/platform-goods
 *
 * 由 Python 注入（`src/spider/pinduoduo/flows/manage_goods.py`）：
 *   window.__PDD_OFFSALE_IDS      必填，目标商品ID数组（平台商品ID，如 1014468726352）
 *   window.__PDD_OFFSALE_CONFIRM  是否真正提交，默认 false（false 时只定位不点击）
 *   window.__PDD_OFFSALE_SHOPS    可选，店铺名数组；给了就只在该店铺的行里找
 *   window.__PDD_OFFSALE_MAX      单次最多处理几个，默认 20（防跑飞）
 *
 * ── 实测记录（2026-10-29，ERP 商品管理页）──────────────────────
 * 行结构：tbody tr，行文本含「店铺名 … ID:1014468726352 … 在售中 编辑 多店铺铺货 上架 下架」
 * 下架链接： <a data-testid="beast-core-button-link"><span>下架</span></a>
 * 上架链接：同结构但带 disabled=""（在售时「上架」不可点，可用于判断当前状态）
 * 确认弹窗： [data-testid="beast-core-modal"] 文本「是否下架? 确认下架后…」
 * 确认按钮： [data-testid="beast-core-modal-ok-button"]
 * 取消按钮： [data-testid="beast-core-modal-close-button"]
 *
 * ── 安全约定 ─────────────────────────────────────────────────
 *  1. CONFIRM=false → 只做定位演练（dryRun），绝不点击「下架」
 *  2. 只点「行内」的「下架」，绝不点顶部「批量上下架」（那是全选语义，风险高）
 *  3. 找不到目标行 → 返回 skipped，**绝不就近点一个**
 *  4. 只认「是否下架」这个弹窗；弹窗文案不符则不点确认（防止误确认别的操作）
 *  5. 每个商品独立「搜索→定位→确认→等结果」，失败即停该条，不重试、不连环点
 *  6. 每个商品先用「商品名称或ID」搜索框精确定位，避免翻页时误点同页其他商品
 */
(async () => {
  const log = [];
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  const rawIds = window.__PDD_OFFSALE_IDS;
  const ids = Array.isArray(rawIds)
    ? rawIds.map((x) => String(x || '').trim()).filter(Boolean)
    : [];
  const confirm = window.__PDD_OFFSALE_CONFIRM === true;
  const shopFilter = Array.isArray(window.__PDD_OFFSALE_SHOPS)
    ? window.__PDD_OFFSALE_SHOPS.map((s) => String(s || '').trim()).filter(Boolean)
    : [];
  const maxCount = Number(window.__PDD_OFFSALE_MAX) > 0 ? Number(window.__PDD_OFFSALE_MAX) : 20;

  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();

  if (!ids.length) {
    return { success: false, error: '缺少 __PDD_OFFSALE_IDS', log };
  }

  const targets = ids.slice(0, maxCount);
  const result = {
    success: true,
    dryRun: !confirm,
    requested: ids.length,
    processed: targets.length,
    offline: [],
    skipped: [],
    failed: [],
    log,
  };

  if (ids.length > maxCount) {
    log.push(`注意：请求 ${ids.length} 个，按上限只处理前 ${maxCount} 个`);
  }

  /* ── 工具函数 ───────────────────────────────────────── */

  function visible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const st = window.getComputedStyle(el);
    return st.visibility !== 'hidden' && st.display !== 'none';
  }

  /** 「商品名称或ID」搜索框（实测 placeholder 就是这个文案） */
  function findSearchInput() {
    const inputs = Array.from(document.querySelectorAll('input')).filter(
      (i) => (i.type || 'text') === 'text' && !i.readOnly && visible(i)
    );
    return (
      inputs.find((i) => (i.placeholder || '').includes('商品名称或ID')) ||
      inputs.find((i) => (i.placeholder || '').includes('商品')) ||
      null
    );
  }

  function findQueryButton() {
    return (
      Array.from(document.querySelectorAll('button')).find(
        (b) => norm(b.innerText) === '查询' && visible(b)
      ) || null
    );
  }

  /** 用搜索框精确筛出单个商品；成功返回 true。
   *  React 受控组件必须用原生 value setter 才能触发 onChange。 */
  async function searchGoods(goodsId) {
    const input = findSearchInput();
    if (!input) return false;
    input.focus();
    const setter = Object.getOwnPropertyDescriptor(
      window.HTMLInputElement.prototype, 'value'
    ).set;
    setter.call(input, goodsId);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    await sleep(400);
    const btn = findQueryButton();
    if (!btn) return false;
    btn.click();
    // 等表格刷新：轮询到「只剩目标行」或超时
    const t0 = Date.now();
    while (Date.now() - t0 < 12000) {
      const trs = Array.from(document.querySelectorAll('tbody tr'));
      if (trs.length > 0 && trs.length <= 3) {
        const hit = trs.some((tr) => (tr.innerText || '').includes(goodsId));
        if (hit) return true;
      }
      await sleep(400);
    }
    return false;
  }

  /** 在整页表格里找「含该商品ID」的行；店铺筛选可选 */
  function findRow(goodsId) {
    const trs = Array.from(document.querySelectorAll('tbody tr'));
    return (
      trs.find((tr) => {
        const t = tr.innerText || '';
        // 必须精确匹配 ID:xxx 或独立出现的 ID，避免 101 命中 1014
        const idHit = new RegExp(`ID[:：]\\s*${goodsId}(?!\\d)`).test(t) || new RegExp(`(^|\\D)${goodsId}(?!\\d)`).test(t);
        if (!idHit) return false;
        if (shopFilter.length) {
          return shopFilter.some((s) => t.includes(s));
        }
        return true;
      }) || null
    );
  }

  /** 行内找指定文案的可点按钮（优先 a[data-testid]） */
  function findActionLink(row, text) {
    const cands = Array.from(row.querySelectorAll('a[data-testid="beast-core-button-link"], a, button'));
    for (const el of cands) {
      if (norm(el.innerText) !== text) continue;
      if (el.hasAttribute('disabled')) continue; // 上架在售时是 disabled
      const cls = (el.className || '').toString();
      if (cls.includes('BTN_disabled')) continue;
      if (!visible(el)) continue;
      return el;
    }
    return null;
  }

  /** 判定该行当前销售状态（在售中 / 已下架） */
  function rowStatus(row) {
    const t = row.innerText || '';
    if (t.includes('已下架') || t.includes('下架中')) return 'off';
    if (t.includes('在售')) return 'on';
    return 'unknown';
  }

  /** 等弹窗出现；返回弹窗元素或 null */
  async function waitDialog(timeoutMs = 6000) {
    const t0 = Date.now();
    while (Date.now() - t0 < timeoutMs) {
      const modals = Array.from(document.querySelectorAll('[data-testid="beast-core-modal"]'));
      const hit = modals.find((m) => visible(m) && norm(m.innerText).includes('是否下架'));
      if (hit) return hit;
      await sleep(200);
    }
    return null;
  }

  /* ── 主流程 ─────────────────────────────────────────── */

  for (const gid of targets) {
    // ── 先按 ID 精确搜索，确保只看到这一个商品 ──
    const searched = await searchGoods(gid);
    if (!searched) {
      result.skipped.push({ goodsId: gid, reason: '搜索该商品ID后未在结果中找到（可能不存在/已删除）' });
      log.push(`[跳过] ${gid}：搜索结果中未找到`);
      continue;
    }
    log.push(`[搜索成功] ${gid}：已筛出该商品`);

    const row = findRow(gid);
    if (!row) {
      result.skipped.push({ goodsId: gid, reason: '当前页未找到该商品行（可能不在本页/已被筛选）' });
      log.push(`[跳过] ${gid}：未找到行`);
      continue;
    }

    const status = rowStatus(row);
    if (status === 'off') {
      result.skipped.push({ goodsId: gid, reason: '已是下架状态' });
      log.push(`[跳过] ${gid}：已是下架状态`);
      continue;
    }

    const link = findActionLink(row, '下架');
    if (!link) {
      result.skipped.push({ goodsId: gid, reason: '行内未找到可用的「下架」按钮' });
      log.push(`[跳过] ${gid}：未找到「下架」按钮`);
      continue;
    }

    if (!confirm) {
      result.offline.push({ goodsId: gid, dryRun: true, shop: norm(row.innerText).slice(0, 40) });
      log.push(`[定位成功] ${gid}：找到「下架」按钮（dryRun 未点击）`);
      continue;
    }

    // ── 点击下架 ──
    link.click();
    log.push(`[点击] ${gid}：已点「下架」`);

    const dlg = await waitDialog();
    if (!dlg) {
      result.failed.push({ goodsId: gid, reason: '未出现「是否下架」确认弹窗' });
      log.push(`[失败] ${gid}：未出现确认弹窗`);
      continue;
    }

    const okBtn = dlg.querySelector('[data-testid="beast-core-modal-ok-button"]');
    if (!okBtn) {
      result.failed.push({ goodsId: gid, reason: '弹窗内未找到确认按钮' });
      log.push(`[失败] ${gid}：弹窗无确认按钮`);
      // 关掉弹窗，避免影响后续
      const cancel = dlg.querySelector('[data-testid="beast-core-modal-close-button"]');
      if (cancel) cancel.click();
      await sleep(600);
      continue;
    }

    okBtn.click();
    log.push(`[确认] ${gid}：已点确认`);
    await sleep(2500);

    // 校验结果：再看这一行状态是否变成已下架
    const rowAfter = findRow(gid);
    const stAfter = rowAfter ? rowStatus(rowAfter) : 'unknown';
    if (stAfter === 'off') {
      result.offline.push({ goodsId: gid, shop: norm((rowAfter || row).innerText).slice(0, 40), verified: true });
      log.push(`[成功] ${gid}：状态已变为下架`);
    } else {
      // 状态判定失败但操作可能已成功（列表未刷新）；记为 unverified 而非 failed
      result.offline.push({ goodsId: gid, verified: false, statusAfter: stAfter });
      log.push(`[已完成待核] ${gid}：已确认提交，但页面状态未即时刷新（status=${stAfter}）`);
    }
  }

  if (result.failed.length) {
    result.success = false;
  }
  return result;
})()
