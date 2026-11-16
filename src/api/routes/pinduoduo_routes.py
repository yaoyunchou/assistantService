"""
拼多多助手 API
"""
import json
from datetime import datetime
from flask import Blueprint, request, jsonify
from flasgger import swag_from
from api.routes.context import get_browser_pool
from utils.logger import get_logger

routes_logger = get_logger('Routes')
bp = Blueprint('pinduoduo', __name__, url_prefix='/api/pinduoduo')


@bp.route('/status', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '获取拼多多最后执行状态',
    'responses': {200: {'description': '状态'}, 500: {'description': '浏览器池未初始化'}}
})
def pinduoduo_get_status():
    """获取拼多多最后执行状态"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500
        from spider.pinduoduo.client import PinduoduoClient
        status_data = pool.execute(
            lambda page: PinduoduoClient(page=page).get_last_execution_status(),
            timeout=30
        )
        return jsonify({'success': True, **status_data}), 200
    except Exception as e:
        routes_logger.error(f"获取拼多多状态异常: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'服务器内部错误: {str(e)}'}), 500


@bp.route('/login', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '启动拼多多登录，返回二维码',
    'responses': {200: {'description': '二维码或已登录'}, 500: {'description': '失败'}}
})
def pinduoduo_start_login():
    """启动拼多多登录流程，返回二维码"""
    try:
        routes_logger.info("[PinduoduoLogin] 开始处理登录请求")
        pool = get_browser_pool()
        if not pool:
            routes_logger.error("[PinduoduoLogin] 浏览器池未初始化")
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500
        body = request.get_json(silent=True) or {}
        force = body.get('force', True)
        if force is False or force == 0 or force == '0':
            force = False
        else:
            force = bool(force)
        refresh = body.get('refresh', False)
        if refresh is False or refresh == 0 or refresh == '0':
            refresh = False
        else:
            refresh = bool(refresh)

        try:
            if not refresh:
                pool.ensure_visible(timeout=25.0)
        except Exception as e:
            routes_logger.warning("[PinduoduoLogin] ensure_visible: %s", e)

        from spider.pinduoduo.client import PinduoduoClient
        routes_logger.info("[PinduoduoLogin] 获取浏览器页面 force=%s refresh=%s", force, refresh)

        def _run(page):
            return PinduoduoClient(page=page).show_login_qrcode(
                force_relogin=force and not refresh,
                refresh_qrcode=refresh,
            )

        exec_timeout = 20 if refresh else 120
        qrcode_data = pool.execute(_run, timeout=exec_timeout)
        if isinstance(qrcode_data, dict) and qrcode_data.get('account_login_error'):
            return jsonify({
                'success': False,
                'account_login': True,
                'error': qrcode_data['account_login_error'],
            }), 200
        if qrcode_data == "ALREADY_LOGGED_IN":
            return jsonify({
                'success': True,
                'already_logged_in': True,
                'account_login': True,
                'message': '已使用账号登录',
            }), 200
        if not qrcode_data:
            return jsonify({
                'success': False,
                'error': '未能打开登录页或截取二维码；请查看助手弹出的 Chromium 窗口，或稍后重试（勿与「刷新列表」同时点）',
            }), 500
        return jsonify({
            'success': True,
            'already_logged_in': False,
            'qrcode': qrcode_data,
            'message': '请使用拼多多APP扫描二维码'
        }), 200
    except Exception as e:
        error_msg = str(e)
        error_type = type(e).__name__
        routes_logger.error(f"[PinduoduoLogin] 启动拼多多登录异常: {error_type}: {error_msg}", exc_info=True)
        return jsonify({'success': False, 'error': f'服务器内部错误: {error_type}: {error_msg}'}), 500


@bp.route('/login_audit', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '查看账号密码登录审计（次数统计，用于排查风控）',
    'responses': {200: {'description': '审计结果'}}
})
def pinduoduo_login_audit():
    """查看账号密码登录的审计记录与今日节流状态。

    Query:
        days: 统计最近多少天，默认 7
        limit: 返回的原始事件条数上限，默认 50
    """
    from flask import request
    from spider.pinduoduo import login_audit

    try:
        days = max(1, min(90, int(request.args.get('days', 7))))
    except (TypeError, ValueError):
        days = 7
    try:
        limit = max(0, min(500, int(request.args.get('limit', 50))))
    except (TypeError, ValueError):
        limit = 50

    try:
        summary = login_audit.summarize(days=days)
        gate = login_audit.check_login_allowed()
        events = login_audit.read_events(limit=limit) if limit else []
        return jsonify({
            'success': True,
            'summary': summary,
            'gate': gate,
            'recent_events': events,
        }), 200
    except Exception as e:
        routes_logger.error("读取登录审计失败: %s", e, exc_info=True)
        return jsonify({'success': False, 'error': f'读取登录审计失败: {e}'}), 500


@bp.route('/check_login_complete', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '检查拼多多登录是否完成',
    'responses': {200: {'description': '登录状态'}, 500: {'description': '浏览器池未初始化'}}
})
def pinduoduo_check_login():
    """检查拼多多登录是否完成"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500
        from spider.pinduoduo.client import PinduoduoClient
        # 单次内最多等约 12s（含「已扫码待确认」等待）；前端约 2s 一轮轮询
        logged_in = pool.execute(
            lambda page: PinduoduoClient(page=page).check_login_complete(timeout=12),
            timeout=50
        )
        routes_logger.info(f"[PinduoduoCheckLogin] 登录状态检查结果: {logged_in}")
        return jsonify({
            'success': True,
            'logged_in': logged_in,
            'message': '登录成功' if logged_in else '等待扫码'
        }), 200
    except Exception as e:
        routes_logger.error(f"检查拼多多登录状态异常: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'服务器内部错误: {str(e)}'}), 500


@bp.route('/logout', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '拼多多不提供自动清除，缓存问题请手动处理',
    'responses': {200: {'description': '成功'}}
})
def pinduoduo_logout():
    """拼多多登录态由浏览器缓存管理，不自动清除；如有缓存问题请手动处理 browser_data 目录"""
    try:
        return jsonify({'success': True, 'message': '拼多多不自动清除缓存，如有需要请手动处理'}), 200
    except Exception as e:
        routes_logger.error(f"拼多多 logout 异常: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/execute', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '执行拼多多自动化操作',
    'responses': {200: {'description': '执行结果'}, 500: {'description': '浏览器池未初始化'}}
})
def pinduoduo_execute():
    """执行拼多多自动化操作"""
    try:
        routes_logger.info("[PinduoduoExecute] 开始处理执行请求")
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500
        from spider.pinduoduo.client import PinduoduoClient
        result = pool.execute(
            lambda page: PinduoduoClient(page=page).execute_automation(),
            timeout=120
        )
        return jsonify(result), 200
    except Exception as e:
        routes_logger.error(f"执行拼多多自动化异常: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'服务器内部错误: {str(e)}'}), 500


@bp.route('/sync-to-feishu', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '将本地缓存的订单数据同步到飞书多维表格',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {'app_token': {'type': 'string'}, 'table_id': {'type': 'string'}}
        }
    }],
    'responses': {200: {'description': '同步结果'}, 500: {'description': '异常'}}
})
def pinduoduo_sync_to_feishu():
    """将本地缓存的订单数据同步到飞书多维表格"""
    try:
        from utils.path_helper import get_safe_data_path
        from spider.pinduoduo.feishutable import sync_orders_to_feishu
        cache_path = get_safe_data_path('cache/pinduoduo_orders_recent.json')
        if not cache_path.exists():
            return jsonify({
                'success': False,
                'message': '本地暂无订单缓存，请先点击「同步订单」获取数据'
            }), 200
        with open(cache_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        orders = data.get('data', {}).get('result', {}).get('pageItems', [])
        if not orders:
            return jsonify({
                'success': True,
                'message': '缓存中无订单数据',
                'success_count': 0, 'fail_count': 0, 'create_count': 0, 'update_count': 0, 'total_count': 0
            }), 200
        body = request.get_json(silent=True) or {}
        from config import Config
        app_token = body.get('app_token') or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id = body.get('table_id') or 'tblpV1RrhyUAzfSy'
        result = sync_orders_to_feishu(orders, app_token=app_token, table_id=table_id)
        return jsonify({
            'success': result.get('success', False),
            'message': result.get('message', ''),
            'success_count': result.get('success_count', 0),
            'fail_count': result.get('fail_count', 0),
            'create_count': result.get('create_count', 0),
            'update_count': result.get('update_count', 0),
            'total_count': result.get('total_count', 0)
        }), 200
    except Exception as e:
        routes_logger.error(f"同步订单到飞书异常: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/feishu/cleanup-empty-order-sn', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '删除飞书表中无「订单号」的记录',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'app_token': {'type': 'string'},
                'table_id': {'type': 'string'},
            }
        }
    }],
    'responses': {200: {'description': '删除结果'}}
})
def pinduoduo_feishu_cleanup_empty_order_sn():
    """调用飞书接口批量删除「订单号」为空的行。"""
    try:
        from config import Config
        from spider.pinduoduo.feishutable import delete_feishu_rows_without_order_sn
        body = request.get_json(silent=True) or {}
        app_token = body.get('app_token') or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id = body.get('table_id') or Config.PINDUODUO_FEISHU_TABLE_ID
        result = delete_feishu_rows_without_order_sn(app_token, table_id)
        return jsonify(result), 200
    except Exception as e:
        routes_logger.error(f"清理飞书无订单号记录异常: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e), 'deleted_count': 0}), 500


@bp.route('/sync-order-addresses', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '检查飞书前几条缺手机号则打开订单列表并执行地址补全脚本',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'app_token': {'type': 'string'},
                'table_id': {'type': 'string'},
                'view_id': {'type': 'string', 'description': '与多维表格 URL 中 view= 一致'},
                'top_n': {'type': 'integer', 'default': 3},
            }
        }
    }],
    'responses': {200: {'description': '执行结果'}, 500: {'description': '浏览器池异常'}}
})
def pinduoduo_sync_order_addresses():
    """在飞书表中翻页查找最多 N 条「有订单号且无手机号」的记录，再进入订单列表补全地址。"""
    try:
        from config import Config
        from spider.pinduoduo.order_address_sync import sync_order_addresses_from_feishu_top_records
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500
        body = request.get_json(silent=True) or {}
        app_token = body.get('app_token') or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id = body.get('table_id') or Config.PINDUODUO_FEISHU_TABLE_ID
        top_n = body.get('top_n')
        if top_n is None:
            top_n = 3
        try:
            top_n = int(top_n)
        except (TypeError, ValueError):
            top_n = 3
        top_n = max(1, min(top_n, 50))
        view_id = body.get('view_id')
        if view_id is not None and view_id == '':
            view_id = None

        result = pool.execute(
            lambda page: sync_order_addresses_from_feishu_top_records(
                page,
                app_token=app_token,
                table_id=table_id,
                top_n=top_n,
                view_id=view_id,
            ),
            timeout=300,
        )
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error(f"同步 PDD 订单地址异常: {e}", exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/sync-erp-orders', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': 'ERP 全部订单表抓取并同步到飞书（平台订单号去重）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'app_token': {'type': 'string'},
                'table_id': {'type': 'string'},
                'scroll_max_steps': {'type': 'integer'},
                'scroll_pause_ms': {'type': 'integer'},
            },
        },
    }],
    'responses': {200: {'description': '执行结果'}, 500: {'description': '浏览器池异常'}},
})
def pinduoduo_sync_erp_orders():
    """打开 mms ERP 全部订单页，执行 pdd-erp-order-all-table.js，写入 Config 指定的 ERP 飞书表。"""
    try:
        from config import Config
        from spider.pinduoduo.erp_order_sync import sync_erp_orders_to_feishu

        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        body = request.get_json(silent=True) or {}
        app_token = body.get('app_token') or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id = body.get('table_id') or Config.PINDUODUO_ERP_FEISHU_TABLE_ID
        scroll_max_steps = body.get('scroll_max_steps')
        scroll_pause_ms = body.get('scroll_pause_ms')
        if scroll_max_steps is not None:
            try:
                scroll_max_steps = int(scroll_max_steps)
            except (TypeError, ValueError):
                scroll_max_steps = None
        if scroll_pause_ms is not None:
            try:
                scroll_pause_ms = int(scroll_pause_ms)
            except (TypeError, ValueError):
                scroll_pause_ms = None

        result = pool.execute(
            lambda page: sync_erp_orders_to_feishu(
                page,
                app_token=app_token,
                table_id=table_id,
                scroll_max_steps=scroll_max_steps,
                scroll_pause_ms=scroll_pause_ms,
            ),
            timeout=720,
        )
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error(f'同步 ERP 订单异常: {e}', exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/inventory-mapping/data', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '获取库存映射配置数据（商品信息列表 + 商品名称列表 + 已保存映射）',
    'responses': {200: {'description': '映射数据'}},
})
def pinduoduo_inventory_mapping_data():
    """从飞书扣减日志表读去重的商品信息，从库存信息表读商品名称，加载已保存的映射。"""
    try:
        from config import Config
        from tools.feishu.feishu_table_client import FeishuTableClient
        from spider.pinduoduo.feishutable import feishu_field_to_text
        from spider.pinduoduo.inventory_mapping import load_mappings

        app_token = (Config.PINDUODUO_FEISHU_APP_TOKEN or '').strip()
        log_table = (Config.PINDUODUO_FEISHU_INVENTORY_LOG_TABLE_ID or '').strip()
        inv_table = (Config.PINDUODUO_FEISHU_INVENTORY_INFO_TABLE_ID or '').strip()
        inv_name_field = (Config.PINDUODUO_INVENTORY_PRODUCT_NAME_FIELD or '商品名称').strip()

        if not app_token or not log_table or not inv_table:
            return jsonify({
                'success': False,
                'message': '缺少飞书配置（app_token / log_table / inv_table）',
            }), 200

        log_client = FeishuTableClient(app_token, log_table)
        inv_client = FeishuTableClient(app_token, inv_table)

        log_records = log_client.get_all_records()
        inv_records = inv_client.get_all_records()

        product_infos_seen = set()
        product_infos = []
        for rec in log_records:
            f = rec.get('fields') or {}
            info = feishu_field_to_text(f.get('商品信息')).strip()
            if info and info not in product_infos_seen:
                product_infos_seen.add(info)
                product_infos.append(info)

        product_names_seen = set()
        product_names = []
        for rec in inv_records:
            f = rec.get('fields') or {}
            name = feishu_field_to_text(f.get(inv_name_field)).strip()
            if name and name not in product_names_seen:
                product_names_seen.add(name)
                product_names.append(name)

        mappings = load_mappings()

        return jsonify({
            'success': True,
            'product_infos': sorted(product_infos),
            'product_names': sorted(product_names),
            'mappings': mappings,
        }), 200
    except Exception as e:
        routes_logger.error('获取库存映射数据异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/inventory-mapping/save', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '保存库存映射配置',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'mappings': {
                    'type': 'object',
                    'description': '商品信息→商品名称列表 的映射字典',
                },
            },
        },
    }],
    'responses': {200: {'description': '保存结果'}},
})
def pinduoduo_inventory_mapping_save():
    """保存库存映射配置到本地文件。"""
    try:
        from spider.pinduoduo.inventory_mapping import save_mappings

        body = request.get_json(silent=True) or {}
        mappings = body.get('mappings')
        if not isinstance(mappings, dict):
            return jsonify({'success': False, 'message': 'mappings 字段必须是对象'}), 400

        ok = save_mappings(mappings)
        return jsonify({
            'success': ok,
            'message': f'已保存 {len(mappings)} 条映射' if ok else '保存失败',
        }), 200
    except Exception as e:
        routes_logger.error('保存库存映射异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/inventory-sync-from-erp-feishu', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '定时逻辑：读飞书 ERP 全部店铺表，写库存信息表与扣减日志表（无需浏览器）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'app_token': {'type': 'string'},
                'erp_table_id': {'type': 'string'},
                'erp_view_id': {'type': 'string'},
                'inventory_info_table_id': {'type': 'string'},
                'inventory_log_table_id': {'type': 'string'},
                'pay_after_date': {'type': 'string'},
                'require_express': {'type': 'boolean'},
                'return_keywords': {'type': 'array', 'items': {'type': 'string'}},
                'inventory_product_name_field': {'type': 'string'},
                'stock_link_score_weights': {
                    'type': 'object',
                    'description': '库存关联分项权重：weight_char_cover / weight_symmetric_jaccard / weight_power / weight_kind',
                },
                'stock_link_match_min_score': {'type': 'integer', 'description': '0–100，≥ 则库存关联写商品名称原文，默认 80'},
            },
        },
    }],
    'responses': {200: {'description': '执行结果'}},
})
def pinduoduo_inventory_sync_from_erp_feishu():
    """读飞书多维表（ERP 订单 → 库存信息 + 扣减日志），详见 spider.pinduoduo.inventory_sync_job。"""
    try:
        from spider.pinduoduo.inventory_sync_job import run_inventory_sync_job

        body = request.get_json(silent=True) or {}
        result = run_inventory_sync_job(body if isinstance(body, dict) else {})
        code = 200 if result.get('success') else 400
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), code
    except Exception as e:
        routes_logger.error('库存飞书同步任务异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-audit/pending', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': 'ERP 待审核订单列表（抓取商品明细）',
    'responses': {200: {'description': '执行结果'}, 500: {'description': '异常'}},
})
def pinduoduo_erp_audit_pending():
    """打开审核页并执行采集脚本。"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        body = request.get_json(silent=True) or {}
        sms = body.get('scroll_max_steps')
        spm = body.get('scroll_pause_ms')
        try:
            sms = int(sms) if sms is not None else None
        except (TypeError, ValueError):
            sms = None
        try:
            spm = int(spm) if spm is not None else None
        except (TypeError, ValueError):
            spm = None

        from spider.pinduoduo import erp_audit

        result = pool.execute(
            lambda page: erp_audit.fetch_pending_audit_rows(
                page,
                scroll_max_steps=sms,
                scroll_pause_ms=spm,
            ),
            timeout=620,
        )
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('ERP 待审核列表异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-audit/locked-orders', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '获取 ERP 待审核已锁订单号（Nest 字典 lockGoods，与小程序共用）',
    'responses': {200: {'description': '单号列表'}, 500: {'description': '异常'}},
})
def pinduoduo_erp_audit_locked_orders_get():
    try:
        from spider.pinduoduo import audit_lock_store
        return jsonify(audit_lock_store.fetch_locked_order_nos()), 200
    except Exception as e:
        routes_logger.error('ERP 待审核锁单读取异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-audit/locked-orders', methods=['PUT'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '更新 ERP 待审核已锁订单号（Nest 字典 lockGoods）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'order_nos': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': '已锁平台订单号列表',
                },
                'orderNos': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': '同 order_nos',
                },
            },
        },
    }],
    'responses': {200: {'description': '更新结果'}, 400: {'description': '参数错误'}, 500: {'description': '异常'}},
})
def pinduoduo_erp_audit_locked_orders_put():
    try:
        body = request.get_json(silent=True) or {}
        order_nos = body.get('order_nos') or body.get('orderNos') or []
        if not isinstance(order_nos, list):
            return jsonify({'success': False, 'message': 'order_nos 须为数组'}), 400
        from spider.pinduoduo import audit_lock_store
        return jsonify(audit_lock_store.update_locked_order_nos(order_nos)), 200
    except Exception as e:
        routes_logger.error('ERP 待审核锁单写入异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-audit/submit', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '勾选并提交审核指定订单号',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'order_nos': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': '平台订单号列表（与 pending 返回的 orderNo 一致）；与 orderNos 二选一',
                },
                'orderNos': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': '同 order_nos',
                },
                'scroll_max_steps': {'type': 'integer'},
                'scroll_pause_ms': {'type': 'integer'},
            },
        },
    }],
    'responses': {200: {'description': '执行结果'}, 400: {'description': '参数错误'}, 500: {'description': '异常'}},
})
def pinduoduo_erp_audit_submit():
    """审核选中订单；成功后写入 SQLite 并尝试同步飞书。"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        body = request.get_json(silent=True) or {}
        order_nos = body.get('order_nos') or body.get('orderNos') or []
        if not isinstance(order_nos, list):
            return jsonify({'success': False, 'message': 'order_nos 须为数组'}), 400

        from spider.pinduoduo import audit_lock_store

        lock_check = audit_lock_store.validate_submit_order_nos(order_nos)
        skipped_locked = lock_check.get('blocked') or []
        order_nos = lock_check.get('allowed') or []
        if not order_nos:
            return jsonify({
                'success': False,
                'message': '没有可提交的订单（可能均已锁定）',
                'skipped_locked_order_nos': skipped_locked,
                'lock_source': lock_check.get('lock_source'),
            }), 400

        sms = body.get('scroll_max_steps')
        spm = body.get('scroll_pause_ms')
        try:
            sms = int(sms) if sms is not None else None
        except (TypeError, ValueError):
            sms = None
        try:
            spm = int(spm) if spm is not None else None
        except (TypeError, ValueError):
            spm = None

        from spider.pinduoduo import erp_audit

        result = pool.execute(
            lambda page: erp_audit.submit_audit_orders(
                page,
                order_nos,
                scroll_max_steps=sms,
                scroll_pause_ms=spm,
            ),
            timeout=620,
        )
        if not isinstance(result, dict):
            return jsonify({'success': False, 'message': str(result)}), 200

        out = dict(result)
        if skipped_locked:
            out['skipped_locked_order_nos'] = skipped_locked
            out['lock_source'] = lock_check.get('lock_source')
            skip_hint = f'已跳过 {len(skipped_locked)} 个已锁订单'
            out['message'] = f"{out.get('message') or ''}；{skip_hint}".lstrip('；')
        feishu_sync = None
        if result.get('success') and result.get('rows'):
            from spider.pinduoduo import audit_store
            from spider.pinduoduo.feishutable import sync_audit_events_to_feishu
            from config import Config

            chk = result.get('check_result') or []
            ok_set = {c.get('orderNo') for c in chk if c.get('ok')}
            rows_src = result['rows']
            if ok_set:
                rows_store = [
                    r for r in rows_src
                    if (r.get('orderNo') or '').strip() in ok_set
                ]
            else:
                rows_store = rows_src

            inserted = audit_store.insert_batch_from_submit_rows(rows_store)
            out['sqlite_inserted'] = len(inserted)
            tbl = (Config.PINDUODUO_ERP_AUDIT_FEISHU_TABLE_ID or '').strip()
            if inserted and tbl:
                routes_logger.info(
                    'ERP 审核：本地新增 %d 条，开始同步飞书 table=%s',
                    len(inserted), tbl,
                )
                feishu_sync = sync_audit_events_to_feishu(inserted)
                out['feishu_sync'] = feishu_sync
                routes_logger.info(
                    'ERP 审核飞书同步结果: 成功 %s / 失败 %s / 总 %s',
                    feishu_sync.get('success_count'),
                    feishu_sync.get('fail_count'),
                    feishu_sync.get('total_count'),
                )
                pairs = feishu_sync.get('record_pairs') or []
                if pairs:
                    local_ids = [p[0] for p in pairs if p[0] is not None]
                    fr_ids = [p[1] for p in pairs if p[0] is not None]
                    audit_store.mark_synced(local_ids, fr_ids)
            else:
                if inserted and not tbl:
                    routes_logger.warning(
                        'ERP 审核：本地新增 %d 条，但 PINDUODUO_ERP_AUDIT_FEISHU_TABLE_ID 未配置，跳过飞书同步',
                        len(inserted),
                    )
                out['feishu_sync'] = None

        return jsonify(out), 200
    except Exception as e:
        routes_logger.error('ERP 审核提交异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-delivering/pending-list', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '待发货页：抓取列表（虚拟滚动去重，实时，不入库）',
    'responses': {200: {'description': 'rows 为待发货订单（滚动合并后）'}},
})
def pinduoduo_erp_delivering_pending_list():
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        from spider.pinduoduo import erp_audit

        body = request.get_json(silent=True) or {}
        auto_scroll = body.get('autoScroll')
        if auto_scroll is None:
            auto_scroll = body.get('auto_scroll')
        scroll_max_steps = body.get('scrollMaxSteps', body.get('scroll_max_steps'))
        scroll_pause_ms = body.get('scrollPauseMs', body.get('scroll_pause_ms'))

        result = pool.execute(
            lambda page: erp_audit.run_delivering_list_query(
                page,
                auto_scroll=None if auto_scroll is None else bool(auto_scroll),
                scroll_max_steps=int(scroll_max_steps) if scroll_max_steps is not None else None,
                scroll_pause_ms=int(scroll_pause_ms) if scroll_pause_ms is not None else None,
            ),
            timeout=200,
        )
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('待发货列表查询异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-delivering/print-ship', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '待发货页：全选并打印快递单、打印并发货',
    'responses': {200: {'description': '执行结果'}, 500: {'description': '异常'}},
})
def pinduoduo_erp_delivering_print_ship():
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        body = request.get_json(silent=True) or {}
        sync_today_printed = body.get('sync_today_printed', True)
        if sync_today_printed is False or sync_today_printed == 0 or sync_today_printed == '0':
            sync_today_printed = False
        else:
            sync_today_printed = bool(sync_today_printed)

        from spider.pinduoduo import erp_audit

        exec_timeout = 820 if sync_today_printed else 180
        result = pool.execute(
            lambda page: erp_audit.run_delivering_print_ship(
                page,
                sync_today_printed=sync_today_printed,
            ),
            timeout=exec_timeout,
        )
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('待发货打印异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-delivered/today-printed-query', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '已发货页：今日已打印快递单列表（表格抓取）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'filter_print_status': {
                    'type': 'string',
                    'description': '默认「已打印快递单」；传 __ALL__/all/* 表示不筛选；空串与缺省相同',
                },
                'time_type': {'type': 'string'},
                'date_shortcut': {'type': 'string'},
                'auto_scroll': {'type': 'boolean'},
                'scroll_max_steps': {'type': 'integer'},
                'scroll_pause_ms': {'type': 'integer'},
            },
        },
    }],
    'responses': {200: {'description': '执行结果'}, 500: {'description': '异常'}},
})
def pinduoduo_erp_delivered_today_printed_query():
    """
    打开 ERP 已发货页，按脚本筛选「发货时间 / 今天 / 已打印快递单」并滚动抓取订单行。
    完成后向拼多多渠道飞书 Webhook 推送摘要。
    """
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        body = request.get_json(silent=True) or {}
        # 与脚本 SCHEMA_PLACEHOLDER 一致，避免 Swagger 把类型名 "string" 当字段值提交
        _schema_bad = frozenset(
            {'string', 'number', 'integer', 'boolean', 'object', 'array', 'null'}
        )

        def _clean_text_opt(v):
            """无或空或 schema 占位符 → None（由页内脚本用默认：今天 / 发货时间等）。"""
            if v is None or not isinstance(v, str):
                return None
            s = v.strip()
            if not s or s.lower() in _schema_bad:
                return None
            return s

        if 'filter_print_status' in body:
            v = body['filter_print_status']
            if v is not None and not isinstance(v, str):
                fps = None
            elif isinstance(v, str):
                s = v.strip()
                if s.lower() in _schema_bad:
                    fps = None
                elif not s:
                    fps = None
                elif s.lower() in ('__all__', 'all', '*'):
                    fps = '__ALL__'
                else:
                    fps = s
            else:
                fps = None
        else:
            fps = None

        tt = _clean_text_opt(body.get('time_type'))
        ds = _clean_text_opt(body.get('date_shortcut'))

        auto_scroll = body.get('auto_scroll')
        if auto_scroll is not None:
            auto_scroll = bool(auto_scroll)

        sms = body.get('scroll_max_steps')
        spm = body.get('scroll_pause_ms')
        try:
            sms = int(sms) if sms is not None else None
        except (TypeError, ValueError):
            sms = None
        try:
            spm = int(spm) if spm is not None else None
        except (TypeError, ValueError):
            spm = None

        from spider.pinduoduo import erp_audit

        result = pool.execute(
            lambda page: erp_audit.fetch_delivered_today_printed_rows(
                page,
                filter_print_status=fps,
                time_type=tt,
                date_shortcut=ds,
                auto_scroll=auto_scroll,
                scroll_max_steps=sms,
                scroll_pause_ms=spm,
            ),
            timeout=620,
        )
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('已发货今日打印单查询异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-audit/today', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '今日已审核订单（本地 SQLite）',
    'parameters': [{
        'name': 'unprinted',
        'in': 'query',
        'type': 'boolean',
        'required': False,
        'description': '为 true/1 时仅返回尚未被「打印并发货」标记的记录（printed_at 为空）',
    }],
    'responses': {200: {'description': '列表'}},
})
def pinduoduo_erp_audit_today():
    try:
        from spider.pinduoduo import audit_store

        raw = (request.args.get('unprinted') or '').strip().lower()
        only_unprinted = raw in ('1', 'true', 'yes', 'on')
        rows = audit_store.list_today_local(only_unprinted=only_unprinted)
        return jsonify({
            'success': True,
            'rows': rows,
            'count': len(rows),
            'filter_unprinted': only_unprinted,
        }), 200
    except Exception as e:
        routes_logger.error('读取今日审核记录异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-after-sale/collect', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '退货物流采集并自动同步飞书（已处理的订单不覆盖）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'app_token':   {'type': 'string', 'description': '飞书 app_token，默认来自 Config'},
                'table_id':    {'type': 'string', 'description': '退货订单飞书表 ID，默认 tblP5HCIUXMsntTI'},
                'filter_text': {'type': 'string', 'description': '页面筛选器文字，默认「退回/退货签收待处理」'},
                'hover_wait':  {'type': 'integer', 'description': 'hover 后等待 popover 毫秒数，默认 350'},
                'scroll_step': {'type': 'integer', 'description': '每次滚动像素，默认 400'},
                'scroll_wait': {'type': 'integer', 'description': '每次滚动后等待毫秒数，默认 600'},
            },
        },
    }],
    'responses': {
        200: {'description': '采集+同步结果，含 results / item_count / feishu_sync'},
        500: {'description': '浏览器池异常'},
    },
})
def pinduoduo_erp_after_sale_collect():
    """采集退货物流并自动同步到飞书；「是否处理」已勾选的记录跳过更新。"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        from config import Config
        from spider.pinduoduo.after_sale_sync import collect_after_sale_logistics

        body        = request.get_json(silent=True) or {}
        app_token   = body.get('app_token')   or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id    = body.get('table_id')    or Config.PINDUODUO_ERP_AFTER_SALE_FEISHU_TABLE_ID
        filter_text = body.get('filter_text') or None
        hover_wait  = body.get('hover_wait')
        scroll_step = body.get('scroll_step')
        scroll_wait = body.get('scroll_wait')

        def _run(page):
            return collect_after_sale_logistics(
                page,
                app_token=app_token,
                table_id=table_id,
                filter_text=filter_text,
                hover_wait=int(hover_wait)   if hover_wait  is not None else None,
                scroll_step=int(scroll_step) if scroll_step is not None else None,
                scroll_wait=int(scroll_wait) if scroll_wait is not None else None,
            )

        result = pool.execute(_run, timeout=600)
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('退货物流采集异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-after-sale/sync-to-feishu', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '退货物流同步到飞书（接收前端传来的 results 数组）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'required': ['results'],
            'properties': {
                'results':    {'type': 'array',  'description': '退货物流数组（与 /collect 返回的 results 一致）'},
                'app_token':  {'type': 'string', 'description': '飞书 app_token，默认来自 Config'},
                'table_id':   {'type': 'string', 'description': '退货订单飞书表 ID，默认 tblP5HCIUXMsntTI'},
            },
        },
    }],
    'responses': {200: {'description': '同步结果'}, 400: {'description': '参数错误'}},
})
def pinduoduo_erp_after_sale_sync_to_feishu():
    """接收前端已采集的 results，直接写入飞书（无需浏览器）。"""
    try:
        from config import Config
        from spider.pinduoduo.feishutable import sync_after_sale_logistics_to_feishu

        body = request.get_json(silent=True) or {}
        results = body.get('results')
        if not isinstance(results, list):
            return jsonify({'success': False, 'message': 'results 字段必须为数组'}), 400

        app_token = body.get('app_token') or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id  = body.get('table_id')  or Config.PINDUODUO_ERP_AFTER_SALE_FEISHU_TABLE_ID

        result = sync_after_sale_logistics_to_feishu(results, app_token=app_token, table_id=table_id)
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('退货物流同步飞书异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-after-sale/sync', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '退货物流一键采集+同步到飞书',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'app_token':  {'type': 'string'},
                'table_id':   {'type': 'string'},
                'filter_text': {'type': 'string'},
                'hover_wait':  {'type': 'integer'},
                'scroll_step': {'type': 'integer'},
                'scroll_wait': {'type': 'integer'},
            },
        },
    }],
    'responses': {200: {'description': '执行结果'}, 500: {'description': '浏览器池异常'}},
})
def pinduoduo_erp_after_sale_sync():
    """打开 ERP 售后管理页，采集退货物流，直接同步到飞书（一键模式）。"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        from config import Config
        from spider.pinduoduo.after_sale_sync import sync_after_sale_logistics

        body        = request.get_json(silent=True) or {}
        app_token   = body.get('app_token')   or Config.PINDUODUO_FEISHU_APP_TOKEN
        table_id    = body.get('table_id')    or Config.PINDUODUO_ERP_AFTER_SALE_FEISHU_TABLE_ID
        filter_text = body.get('filter_text') or None
        hover_wait  = body.get('hover_wait')
        scroll_step = body.get('scroll_step')
        scroll_wait = body.get('scroll_wait')

        def _run(page):
            return sync_after_sale_logistics(
                page,
                app_token=app_token,
                table_id=table_id,
                filter_text=filter_text,
                hover_wait=int(hover_wait)   if hover_wait  is not None else None,
                scroll_step=int(scroll_step) if scroll_step is not None else None,
                scroll_wait=int(scroll_wait) if scroll_wait is not None else None,
            )

        result = pool.execute(_run, timeout=600)
        return jsonify(result if isinstance(result, dict) else {'success': False, 'message': str(result)}), 200
    except Exception as e:
        routes_logger.error('退货物流采集同步异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/erp-audit/sync-feishu', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '将未同步的本地审核记录推送到飞书',
    'responses': {200: {'description': '同步结果'}},
})
def pinduoduo_erp_audit_sync_feishu():
    try:
        from spider.pinduoduo import audit_store
        from spider.pinduoduo.feishutable import sync_audit_events_to_feishu
        from config import Config

        body = request.get_json(silent=True) or {}
        limit = body.get('limit', 200)
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = 200
        limit = max(1, min(limit, 500))

        if not (Config.PINDUODUO_ERP_AUDIT_FEISHU_TABLE_ID or '').strip():
            return jsonify({
                'success': False,
                'message': '未配置 PINDUODUO_ERP_AUDIT_FEISHU_TABLE_ID',
            }), 200

        unsynced = audit_store.list_unsynced_for_feishu(limit=limit)
        fs = sync_audit_events_to_feishu(unsynced)
        pairs = fs.get('record_pairs') or []
        if pairs:
            local_ids = [p[0] for p in pairs if p[0] is not None]
            fr_ids = [p[1] for p in pairs if p[0] is not None]
            audit_store.mark_synced(local_ids, fr_ids)
        return jsonify({'success': True, **fs}), 200
    except Exception as e:
        routes_logger.error('审核记录同步飞书异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


# ────────────────────────────────────────────────────────────────────────────
# 预售订单（pdd-erp-order-presell-list.js + erp_order_presell 表）
# ────────────────────────────────────────────────────────────────────────────

@bp.route('/erp-order/presell-records', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '查询预售表 erp_order_presell（与 Nest presell-records 筛选一致）',
    'parameters': [
        {'name': 'page', 'in': 'query', 'type': 'integer', 'default': 1},
        {'name': 'pageSize', 'in': 'query', 'type': 'integer', 'default': 10},
        {
            'name': 'online',
            'in': 'query',
            'type': 'boolean',
            'description': 'true 仅上架/在线；false 仅下架',
        },
        {
            'name': 'markFilter',
            'in': 'query',
            'type': 'string',
            'enum': ['unmarked', 'marked', 'all'],
            'description': 'unmarked=purchased=0；marked=purchased=1',
        },
    ],
    'responses': {200: {'description': '分页列表'}},
})
def pinduoduo_erp_presell_records():
    """读取 MySQL 表 erp_order_presell。"""
    from spider.pinduoduo.presell_store import _parse_online, list_presell_records

    page = request.args.get('page', 1)
    page_size = request.args.get('pageSize', request.args.get('page_size', 10))
    online = _parse_online(request.args.get('online'))
    mark_filter = request.args.get('markFilter') or request.args.get('mark_filter')

    try:
        result = list_presell_records(
            online=online,
            mark_filter=mark_filter,
            page=int(page),
            page_size=int(page_size),
        )
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        routes_logger.error('预售表查询异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

    return jsonify({'success': True, **result})


@bp.route('/erp-order/presell-seckill-compare', methods=['GET'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '预售商品 × 安特限时秒杀对照（查哪些预售单正在秒杀活动中）',
    'parameters': [
        {'name': 'online', 'in': 'query', 'type': 'boolean', 'default': True},
        {
            'name': 'markFilter',
            'in': 'query',
            'type': 'string',
            'default': 'unmarked',
            'description': 'unmarked=purchased=0',
        },
        {
            'name': 'seckill_status',
            'in': 'query',
            'type': 'string',
            'default': '秒杀中',
            'description': '安特活动状态，默认仅比对正在秒杀中的商品',
        },
    ],
    'responses': {200: {'description': '对照结果：inActivity / notInActivity'}},
})
def pinduoduo_erp_presell_seckill_compare():
    """将 erp_order_presell 与 antexiadan_seckill_product 按货号/标题匹配。"""
    from spider.pinduoduo.presell_seckill_match import compare_presell_with_seckill
    from spider.pinduoduo.presell_store import _parse_online

    online = _parse_online(request.args.get('online', 'true'))
    if online is None:
        online = True
    mark_filter = request.args.get('markFilter') or request.args.get('mark_filter') or 'unmarked'
    # 页面「全部」会显式传 seckill_status=；未传参时 API 默认仍比对「秒杀中」
    if 'seckill_status' in request.args:
        seckill_status = request.args.get('seckill_status') or ''
    else:
        seckill_status = '秒杀中'

    use_goods_search = str(request.args.get('use_goods_search', 'true')).lower() not in (
        '0', 'false', 'no',
    )

    try:
        result = compare_presell_with_seckill(
            online=online,
            mark_filter=mark_filter,
            seckill_status=seckill_status,
            browser_pool=get_browser_pool() if use_goods_search else None,
            use_goods_search=use_goods_search,
        )
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        routes_logger.error('预售×秒杀对照异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

    return jsonify({'success': True, **result})


@bp.route('/erp-presell/collect', methods=['POST'])
@swag_from({
    'tags': ['拼多多'],
    'summary': '预售订单采集（仅返回 orders；服务端可通过 WebSocket assistant_http 调本接口）',
    'parameters': [{
        'in': 'body',
        'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'auto_scroll':     {'type': 'boolean', 'description': '是否自动滚动采集多屏，默认 false'},
                'scroll_step':     {'type': 'integer', 'description': '每次滚动像素，默认 420'},
                'scroll_pause_ms': {'type': 'integer', 'description': '每次滚动后等待毫秒，默认 550'},
            },
        },
    }],
    'responses': {
        200: {'description': '采集结果，含 orders / order_count / extract_log'},
        500: {'description': '浏览器池异常'},
    },
})
def pinduoduo_erp_presell_collect():
    """采集 ERP 预售订单列表；不入库，由服务端自行处理。"""
    try:
        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        from spider.pinduoduo.presell_sync import collect_presell_orders

        body          = request.get_json(silent=True) or {}
        auto_scroll   = bool(body.get('auto_scroll', False))
        scroll_step   = body.get('scroll_step')
        scroll_pause  = body.get('scroll_pause_ms')

        def _run(page):
            return collect_presell_orders(
                page,
                auto_scroll=auto_scroll,
                scroll_step=int(scroll_step)    if scroll_step  is not None else None,
                scroll_pause_ms=int(scroll_pause) if scroll_pause is not None else None,
            )

        result = pool.execute(_run, timeout=600)
        return jsonify(
            result if isinstance(result, dict) else {'success': False, 'message': str(result)}
        ), 200
    except Exception as e:
        routes_logger.error('预售订单采集异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


# ══════════════════════════════════════════════════════════════
# 库存主档 → 店铺商品同步（只读预览：只产出计划，不执行下架）
# ══════════════════════════════════════════════════════════════


def _goods_sync_overrides(body):
    """从请求体取阈值等参数覆盖（便于临时试算，不落配置）。"""
    from spider.pinduoduo.inventory_goods_sync import resolve_allowed_shops

    out = {}
    if 'threshold' in body and body['threshold'] is not None and str(body['threshold']).strip() != '':
        try:
            out['threshold'] = float(body['threshold'])
        except (TypeError, ValueError):
            out['_error'] = f"threshold 非法: {body['threshold']!r}"
    if 'thresholds_by_category' in body:
        out['thresholds_by_category'] = body['thresholds_by_category']
    if 'allowed_shops' in body:
        shops = body['allowed_shops']
        if isinstance(shops, str):
            shops = [s.strip() for s in shops.replace('，', ',').split(',') if s.strip()]
        out['allowed_shops'] = shops if isinstance(shops, list) else None
    if 'order_guard_days' in body and body['order_guard_days'] is not None:
        try:
            out['order_guard_days'] = int(body['order_guard_days'])
        except (TypeError, ValueError):
            out['_error'] = f"order_guard_days 非法: {body['order_guard_days']!r}"
    if 'skip_order_guard' in body:
        out['skip_order_guard'] = bool(body['skip_order_guard'])
    out.setdefault('allowed_shops', None)
    return out, resolve_allowed_shops(out.get('allowed_shops'))


def _load_live_snapshot(pool):
    """实时拉取全部店铺的商品快照（走 ERP 接口，不再读 Excel 导出）。

    Returns:
        GoodsSnapshot；浏览器池不可用时抛 RuntimeError。
    """
    from spider.pinduoduo.goods_snapshot import fetch_snapshot_via_pool

    if not pool:
        raise RuntimeError('浏览器池未初始化，无法实时获取店铺商品')
    routes_logger.info('[GoodsSync] 实时拉取店铺商品（ERP 接口）…')
    snap = fetch_snapshot_via_pool(pool)
    routes_logger.info(
        '[GoodsSync] 快照就绪: %d 条 / %d 个店铺（在架 %d）',
        len(snap), len(snap.shops), len(snap.on_sale_items()),
    )
    if not snap.items:
        raise RuntimeError('接口未返回任何店铺商品，请确认已登录且账号下有店铺')
    return snap


@bp.route('/goods-sync/config', methods=['GET'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '库存同步配置（阈值、分类覆盖、白名单、执行开关）',
    'responses': {200: {'description': '当前生效配置'}},
})
def pinduoduo_goods_sync_config():
    """返回当前生效的同步参数，前端用来回填表单。"""
    try:
        from config import Config
        from spider.pinduoduo.inventory_goods_sync import resolve_allowed_shops, resolve_threshold_config

        thr, by_cat = resolve_threshold_config()
        return jsonify({
            'success': True,
            'config': {
                'threshold_default': thr,
                'thresholds_by_category': by_cat,
                'allowed_shops': resolve_allowed_shops(),
                'order_guard_days': int(getattr(Config, 'PINDUODUO_GOODS_SYNC_ORDER_GUARD_DAYS', 3) or 0),
                'max_per_run': int(getattr(Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 20) or 20),
                'apply_enabled': bool(getattr(Config, 'PINDUODUO_GOODS_SYNC_APPLY', False)),
                'master_app_token': getattr(Config, 'PINDUODUO_GOODS_MASTER_APP_TOKEN', ''),
                'master_table_id': getattr(Config, 'PINDUODUO_GOODS_MASTER_TABLE_ID', ''),
                'snapshot_source': 'erp_api',
                'snapshot_note': '实时调用 ERP 商品接口，覆盖账号下全部店铺',
            },
        }), 200
    except Exception as e:
        routes_logger.error('读取库存同步配置异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/goods-sync/preview', methods=['POST'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '只读预览：算出「该下架哪些店铺商品」，不执行任何写操作',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'threshold': {'type': 'number', 'description': '库存阈值，默认取配置'},
                'thresholds_by_category': {'type': 'object', 'description': '分类阈值覆盖'},
                'allowed_shops': {'type': 'array', 'items': {'type': 'string'}},
                'order_guard_days': {'type': 'integer', 'description': '近期有单保护天数，0=关闭'},
                'skip_order_guard': {'type': 'boolean', 'description': '跳过订单查询（调试用）'},
            },
        },
    }],
    'responses': {200: {'description': '同步计划'}},
})
def pinduoduo_goods_sync_preview():
    """生成同步计划（只读）。"""
    try:
        from spider.pinduoduo.inventory_goods_sync import (
            build_plan,
            fetch_recent_order_titles,
            load_master_items,
        )

        body = request.get_json(silent=True) or {}
        ov, shops = _goods_sync_overrides(body)
        if ov.get('_error'):
            return jsonify({'success': False, 'message': ov['_error']}), 400

        from config import Config

        pool = get_browser_pool()
        try:
            snapshot = _load_live_snapshot(pool)
        except Exception as e:
            return jsonify({'success': False, 'message': f'获取店铺商品失败：{e}'}), 200

        masters = load_master_items()

        guard_days = ov.get('order_guard_days')
        if guard_days is None:
            guard_days = int(getattr(Config, 'PINDUODUO_GOODS_SYNC_ORDER_GUARD_DAYS', 3) or 0)

        titles = None
        order_error = None
        skipped = bool(ov.get('skip_order_guard'))
        if guard_days > 0 and not skipped:
            try:
                titles = fetch_recent_order_titles(guard_days)
            except Exception as e:  # 查不到订单 → 保护不生效，需在响应里明确告知
                order_error = str(e)
                routes_logger.warning('近期订单查询失败，订单保护未生效: %s', e)

        plan = build_plan(
            snapshot,
            masters,
            threshold=ov.get('threshold'),
            thresholds_by_category=ov.get('thresholds_by_category'),
            allowed_shops=ov.get('allowed_shops'),
            order_guard_days=guard_days,
            # 主动跳过时传空集合（=保护已考虑但无数据），避免误报「查询失败」
            recent_order_titles=(set() if skipped else titles),
            max_per_run=int(getattr(Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 20) or 20),
        )

        doc = plan.to_dict()
        doc['snapshot_source'] = f"erp_api（实时，{snapshot.loaded_at:%Y-%m-%d %H:%M:%S}）" if snapshot.loaded_at else 'erp_api'
        doc['snapshot_loaded_at'] = snapshot.loaded_at.isoformat(timespec='seconds') if snapshot.loaded_at else None
        doc['snapshot_shops'] = snapshot.shop_counts()
        doc['order_guard_applied'] = titles is not None
        doc['order_guard_skipped'] = skipped
        if order_error:
            doc['order_guard_error'] = order_error
            doc.setdefault('errors', []).append(f'订单保护未生效：{order_error}')
        return jsonify({'success': True, **doc}), 200
    except Exception as e:
        routes_logger.error('库存同步预览异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/goods-sync/mapping', methods=['GET'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '映射表统计与明细（诊断用）',
    'responses': {200: {'description': '映射数据'}},
})
def pinduoduo_goods_sync_mapping_get():
    """读映射表：统计 + 分页明细。"""
    try:
        from spider.pinduoduo import goods_mapping_store as ms

        mappings = ms.load_mappings()
        stats = ms.build_statistics(mappings)

        limit = max(1, min(int(request.args.get('limit', 200) or 200), 2000))
        entries = []
        for spu, items in mappings.items():
            for raw in items:
                e = ms.normalize_entry(raw)
                if not e['shop'] or not e['goods_id']:
                    continue
                entries.append({**e, 'spu_id': spu})
        entries.sort(key=lambda x: (x['audit'], x['shop'], x['goods_id']))
        return jsonify({
            'success': True,
            'statistics': stats,
            'total': len(entries),
            'entries': entries[:limit],
        }), 200
    except Exception as e:
        routes_logger.error('读取商品映射异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/goods-sync/mapping', methods=['POST'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '保存映射（人工确认/修改/忽略）',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'mappings': {'type': 'object', 'description': 'spuId → 条目列表'},
                'merge': {'type': 'boolean', 'description': 'true=按 spuId 覆盖合并，false=整体替换'},
            },
        },
    }],
    'responses': {200: {'description': '保存结果'}},
})
def pinduoduo_goods_sync_mapping_save():
    """保存映射表。"""
    try:
        from spider.pinduoduo import goods_mapping_store as ms

        body = request.get_json(silent=True) or {}
        incoming = body.get('mappings')
        if not isinstance(incoming, dict):
            return jsonify({'success': False, 'message': 'mappings 必须是对象（spuId → 条目列表）'}), 400

        cleaned = {}
        for spu, items in incoming.items():
            if not isinstance(items, list):
                continue
            bucket = []
            for raw in items:
                if not isinstance(raw, dict):
                    continue
                e = ms.normalize_entry(raw)
                if e['shop'] and e['goods_id']:
                    bucket.append(e)
            if bucket:
                cleaned[str(spu).strip()] = bucket

        if body.get('merge'):
            current = ms.load_mappings()
            current.update(cleaned)
            final = current
        else:
            final = cleaned

        ok = ms.save_mappings(final)
        return jsonify({
            'success': ok,
            'message': f'已保存 {len(final)} 个 spuId 的映射' if ok else '保存失败',
            'statistics': ms.build_statistics(final) if ok else {},
        }), 200
    except Exception as e:
        routes_logger.error('保存商品映射异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/goods-sync/mapping/confirm', methods=['POST'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '确认单条映射（改为已确认/已忽略/待审核）',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'required': ['spu_id', 'shop', 'goods_id'],
            'properties': {
                'spu_id': {'type': 'string'},
                'shop': {'type': 'string'},
                'goods_id': {'type': 'string'},
                'audit': {'type': 'string', 'description': '已确认 / 已忽略 / 待审核'},
                'action': {'type': 'string', 'description': '跟随主档 / 永不自动'},
            },
        },
    }],
    'responses': {200: {'description': '确认结果'}},
})
def pinduoduo_goods_sync_mapping_confirm():
    """确认 / 忽略 / 复位单条映射。

    只改指定条目，不动其他映射；返回更新后的统计供前端刷新。
    """
    try:
        from spider.pinduoduo import goods_mapping_store as ms

        body = request.get_json(silent=True) or {}
        spu = str(body.get('spu_id') or '').strip()
        shop = str(body.get('shop') or '').strip()
        goods_id = str(body.get('goods_id') or '').strip()
        if not spu or not shop or not goods_id:
            return jsonify({'success': False, 'message': 'spu_id / shop / goods_id 均必填'}), 400

        audit = str(body.get('audit') or ms.AUDIT_CONFIRMED).strip()
        if audit not in ms.VALID_AUDIT:
            return jsonify({
                'success': False,
                'message': f"audit 非法: {audit}（可选 {'/'.join(ms.VALID_AUDIT)}）",
            }), 400

        action = str(body.get('action') or '').strip()
        if action and action not in ms.VALID_ACTIONS:
            return jsonify({
                'success': False,
                'message': f"action 非法: {action}（可选 {'/'.join(ms.VALID_ACTIONS)}）",
            }), 400

        mappings = ms.load_mappings()
        entries = mappings.get(spu) or []
        hit = False
        for raw in entries:
            e = ms.normalize_entry(raw)
            if e['shop'] == shop and e['goods_id'] == goods_id:
                raw['audit'] = audit
                if action:
                    raw['action'] = action
                raw['updated_at'] = datetime.now().isoformat(timespec='seconds')
                hit = True
                break

        if not hit:
            return jsonify({
                'success': False,
                'message': f'未找到该映射: spu={spu} shop={shop} goods_id={goods_id}',
            }), 404

        ok = ms.save_mappings(mappings)
        return jsonify({
            'success': ok,
            'message': f'已设为「{audit}」' if ok else '保存失败',
            'statistics': ms.build_statistics(mappings) if ok else {},
        }), 200
    except Exception as e:
        routes_logger.error('确认商品映射异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/goods-sync/mapping/confirm-batch', methods=['POST'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '批量确认映射（按当前计划里「待审核」的条目一次性确认）',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'audit': {'type': 'string', 'description': '默认 已确认'},
                'only_below_threshold': {
                    'type': 'boolean',
                    'description': 'true=只确认主档库存已达阈值的那些（更保守）',
                },
                'min_score': {'type': 'number', 'description': '只确认置信度 >= 该值（默认 90）'},
            },
        },
    }],
    'responses': {200: {'description': '批量结果'}},
})
def pinduoduo_goods_sync_mapping_confirm_batch():
    """批量确认待审核映射。

    ``only_below_threshold=true`` 时只动「库存已达阈值」的条目 ——
    这是更保守的用法：只对真正要下架的商品做确认。
    """
    try:
        from spider.pinduoduo import goods_mapping_store as ms
        from spider.pinduoduo.inventory_goods_sync import (
            build_plan,
            load_master_items,
            resolve_threshold_config,
        )
        from config import Config

        body = request.get_json(silent=True) or {}
        audit = str(body.get('audit') or ms.AUDIT_CONFIRMED).strip()
        if audit not in ms.VALID_AUDIT:
            return jsonify({'success': False, 'message': f'audit 非法: {audit}'}), 400

        only_below = bool(body.get('only_below_threshold'))
        try:
            min_score = float(body.get('min_score') if body.get('min_score') is not None else 90)
        except (TypeError, ValueError):
            min_score = 90.0

        mappings = ms.load_mappings()

        # 需要「库存已达阈值」的 spuId 集合时，跑一次只读计划（不查订单，快）
        target_spus = None
        if only_below:
            try:
                snapshot = _load_live_snapshot(get_browser_pool())
                plan = build_plan(
                    snapshot,
                    load_master_items(),
                    threshold=None,
                    thresholds_by_category=None,
                    allowed_shops=None,
                    order_guard_days=0,
                    recent_order_titles=set(),
                    mappings=mappings,
                )
                target_spus = {
                    it.spu_id for it in plan.items
                    if it.action in ('待审核', '无操作') and it.stock is not None and it.stock <= it.threshold
                }
                target_spus |= {m['spu_id'] for m in plan.unmapped_masters if m.get('needs_action')}
            except Exception as e:
                routes_logger.warning('批量确认：计算阈值内 spuId 失败，将退回全量: %s', e)
                target_spus = None

        changed = 0
        skipped = 0
        for spu, entries in mappings.items():
            if target_spus is not None and spu not in target_spus:
                continue
            for raw in entries:
                e = ms.normalize_entry(raw)
                if not e['shop'] or not e['goods_id']:
                    continue
                # 目标状态就是当前状态 → 无需改动（复位/重复确认时幂等）
                if e['audit'] == audit:
                    continue
                # 仅「待审核」才按 min_score 过滤；复位成其他状态时不看分数
                if audit == ms.AUDIT_CONFIRMED and e['audit'] == ms.AUDIT_PENDING and e['score'] < min_score:
                    skipped += 1
                    continue
                raw['audit'] = audit
                raw['updated_at'] = datetime.now().isoformat(timespec='seconds')
                changed += 1

        ok = ms.save_mappings(mappings) if changed else True
        return jsonify({
            'success': ok,
            'changed': changed,
            'skipped_low_score': skipped,
            'scope': '仅库存已达阈值' if target_spus is not None else '全部待审核',
            'message': f'已确认 {changed} 条' + (f'，跳过低置信度 {skipped} 条' if skipped else ''),
            'statistics': ms.build_statistics(mappings),
        }), 200
    except Exception as e:
        routes_logger.error('批量确认映射异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500


@bp.route('/goods-sync/apply', methods=['POST'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '★ 执行下架（真正调用 ERP 页面点「下架」）',
    'description': (
        '先按当前参数生成计划，再对「可执行」条目真正执行下架。'
        '受四道保险约束：执行开关 PINDUODUO_GOODS_SYNC_APPLY、店铺白名单、'
        '单次上限、近期有单保护（在计划阶段已过滤）。'
        '传 confirm=false 时只做定位演练。'
    ),
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'confirm': {'type': 'boolean', 'description': 'true=真正下架；false/省略=只演练定位'},
                'threshold': {'type': 'number'},
                'allowed_shops': {'type': 'array', 'items': {'type': 'string'}},
                'order_guard_days': {'type': 'integer'},
                'goods_ids': {
                    'type': 'array', 'items': {'type': 'string'},
                    'description': '只执行指定的商品ID（用于灰度测试）',
                },
                'skip_order_guard': {'type': 'boolean'},
            },
        },
    }],
    'responses': {200: {'description': '执行结果'}},
})
def pinduoduo_goods_sync_apply():
    """生成计划 → 取可执行项 → 在 ERP 页面执行下架。"""
    try:
        from config import Config
        from spider.pinduoduo.flows.manage_goods import run_offsale, summarize
        from spider.pinduoduo.inventory_goods_sync import (
            build_plan,
            fetch_recent_order_titles,
            load_master_items,
        )

        body = request.get_json(silent=True) or {}
        confirm = bool(body.get('confirm'))

        pool = get_browser_pool()
        if not pool:
            return jsonify({'success': False, 'error': '浏览器池未初始化'}), 500

        ov, _shops = _goods_sync_overrides(body)
        if ov.get('_error'):
            return jsonify({'success': False, 'error': ov['_error']}), 400

        try:
            snapshot = _load_live_snapshot(pool)
        except Exception as e:
            return jsonify({'success': False, 'error': f'获取店铺商品失败：{e}'}), 200

        masters = load_master_items()

        guard_days = ov.get('order_guard_days')
        if guard_days is None:
            guard_days = int(getattr(Config, 'PINDUODUO_GOODS_SYNC_ORDER_GUARD_DAYS', 3) or 0)

        titles = None
        guard_error = None
        skipped_guard = bool(ov.get('skip_order_guard'))
        if guard_days > 0 and not skipped_guard:
            try:
                titles = fetch_recent_order_titles(guard_days)
            except Exception as e:
                guard_error = str(e)
                # 下架方向：查不到订单 = 保护失效 → 拒绝执行（宁可不下，不可错下）
                if confirm:
                    return jsonify({
                        'success': False,
                        'error': f'近期订单查询失败，订单保护无法生效，已拒绝执行下架：{guard_error}',
                        'hint': '可先排查 Nest 连接；或显式传 skip_order_guard=true 自行承担风险',
                    }), 200
                routes_logger.warning('下架演练：近期订单查询失败: %s', e)

        plan = build_plan(
            snapshot,
            masters,
            threshold=ov.get('threshold'),
            thresholds_by_category=ov.get('thresholds_by_category'),
            allowed_shops=ov.get('allowed_shops'),
            order_guard_days=guard_days,
            recent_order_titles=(set() if skipped_guard else titles),
            max_per_run=int(getattr(Config, 'PINDUODUO_GOODS_SYNC_MAX_PER_RUN', 20) or 20),
        )

        targets = [
            {'goods_id': it.goods_id, 'shop': it.shop, 'name': it.shop_name, 'spu_id': it.spu_id}
            for it in plan.executable_items
        ]

        # 灰度测试：只跑指定商品ID
        only_ids = body.get('goods_ids')
        if isinstance(only_ids, list) and only_ids:
            want = {str(x).strip() for x in only_ids if str(x).strip()}
            before = len(targets)
            targets = [t for t in targets if t['goods_id'] in want]
            routes_logger.info('下架灰度过滤: %d → %d（限定 %s）', before, len(targets), sorted(want))

        if not targets:
            return jsonify({
                'success': True,
                'apply': confirm,
                'dry_run': not confirm,
                'message': '当前计划中没有可执行下架的商品',
                'plan_counts': plan.to_dict()['counts'],
                'offline': [], 'skipped': [], 'failed': [], 'blocked': [],
            }), 200

        def _run(page):
            return run_offsale(page, targets, confirm=confirm)

        result = pool.execute(_run, timeout=900)
        doc = result if isinstance(result, dict) else {'success': False, 'error': str(result)}
        doc.setdefault('plan_counts', plan.to_dict()['counts'])
        doc['summary'] = summarize(doc) if isinstance(doc, dict) else ''
        if guard_error:
            doc['order_guard_error'] = guard_error
        return jsonify(doc), 200
    except Exception as e:
        routes_logger.error('执行下架异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/goods-sync/mapping/suggest', methods=['POST'])
