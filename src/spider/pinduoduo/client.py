"""
拼多多自动化客户端
负责状态管理、登录检测、自动化执行等核心功能
"""
import json
import time
import base64
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
from urllib.parse import urlparse
from playwright.sync_api import Page, Browser, BrowserContext, TimeoutError
from config import Config
from utils.logger import get_logger
from utils.path_helper import get_safe_data_path
from notify import login_alert as _notify_login_alert
from .feishutable import sync_orders_to_feishu
from . import login_audit as _login_audit

logger = get_logger('PinduoduoClient')

# 复用拼多多桌面客户端登录态（可选，按 Config.PDD_DESKTOP_COOKIE_IMPORT 开关）
try:
    from . import pdd_desktop_cookies as _pdd_desktop_cookies
except Exception as _e:  # 缺少 win32crypt / cryptography 时降级
    _pdd_desktop_cookies = None
    logger.debug("pdd_desktop_cookies 未启用: %s", _e)

# 仅看 path，避免 redirectUrl=...home 误判；扫码成功后 URL 可能仍停在 /login 数秒
_PDD_LOGIN_PATH_MARKERS = ('/login', '/passport')
_PDD_LOGGED_IN_PATH_MARKERS = ('/home', '/erp/', '/orders', '/mms/', '/goods/')
# 「扫码成功」多半只是手机已扫、还要点确认；不能据此立刻 goto home（会撞回 login）
_PDD_SCANNED_WAITING_TEXT = (
    '扫码成功', '扫描成功', '请在手机上确认', '请在手机确认', '请确认登录',
)
_PDD_LOGIN_DONE_TEXT = (
    '登录成功', '正在跳转', '正在进入', '验证成功', '登录中',
)


def _pdd_url_path(url: str) -> str:
    try:
        return (urlparse(url or '').path or '').lower()
    except Exception:
        return ''


def _pdd_url_path_is_login(url: str) -> bool:
    path = _pdd_url_path(url)
    if path:
        if any(m in path for m in _PDD_LOGIN_PATH_MARKERS):
            return True
        return path.rstrip('/').endswith('login')
    return 'login' in (url or '').lower()


def _pdd_url_path_suggests_logged_in(url: str) -> bool:
    host = (urlparse(url or '').netloc or '').lower()
    if 'pinduoduo.com' not in host:
        return False
    if _pdd_url_path_is_login(url):
        return False
    path = _pdd_url_path(url)
    if any(m in path for m in _PDD_LOGGED_IN_PATH_MARKERS):
        return True
    return bool(path and path not in ('/', ''))


class PinduoduoClient:
    """拼多多自动化客户端"""
    
    def __init__(self, page: Optional[Page] = None):
        """
        初始化拼多多客户端
        
        Args:
            page: Playwright Page对象，如果不提供则需要后续设置
        """
        self.page = page
        self.status_path = self._get_status_path()
        self.target_url = Config.PINDUODUO_TARGET_URL
        # 确保目录存在
        self.status_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_status_path(self) -> Path:
        """
        获取状态文件路径
        使用安全的数据目录，避免权限问题
        """
        status_path = Config.PINDUODUO_STATUS_PATH
        if status_path is None:
            # 使用默认的用户数据目录
            return get_safe_data_path('cookies/pinduoduo_status.json')
        elif Path(status_path).is_absolute():
            return Path(status_path)
        else:
            # 相对路径，使用安全路径处理
            return get_safe_data_path(status_path)
    
    def set_page(self, page: Page):
        """
        设置Playwright Page对象
        
        Args:
            page: Playwright Page对象
        """
        self.page = page

    def execute_automation(self, url: Optional[str] = None) -> Dict[str, Any]:
        """
        执行自动化操作（当前仅检测登录状态）
        这是自动化操作的入口方法
        
        Args:
            url: 目标URL，如果不提供则使用默认URL
            
        Returns:
            执行结果字典
        """
        if not self.page:
            return {
                "success": False,
                "intercepted": False,
                "message": "Page对象未设置"
            }
        
        target = url or self.target_url
        
        try:
            # 访问目标页面
            logger.info(f"正在访问: {target}")
            self.page.goto(target, wait_until='domcontentloaded', timeout=30000)
            
            # 等待页面加载和导航完成
            # 先等待 DOM 加载完成，然后等待网络空闲，确保页面完全加载
            try:
                self.page.wait_for_load_state('domcontentloaded', timeout=5000)
                self.page.wait_for_load_state('networkidle', timeout=10000)
            except:
                # 如果超时，继续执行，至少 DOM 应该已经加载
                pass
            
            # 检测当前URL是否包含login（被拦截）
            # 等待页面稳定后，page.url 应该已经更新到实际 URL
            current_url = self.page.url
            logger.info(f"当前URL: {current_url}")
            
            if 'login' in current_url.lower():
                # 被拦截到登录页面
                logger.warning("检测到被拦截到登录页面")

                # 发送飞书通知
                try:
                    _notify_login_alert("pinduoduo")
                    logger.info("已发送飞书登录通知")
                except Exception as _ex:
                    logger.warning("飞书登录通知发送失败: %s", _ex)
                
                # 记录失败状态
                self._save_execution_status(success=False, message="被拦截到登录页面")
                
                return {
                    "success": False,
                    "intercepted": True,
                    "message": "被拦截到登录页面，已发送飞书通知"
                }
            else:
                # 未被拦截，执行成功
                logger.info("未被拦截，执行成功")
                
                # 记录成功状态
                self._save_execution_status(success=True, message="自动化执行成功")
                
                # 抓取最近30天订单数据
                logger.info("开始抓取最近30天订单数据...")
                order_result = self.fetch_recent_orders()
                
                return {
                    "success": True,
                    "intercepted": False,
                    "message": "执行成功",
                    "order_result": order_result
                }
        
        except TimeoutError:
            logger.error("页面加载超时")
            self._save_execution_status(success=False, message="页面加载超时")
            return {
                "success": False,
                "intercepted": False,
                "message": "页面加载超时"
            }
        except Exception as e:
            logger.error(f"执行自动化操作失败: {e}", exc_info=True)
            self._save_execution_status(success=False, message=f"执行失败: {str(e)}")
            return {
                "success": False,
                "intercepted": False,
                "message": f"执行失败: {str(e)}"
            }
    
    def fetch_recent_orders(self) -> Dict[str, Any]:
        """
        获取最近30天的订单数据并缓存到本地
        
        Returns:
            执行结果字典
        """
        if not self.page:
            return {
                "success": False,
                "message": "Page对象未设置"
            }
        
        order_list_url = "https://mms.pinduoduo.com/orders/list"
        
        # 用于存储捕获的请求信息列表，每个item包含headers等信息
        captured_requests = []
        
        def handle_request(request):
            """处理网络请求，捕获包含 anti-content 的 XHR 请求信息"""
            # 检查是否是 XHR 或 fetch 请求
            resource_type = request.resource_type
            if resource_type in ['xhr', 'fetch']:
                # 获取请求头
                headers = dict(request.headers) if request.headers else {}
                
                # 检查请求头中是否包含 anti-content 字段
                if 'anti-content' in headers or 'antiContent' in headers:
                    url = request.url
                    logger.info(f"捕获到包含 anti-content 的 XHR 请求: {url} (类型: {resource_type})")
                    
                    # 获取POST请求体
                    post_data = None
                    post_data_parsed = None
                    try:
                        post_data = request.post_data
                        if post_data:
                            # 尝试解析JSON格式的请求体
                            try:
                                post_data_parsed = json.loads(post_data)
                                logger.info(f"请求体内容: {json.dumps(post_data_parsed, ensure_ascii=False, indent=2)}")
                            except:
                                logger.info(f"请求体内容（非JSON）: {post_data}")
                    except Exception as e:
                        logger.warning(f"获取请求体失败: {e}")
                    
                    # 添加到捕获列表
                    captured_requests.append({
                        "url": url,
                        "method": request.method,
                        "resource_type": resource_type,
                        "headers": headers,
                        "post_data": post_data,
                        "post_data_parsed": post_data_parsed,
                        "timestamp": datetime.now().isoformat()
                    })
                    
                    logger.info(f"已捕获 {len(captured_requests)} 个包含 anti-content 的 XHR 请求")
        
        try:
            # 0. 设置请求监听器（在访问页面之前）
            logger.info("设置网络请求监听器...")
            self.page.on("request", handle_request)
            
            # 1. 进入订单列表页面
            # 注意：使用 domcontentloaded 而不是 networkidle，因为现代SPA页面可能有持续的网络请求
            # 导致永远无法达到 networkidle 状态
            logger.info(f"正在访问订单列表页面: {order_list_url}")
            self.page.goto(order_list_url, wait_until='domcontentloaded', timeout=30000)
            
            # 等待页面基本加载完成
            try:
                self.page.wait_for_load_state('load', timeout=10000)
            except:
                logger.warning("等待 load 状态超时，继续执行...")
            
            # 尝试等待网络空闲，但设置较短的超时时间（5秒）
            # 如果超时也不影响，因为 DOM 已经加载完成
            try:
                self.page.wait_for_load_state('networkidle', timeout=5000)
                logger.info("页面网络已空闲")
            except:
                logger.warning("等待 networkidle 超时，但 DOM 已加载，继续执行...")
            
            # 等待一段时间，确保页面自动发起的AJAX请求被捕获
            logger.info("等待页面自动发起AJAX请求...")
            time.sleep(3)
            
            # 如果已经捕获到请求，保存请求信息
            if captured_requests:
                logger.info(f"成功捕获到 {len(captured_requests)} 个 XHR 请求")
                # 保存请求信息到文件
                request_info_path = get_safe_data_path('cache/pinduoduo_request_info.json')
                request_info_path.parent.mkdir(parents=True, exist_ok=True)
                
                # 准备保存的请求信息（保存整个列表）
                request_info = {
                    "capture_time": datetime.now().isoformat(),
                    "total_count": len(captured_requests),
                    "requests": captured_requests
                }
                
                with open(request_info_path, 'w', encoding='utf-8') as f:
                    json.dump(request_info, f, ensure_ascii=False, indent=2)
                
                logger.info(f"请求信息已保存到: {request_info_path}")
            else:
                logger.warning("未捕获到目标API请求，可能页面未自动发起请求")
            
            # 2. 准备 fetch 脚本
            # 计算30天的时间范围（Unix时间戳，秒）
            end_time = int(time.time())
            start_time = end_time - (30 * 24 * 60 * 60)
            
            
            # 处理 captured_requests 里面所有的 headers，转换为 JavaScript 可用的格式
            # 提取所有请求的 headers 列表
            if captured_requests and len(captured_requests) > 0:
                headers_list = [request["headers"] for request in captured_requests]
            else:
                # 如果没有捕获到请求，使用默认请求头
                headers_list = [{
                    "accept": "*/*",
                    "accept-language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
                    "cache-control": "no-cache",
                    "content-type": "application/json",
                    "pragma": "no-cache",
                    "priority": "u=1, i",
                    "sec-ch-ua": '"Chromium";v="143", "Not A(Brand";v="24"',
                    "sec-ch-ua-mobile": "?0",
                    "sec-ch-ua-platform": '"Windows"',
                    "sec-fetch-dest": "empty",
                    "sec-fetch-mode": "cors",
                    "sec-fetch-site": "same-origin",
                    "upgrade-insecure-requests": "1"
                }]
                logger.warning("未捕获到请求头，使用默认请求头")
            
            #  从第五个截取headers_list， 前面的有的请求有问题
            headers_list = headers_list[4:]
            # 将 headers 列表转换为 JSON 字符串，然后转义以便嵌入到 JavaScript 字符串中
            headers_list_json = json.dumps(headers_list, ensure_ascii=False)
            # 转义 JavaScript 字符串中的反斜杠、引号和换行符
            headers_list_js_escaped = headers_list_json.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
            
            # 准备请求体：按当前逻辑计算时间（最近30天）
            end_time = int(time.time())
            start_time = end_time - (30 * 24 * 60 * 60)
           
            # 构建 fetch 脚本，在 JavaScript 中完成分页逻辑，获取最多5页数据
            fetch_script = f"""
            async () => {{
                const headersList = JSON.parse("{headers_list_js_escaped}");
                const apiUrl = "https://mms.pinduoduo.com/mangkhut/mms/recentOrderList?t=1&pageNumber=";
                const maxPages = 5;
                const pageSize = 20;
                const allPageItems = [];
                
                // 辅助函数：获取单页数据
                const fetchPage = async (pageNumber) => {{
                    // 使用对应页面的 headers，如果列表不够长则使用最后一个
                    const headers = headersList[pageNumber - 1] || headersList[headersList.length - 1] || {{}};
                    
                    const body = {{
                        "orderType": 0,
                        "afterSaleType": 0,
                        "remarkStatus": -1,
                        "urgeShippingStatus": -1,
                        "groupStartTime": {start_time},   
                        "groupEndTime": {end_time},     
                        "pageNumber": pageNumber,
                        "pageSize": pageSize,
                        "sortType": 7,
                        "hideRegionBlackDelayShipping": false,
                        "mobile": ""
                    }};
                    const response = await fetch(apiUrl+pageNumber, {{
                        "headers": headers,
                        "referrer": "{order_list_url}",
                        "body": JSON.stringify(body),
                        "method": "POST",
                        "mode": "cors",
                        "credentials": "include"
                    }});
                    return await response.json();
                }};
                
                // 获取第一页，获取总页数
                const firstPageData = await fetchPage(1);
                if (!firstPageData || !firstPageData.result) {{
                    return firstPageData;
                }}
                
                const totalItemNum = firstPageData.result.totalItemNum || 0;
                const firstPageItems = firstPageData.result.pageItems || [];
                allPageItems.push(...firstPageItems);
                
                // 计算总页数（最多获取5页）
                const totalPages = Math.min(Math.ceil(totalItemNum / pageSize), maxPages);
                
                // 如果有多页，使用 Promise.all 并发获取剩余页面（最多到第5页）
                // 因为每个请求使用不同的 headers，不会被风控
                if (totalPages > 1) {{
                    // 创建所有页面的请求 Promise
                    const pagePromises = [];
                    for (let pageNum = 2; pageNum <= totalPages; pageNum++) {{
                        pagePromises.push(fetchPage(pageNum));
                    }}
                    
                    // 并发执行所有请求
                    const pageResults = await Promise.all(pagePromises);
                    
                    // 合并所有页面的数据
                    pageResults.forEach((pageData) => {{
                        if (pageData && pageData.result && pageData.result.pageItems) {{
                            allPageItems.push(...pageData.result.pageItems);
                        }}
                    }});
                }}
                
                // 构建返回结果，合并所有页面的数据
                const result = {{
                    ...firstPageData,
                    result: {{
                        ...firstPageData.result,
                        pageItems: allPageItems,
                        totalItemNum: allPageItems.length  // 更新为实际获取的数量
                    }}
                }};
                
                return result;
            }}
            """
            
            logger.info("执行 fetch 请求获取订单数据（最多5页）...")
            order_data = self.page.evaluate(fetch_script)
            
            if order_data:
                # 3. 缓存数据到本地
                cache_path = self._get_orders_cache_path()
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                
                # 添加抓取时间
                result = {
                    "fetch_time": datetime.now().isoformat(),
                    "data": order_data
                }
                
                with open(cache_path, 'w', encoding='utf-8') as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                
                # 获取统计数据
                page_items = order_data.get('result', {}).get('pageItems', []) if isinstance(order_data, dict) else []
                total_item_num = order_data.get('result', {}).get('totalItemNum', 0) if isinstance(order_data, dict) else 0
                data_count = len(page_items)
                
                logger.info(f"订单数据已成功缓存到: {cache_path}，共获取 {data_count} 条订单数据")
                
                # 构建返回结果，包含捕获的请求信息
                return_result = {
                    "success": True,
                    "message": f"成功获取订单数据并缓存（共 {data_count} 条，最多5页）",
                    "data_count": data_count,
                    "total_item_num": total_item_num,
                    "cache_path": str(cache_path)
                }
                
                # 如果捕获到了请求信息，添加到返回结果中
                if captured_requests:
                    # 返回所有捕获到的请求信息
                    return_result["captured_requests"] = captured_requests
                    return_result["captured_requests_count"] = len(captured_requests)
                
                # 当获取到order_data.get('result', {}).get('pageItems', [])时，将数据存入飞书表格
                page_items = order_data.get('result', {}).get('pageItems', [])
                if page_items:
                    logger.info(f"开始同步 {len(page_items)} 条订单数据到飞书表格")
                    sync_result = sync_orders_to_feishu(page_items)
                    if sync_result.get('success'):
                        logger.info(f"订单数据同步完成: {sync_result.get('message')}")
                        return_result["feishu_sync"] = sync_result
                    else:
                        logger.error(f"订单数据同步失败: {sync_result.get('message')}")
                        return_result["feishu_sync"] = sync_result
                    

                return return_result
            else:
                return {
                    "success": False,
                    "message": "获取订单数据为空",
                    "captured_requests": captured_requests if captured_requests else [],
                    "captured_requests_count": len(captured_requests) if captured_requests else 0
                }
                
        except Exception as e:
            logger.error(f"获取订单数据失败: {e}", exc_info=True)
            return {
                "success": False,
                "message": f"获取订单数据失败: {str(e)}",
                "captured_requests": captured_requests if captured_requests else [],
                "captured_requests_count": len(captured_requests) if captured_requests else 0
            }

    def _get_orders_cache_path(self) -> Path:
        """获取订单缓存文件路径"""
        return get_safe_data_path('cache/pinduoduo_orders_recent.json')

    def _save_execution_status(self, success: bool, message: str):
        """
        保存执行状态到文件
        
        Args:
            success: 是否执行成功
            message: 状态消息
        """
        try:
            # 读取现有状态
            if self.status_path.exists():
                with open(self.status_path, 'r', encoding='utf-8') as f:
                    status_data = json.load(f)
            else:
                status_data = {
                    "last_success": None,
                    "last_failure": None,
                    "last_execution": None,
                    "status": "unknown",
                    "message": ""
                }
            
            # 更新状态
            now = datetime.now().isoformat()
            status_data["last_execution"] = now
            
            if success:
                status_data["last_success"] = now
                status_data["status"] = "success"
            else:
                status_data["last_failure"] = now
                status_data["status"] = "failed"
            
            status_data["message"] = message
            
            # 保存到文件
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.status_path, 'w', encoding='utf-8') as f:
                json.dump(status_data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"执行状态已保存: {message}")
        
        except Exception as e:
            logger.error(f"保存执行状态失败: {e}", exc_info=True)
    
    def get_last_execution_status(self) -> Dict[str, Any]:
        """
        获取最后一次执行状态
        
        Returns:
            状态字典
        """
        if not self.status_path.exists():
            return {
                "last_success": None,
                "last_failure": None,
                "last_execution": None,
                "status": "unknown",
                "message": "尚未执行过自动化操作"
            }
        
        try:
            with open(self.status_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"读取执行状态失败: {e}")
            return {
                "last_success": None,
                "last_failure": None,
                "last_execution": None,
                "status": "error",
                "message": f"读取状态失败: {str(e)}"
            }
    
    def _screenshot_login_qrcode(self, *, fast: bool = False) -> Optional[str]:
        """从当前登录页截取二维码（Playwright 后台浏览器画面，非用户桌面截图）。"""
        logger.info("等待登录页二维码元素…")
        qr_selectors = [
            '.qr-code canvas',
            'div.qr-code canvas',
            'canvas[class*="qr"]',
            '[class*="qr-code"] canvas',
        ]
        if not fast:
            qr_selectors.extend([
                'img[alt*="二维码"]',
                'img[src*="qr"]',
                '.qrcode img',
                '#qrcode img',
                '[class*="qrcode"] img',
                'img[class*="qr"]',
                'canvas',
            ])
        per_selector_ms = 2000 if fast else 5000
        qr_element = None
        qr_selector = None
        for selector in qr_selectors:
            try:
                element = self.page.wait_for_selector(selector, timeout=per_selector_ms, state='visible')
                if element:
                    logger.info("找到二维码元素: %s", selector)
                    qr_element = element
                    qr_selector = selector
                    break
            except TimeoutError:
                continue
            except Exception as e:
                logger.debug("选择器 %s 查找失败: %s", selector, e)
                continue

        if qr_element and qr_selector and 'canvas' in qr_selector:
            time.sleep(0.2 if fast else 0.5)

        if not qr_element:
            logger.warning("未找到二维码元素，截取登录页视口作为二维码")
            try:
                screenshot_bytes = self.page.screenshot(full_page=False)
                return f"data:image/png;base64,{base64.b64encode(screenshot_bytes).decode('utf-8')}"
            except Exception as e:
                logger.error("登录页截图失败: %s", e, exc_info=True)
                return None

        try:
            qr_element.wait_for_element_state('visible', timeout=2000)
            screenshot_bytes = qr_element.screenshot()
            logger.info("二维码元素截图成功 (%s)", qr_selector)
            return f"data:image/png;base64,{base64.b64encode(screenshot_bytes).decode('utf-8')}"
        except Exception as e:
            logger.warning("二维码元素截图失败: %s，改截整页", e)
            try:
                screenshot_bytes = self.page.screenshot(full_page=False)
                return f"data:image/png;base64,{base64.b64encode(screenshot_bytes).decode('utf-8')}"
            except Exception as e2:
                logger.error("整页截图失败: %s", e2, exc_info=True)
                return None

    def _navigate_for_login_qrcode(
        self,
        *,
        skip_initial_navigation: bool,
        force_relogin: bool,
    ) -> None:
        if skip_initial_navigation:
            logger.info("show_login_qrcode: 使用当前页判断登录/二维码")
            try:
                self.page.wait_for_load_state('domcontentloaded', timeout=5000)
            except Exception:
                pass
            return

        if force_relogin:
            target = (
                getattr(Config, 'PINDUODUO_ERP_ORDER_AUDIT_URL', None)
                or 'https://mms.pinduoduo.com/erp/order/audit'
            )
            logger.info("重新登录：打开 ERP 页触发登录: %s", target)
        else:
            target = self.target_url
            logger.info("正在访问首页: %s", target)

        self.page.goto(target, wait_until='domcontentloaded', timeout=120000)
        try:
            self.page.bring_to_front()
        except Exception as e:
            logger.debug("bring_to_front: %s", e)
        try:
            self.page.wait_for_load_state('domcontentloaded', timeout=8000)
            self.page.wait_for_load_state('networkidle', timeout=12000)
        except Exception:
            pass

        if force_relogin and not _pdd_url_path_is_login(self.page.url or ''):
            for login_url in (
                'https://mms.pinduoduo.com/login',
                'https://mms.pinduoduo.com/passport/login',
            ):
                if _pdd_url_path_is_login(self.page.url or ''):
                    break
                logger.info("仍未到登录页，尝试: %s", login_url)
                try:
                    self.page.goto(login_url, wait_until='domcontentloaded', timeout=60000)
                    self.page.wait_for_load_state('domcontentloaded', timeout=8000)
                except Exception as e:
                    logger.warning("打开登录 URL 失败 %s: %s", login_url, e)

    def _wait_login_qrcode_canvas(self, timeout_ms: int = 5000) -> bool:
        """等待登录页二维码 canvas 可见。"""
        if not self.page:
            return False
        try:
            self.page.wait_for_selector('.qr-code canvas', timeout=timeout_ms, state='visible')
            return True
        except Exception:
            return False

    def _refresh_login_page_for_qrcode(self) -> None:
        """快速刷新：等同人在当前页按 F5，不做点击、跳转等模拟操作。"""
        if not self.page:
            return
        url = self.page.url or ''
        logger.info("刷新二维码：reload 当前页 %s", url or '(blank)')
        self.page.reload(wait_until='domcontentloaded', timeout=20000)
        self._wait_login_qrcode_canvas(5000)

    def _import_desktop_cookies(self) -> int:
        """
        把拼多多桌面客户端的会话 cookie 注入当前 Playwright context。
        仅在 Config.PDD_DESKTOP_COOKIE_IMPORT 开启、且依赖可用时执行。
        返回注入条数（0 表示未注入或失败）。
        """
        if not getattr(Config, 'PDD_DESKTOP_COOKIE_IMPORT', False):
            return 0
        if _pdd_desktop_cookies is None:
            logger.debug("桌面端 cookie 模块未加载，跳过注入")
            return 0
        if not self.page:
            return 0
        try:
            ctx = self.page.context
        except Exception as e:
            logger.debug("获取 context 失败: %s", e)
            return 0
        user_data_dir = getattr(Config, 'PDD_DESKTOP_USER_DATA_DIR', None)
        profile = getattr(Config, 'PDD_DESKTOP_PROFILE', None)
        ud = None
        if user_data_dir:
            from pathlib import Path
            ud = Path(user_data_dir)
        try:
            cookies = _pdd_desktop_cookies.get_playwright_cookies(
                user_data_dir=ud, profile=profile
            )
        except Exception as e:
            logger.warning("读取拼多多桌面端 cookie 失败: %s", e)
            return 0
        if not cookies:
            logger.info("桌面端无可复用 cookie（可能未登录 ERP）")
            return 0
        n = _pdd_desktop_cookies.import_cookies_to_context(ctx, cookies)
        logger.info("已从拼多多桌面端注入 %d 条 cookie 到 Playwright context", n)
        return n

    def _account_credentials(self) -> tuple:
        username = (getattr(Config, 'PINDUODUO_USERNAME', '') or '').strip()
        password = (getattr(Config, 'PINDUODUO_PASSWORD', '') or '').strip()
        return username, password

    def _account_login_tab(self, page, timeout_ms: int = 15000):
        """登录页是前端渲染的，URL 到了不等于「账号登录」已经出现。"""
        selectors = (
            '[data-tracking-click-viewid="password_log"]',
            'text=账号登录',
        )
        timeout_ms = getattr(self, '_account_tab_timeout_ms', timeout_ms)
        deadline = time.monotonic() + max(0, timeout_ms) / 1000
        while True:
            targets = [page]
            for frame in getattr(page, 'frames', None) or []:
                if frame is not page:
                    targets.append(frame)
            for target in targets:
                for sel in selectors:
                    try:
                        loc = target.locator(sel)
                        if loc.count() > 0:
                            return loc.first
                    except Exception:
                        continue
            if time.monotonic() >= deadline:
                return None
            try:
                page.wait_for_timeout(400)
            except Exception:
                return None

    def _login_form_missing_hint(self, page) -> str:
        text = ''
        try:
            text = page.evaluate(
                "() => (document.body && document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 180)"
            ) or ''
        except Exception:
            text = ''
        logger.warning(
            "登录页未找到「账号登录」 url=%s text=%s",
            getattr(page, 'url', ''),
            text,
        )
        for hint in ('验证码', '滑块', '安全验证', '请完成验证'):
            if hint in text:
                return f'登录页未出现账号登录，页面提示含「{hint}」。请在弹出的浏览器窗口处理后再试'
        return '登录页未找到「账号登录」。请再点一次重新登录'

    def login_with_account(self) -> Dict[str, Any]:
        """
        在商家后台登录页切换到「账号登录」并提交 .env 中的账号密码。

        Returns:
            ok: 已离开登录页
            skipped: 未配置账号或密码，调用方应回退扫码
            throttled: 被登录节流拦截（今日次数超限 / 间隔不足），调用方应回退扫码
            error: 已尝试但未登录成功（不含密码）
        """
        if not self.page:
            return {'ok': False, 'skipped': False, 'error': 'Page对象未设置'}

        username, password = self._account_credentials()
        if not username or not password:
            return {
                'ok': False,
                'skipped': True,
                'error': '未配置 PINDUODUO_USERNAME / PINDUODUO_PASSWORD',
            }

        page = self.page

        # —— 登录节流：拼多多会把短时间内多次密码登录判为异常登录并风控 ——
        gate = _login_audit.check_login_allowed()
        if not gate['allowed']:
            _login_audit.write_event(
                'password_login_blocked',
                outcome='blocked',
                reason=gate['reason'],
                account=username,
                page_url=page.url or '',
                extra={'used_today': gate['used_today'], 'limit': gate['limit'],
                       'retry_after_seconds': gate['retry_after_seconds']},
            )
            return {
                'ok': False,
                'skipped': False,
                'throttled': True,
                'error': gate['reason'],
            }

        logger.info("切换到账号登录，账号=%s（今日第 %d 次）", username, gate['used_today'] + 1)
        try:
            tab = self._account_login_tab(page)
            if tab is None:
                reason = self._login_form_missing_hint(page)
                _login_audit.write_event(
                    'password_login_failed', outcome='failed', reason=reason,
                    account=username, page_url=page.url or '',
                )
                return {'ok': False, 'skipped': False, 'error': reason}
            tab.click()
            page.wait_for_selector('#passwordId', state='visible', timeout=8000)
            page.locator('#usernameId').fill(username)
            page.locator('#passwordId').fill(password)
            submit = page.locator('[data-tracking-click-viewid="account_login_confirmation"]')
            if submit.count() == 0:
                submit = page.get_by_role('button', name='登录')
            if submit.count() == 0:
                reason = '登录页未找到登录按钮'
                _login_audit.write_event(
                    'password_login_failed', outcome='failed', reason=reason,
                    account=username, page_url=page.url or '',
                )
                return {'ok': False, 'skipped': False, 'error': reason}
            # 真正提交密码前落一条 attempt（节流计数以此为准）
            _login_audit.write_event(
                'password_login_attempt', outcome='submitted', reason='提交账号密码',
                account=username, page_url=page.url or '',
            )
            submit.first.click()
        except Exception as e:
            logger.warning("提交账号登录失败: %s", e)
            _login_audit.write_event(
                'password_login_failed', outcome='failed', reason=f'提交账号登录失败: {e}',
                account=username, page_url=page.url or '',
            )
            return {'ok': False, 'skipped': False, 'error': f'提交账号登录失败: {e}'}

        blocked_hints = (
            '账号或密码',
            '密码错误',
            '账号不存在',
            '验证码',
            '滑块',
            '安全验证',
            '请完成验证',
            '风险',
        )
        for _ in range(20):
            page.wait_for_timeout(1000)
            current = page.url or ''
            if not _pdd_url_path_is_login(current):
                logger.info("账号登录成功，当前 URL=%s", current)
                _login_audit.write_event(
                    'password_login_success', outcome='ok', reason='已离开登录页',
                    account=username, page_url=current,
                )
                return {'ok': True, 'skipped': False}
            compact = self._login_page_text_compact()
            for hint in blocked_hints:
                if hint in compact:
                    logger.warning("账号登录被页面拦住: %s", hint)
                    reason = f'账号登录未完成，页面提示含「{hint}」。请在弹出的浏览器窗口处理后再试'
                    _login_audit.write_event(
                        'password_login_failed', outcome='failed', reason=reason,
                        account=username, page_url=current, extra={'hint': hint},
                    )
                    return {
                        'ok': False,
                        'skipped': False,
                        'error': reason,
                    }
        reason = '账号已提交，仍停在登录页。请查看弹出的浏览器窗口'
        _login_audit.write_event(
            'password_login_failed', outcome='failed', reason=reason,
            account=username, page_url=page.url or '',
        )
        return {
            'ok': False,
            'skipped': False,
            'error': reason,
        }

    def _finish_account_login(self, acct: Dict[str, Any]):
        """把 login_with_account 的结果转成登录接口的返回值。未配置时返回 None，交给扫码。"""
        if acct.get('skipped'):
            return None
        if acct.get('ok'):
            self._save_execution_status(success=True, message="账号登录成功")
            return "ALREADY_LOGGED_IN"
        # 被节流：不提交密码，直接回退扫码（返回 None 让调用方截二维码）
        if acct.get('throttled'):
            logger.warning("账号登录已被节流，回退扫码: %s", acct.get('error'))
            self._save_execution_status(
                success=False, message=f"账号登录已节流：{acct.get('error')}"
            )
            return None
        return {'account_login_error': acct.get('error') or '账号登录失败'}

    def show_login_qrcode(
        self,
        skip_initial_navigation: bool = False,
        force_relogin: bool = False,
        refresh_qrcode: bool = False,
    ) -> Optional[str]:
        """
        显示登录二维码（如果需要）
        
        逻辑：
        1. 默认先访问首页；force_relogin=True 时打开 ERP 审核页（易触发登录）
        2. skip_initial_navigation=True 则用当前页（订单/ERP 被重定向到登录时）
        3. refresh_qrcode=True 时 reload 登录页后截取新二维码（过期刷新）
        4. 二维码来自 **Playwright 后台浏览器** 内登录页 canvas/区域截图，经 base64 给前端展示
        
        Returns:
            二维码图片的Base64编码，如果已登录或失败返回None
            特殊返回值 "ALREADY_LOGGED_IN" 表示已经登录，不需要二维码
        """
        if not self.page:
            logger.error("Page对象未设置，无法显示二维码")
            return None
        
        try:
            if refresh_qrcode:
                logger.info("刷新登录页后优先账号登录")
                self._refresh_login_page_for_qrcode()
                account_result = self._finish_account_login(self.login_with_account())
                if account_result is not None:
                    return account_result
                return self._screenshot_login_qrcode(fast=True)

            # 非强制重登时，优先复用拼多多桌面客户端的登录态 cookie，能跳过扫码
            injected = 0
            if not force_relogin:
                injected = self._import_desktop_cookies()

            self._navigate_for_login_qrcode(
                skip_initial_navigation=skip_initial_navigation,
                force_relogin=force_relogin,
            )

            current_url = self.page.url or ''
            logger.info("当前URL: %s", current_url)

            # 已注入桌面 cookie 且当前在登录页时，再尝试直接跳 ERP 目标页，
            # 若桌面会话仍有效即可免扫码；失效则回到登录页截二维码
            if (
                injected
                and not force_relogin
                and _pdd_url_path_is_login(current_url)
                and not skip_initial_navigation
            ):
                logger.info("已注入桌面 cookie 但仍在登录页，尝试直接跳 ERP 验证会话")
                try:
                    target = (
                        getattr(Config, 'PINDUODUO_ERP_ORDER_AUDIT_URL', None)
                        or self.target_url
                    )
                    self.page.goto(target, wait_until='domcontentloaded', timeout=60000)
                    self.page.wait_for_load_state('domcontentloaded', timeout=8000)
                except Exception as e:
                    logger.warning("尝试跳 ERP 失败: %s", e)
                current_url = self.page.url or ''
                logger.info("跳转后 URL: %s", current_url)

            if _pdd_url_path_is_login(current_url):
                logger.info("检测到登录页，优先账号登录")
                account_result = self._finish_account_login(self.login_with_account())
                if account_result is not None:
                    return account_result
                logger.info("未配置账号密码，截取二维码")
                return self._screenshot_login_qrcode()

            if force_relogin:
                logger.warning("重新登录：未能进入登录页，URL=%s", current_url)
                return None

            logger.info("未被拦截，已经登录成功")
            try:
                self.page.wait_for_load_state('networkidle', timeout=5000)
            except Exception:
                pass
            self._save_execution_status(success=True, message="登录成功（无需扫码）")
            return "ALREADY_LOGGED_IN"
        
        except TimeoutError:
            logger.error("页面加载超时")
            return None
        except Exception as e:
            logger.error(f"获取登录二维码失败: {e}", exc_info=True)
            return None
    
    def check_login_complete(self, timeout: int = 60) -> bool:
        """
        检查是否登录完成（轮询检查URL变化和页面内容）
        
        Args:
            timeout: 超时时间（秒）
            
        Returns:
            是否登录成功
        """
        if not self.page:
            logger.error("Page对象未设置，无法检查登录状态")
            return False
        
        try:
            # 如果timeout为0，只检查一次不等待
            if timeout == 0:
                return self._check_login_status_once()
            
            # timeout > 0，轮询检查
            start_time = time.time()
            check_interval = 1  # 每秒检查一次
            
            while time.time() - start_time < timeout:
                if self._check_login_status_once():
                    return True
                
                # 等待后再检查
                time.sleep(check_interval)
            
            logger.warning(f"等待登录超时（{timeout}秒）")
            return False
        
        except Exception as e:
            logger.error(f"检查登录状态失败: {e}", exc_info=True)
            return False
    
    def _login_page_text_compact(self) -> str:
        snippets = []
        try:
            snippets.append(
                self.page.evaluate(
                    "() => (document.body && document.body.innerText) ? document.body.innerText : ''"
                )
                or ''
            )
        except Exception:
            pass
        for frame in self.page.frames:
            if frame is self.page.main_frame:
                continue
            try:
                snippets.append(
                    frame.evaluate(
                        "() => (document.body && document.body.innerText) ? document.body.innerText : ''"
                    )
                    or ''
                )
            except Exception:
                continue
        return ''.join(''.join(s.split()) for s in snippets)

    def _log_all_tab_urls(self) -> None:
        try:
            urls = []
            for i, p in enumerate(self.page.context.pages):
                try:
                    urls.append(f'[{i}]{(p.url or "")[:120]}')
                except Exception:
                    urls.append(f'[{i}]?')
            logger.info('当前标签页: %s', ' | '.join(urls))
        except Exception as e:
            logger.debug('列举标签页失败: %s', e)

    def _find_logged_in_tab_url(self) -> Optional[str]:
        """其它标签若已进商家后台，返回其 URL（同 context Cookie 可复用）。"""
        try:
            for p in self.page.context.pages:
                try:
                    url = p.url or ''
                    if not _pdd_url_path_is_login(url) and _pdd_url_path_suggests_logged_in(url):
                        return url
                except Exception:
                    continue
        except Exception:
            pass
        return None

    def _wait_leave_login_or_done_text(self, wait_sec: float = 12.0) -> bool:
        """扫码确认后优先等页面自己跳转，不要过早 goto home。"""
        deadline = time.time() + wait_sec
        while time.time() < deadline:
            url = self.page.url or ''
            if not _pdd_url_path_is_login(url) and _pdd_url_path_suggests_logged_in(url):
                return True
            other = self._find_logged_in_tab_url()
            if other:
                logger.info('其它标签已登录: %s，主标签跳转首页', other[:120])
                self._try_finish_login_navigation()
                return not _pdd_url_path_is_login(self.page.url or '')
            compact = self._login_page_text_compact()
            if any(t in compact for t in _PDD_LOGIN_DONE_TEXT):
                logger.info('登录页出现「登录成功/正在跳转」类文案，稍等自动跳转')
                time.sleep(1.5)
                if not _pdd_url_path_is_login(self.page.url or ''):
                    return True
                self._try_finish_login_navigation()
                return not _pdd_url_path_is_login(self.page.url or '')
            if any(t in compact for t in _PDD_SCANNED_WAITING_TEXT):
                logger.info('已扫码，等待手机确认登录… URL=%s', (self.page.url or '')[:120])
            time.sleep(1.0)
        return False

    def _try_finish_login_navigation(self) -> None:
        target = self.target_url or 'https://mms.pinduoduo.com/home'
        logger.info('尝试跳转商家后台: %s', target)
        try:
            self.page.goto(target, wait_until='domcontentloaded', timeout=45000)
        except Exception as e:
            logger.warning('登录后跳转失败: %s', e)
        try:
            self.page.wait_for_load_state('domcontentloaded', timeout=8000)
        except Exception:
            pass
        after = self.page.url or ''
        if _pdd_url_path_is_login(after):
            logger.warning(
                '跳转后仍被拦回登录页（会话未建立）: %s — 请重新点「重新登录」扫最新二维码，并在手机上点确认',
                after[:160],
            )

    def _mark_logged_in_success(self, current_url: str) -> bool:
        logger.info('检测到已登录 - URL: %s', current_url)
        try:
            self.page.wait_for_load_state('networkidle', timeout=5000)
        except Exception:
            pass
        self._save_execution_status(success=True, message='登录成功')
        return True

    def _page_looks_logged_in(self, url: str, page: Optional[Page] = None) -> bool:
        page = page or self.page
        if _pdd_url_path_is_login(url):
            return False
        if _pdd_url_path_suggests_logged_in(url) or '/home' in _pdd_url_path(url):
            return True
        indicators = [
            '[data-testid="beast-core-table-middle-thead"]',
            '[data-testid="beast-core-table"]',
            '.mms-header',
            '[class*="MmsHeader"]',
        ]
        for indicator in indicators:
            try:
                if page.query_selector(indicator):
                    return True
            except Exception:
                continue
        return False

    def _check_login_status_once(self, *, _finalize_attempted: bool = False) -> bool:
        """
        检查一次登录状态（不等待）
        
        Returns:
            是否已登录
        """
        if not self.page:
            return False
        try:
            try:
                self.page.wait_for_load_state('domcontentloaded', timeout=2000)
            except Exception:
                pass

            current_url = self.page.url or ''
            logger.debug('当前URL: %s', current_url)

            other = self._find_logged_in_tab_url()
            if other and _pdd_url_path_is_login(current_url):
                self._log_all_tab_urls()
                logger.info('主标签仍在登录页，但其它标签已登录，同步跳转')
                if not _finalize_attempted:
                    self._try_finish_login_navigation()
                    return self._check_login_status_once(_finalize_attempted=True)

            on_login_path = _pdd_url_path_is_login(current_url)
            if on_login_path:
                compact = self._login_page_text_compact()
                if any(t in compact for t in _PDD_LOGIN_DONE_TEXT):
                    logger.info('登录页出现登录完成文案，等待跳转')
                    if not _finalize_attempted:
                        if self._wait_leave_login_or_done_text(wait_sec=10):
                            return self._check_login_status_once(_finalize_attempted=True)
                        self._try_finish_login_navigation()
                        return self._check_login_status_once(_finalize_attempted=True)
                elif any(t in compact for t in _PDD_SCANNED_WAITING_TEXT):
                    # 只扫了码、未确认时不要 goto home（日志里曾因此撞回 login）
                    logger.info(
                        '登录页提示已扫码/待手机确认（尚未判定登录成功）URL=%s',
                        current_url[:140],
                    )
                    if not _finalize_attempted and self._wait_leave_login_or_done_text(wait_sec=6):
                        return self._check_login_status_once(_finalize_attempted=True)
                    return False

            if self._page_looks_logged_in(current_url):
                return self._mark_logged_in_success(current_url)

            logger.debug('尚未登录 - URL: %s', current_url)
            return False

        except Exception as e:
            logger.error(f"检查登录状态时出错: {e}", exc_info=True)
            return False