@swag_from({
    'tags': ['拼多多 · 库存同步'],
    'summary': '为无映射的主档商品生成建议映射（写入后均为待审核）',
    'parameters': [{
        'in': 'body', 'name': 'body',
        'schema': {
            'type': 'object',
            'properties': {
                'apply': {'type': 'boolean', 'description': 'true=写入映射表；false=只返回建议'},
                'min_similarity': {'type': 'number', 'description': '模糊档阈值，默认 0.92'},
            },
        },
    }],
    'responses': {200: {'description': '建议列表'}},
})
def pinduoduo_goods_sync_mapping_suggest():
    """自动建议映射（不覆盖已有条目，全部标为待审核）。"""
    try:
        from config import Config
        from spider.pinduoduo import goods_mapping_store as ms
        from spider.pinduoduo.inventory_goods_sync import load_master_items, suggest_mappings

        body = request.get_json(silent=True) or {}
        try:
            min_sim = float(body.get('min_similarity') or 0.92)
        except (TypeError, ValueError):
            min_sim = 0.92

        try:
            snapshot = _load_live_snapshot(get_browser_pool())
        except Exception as e:
            return jsonify({'success': False, 'message': f'获取店铺商品失败：{e}'}), 200

        masters = load_master_items()
        current = ms.load_mappings()
        suggestions = suggest_mappings(snapshot, masters, existing=current, min_similarity=min_sim)

        saved = 0
        stats_source = current
        if body.get('apply'):
            merged = ms.merge_suggestions(current, suggestions)
            if ms.save_mappings(merged):
                saved = len(suggestions)
                stats_source = merged

        by_src = {}
        for s in suggestions:
            by_src[s['source']] = by_src.get(s['source'], 0) + 1

        return jsonify({
            'success': True,
            'suggestion_count': len(suggestions),
            'by_source': by_src,
            'saved': saved,
            'suggestions': suggestions[:500],
            'statistics': ms.build_statistics(stats_source),
        }), 200
    except Exception as e:
        routes_logger.error('生成映射建议异常: %s', e, exc_info=True)
        return jsonify({'success': False, 'message': str(e)}), 500
