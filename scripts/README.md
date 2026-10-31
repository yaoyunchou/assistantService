# 手动测试与诊断脚本

以下脚本**不纳入** `pytest` 默认集合，用于本地联调、Cookie 诊断、Nest 验证码调试等。

| 脚本 | 用途 |
|------|------|
| `goods_mapping_report.py` | **飞书库存主档 × 拼多多店铺商品 映射覆盖率诊断**（下架前先跑，见 [设计方案](../docs/prd/拼多多库存同步与商品下架-设计方案.md)） |
| `test_pdd_cookies.py` | 读取本机 Chrome profile，诊断拼多多 Cookie |
| `test_import_cookies_e2e.py` | Cookie 导入 E2E |
| `test_nest_chat_local.py` | 本地 Nest 聊天联调 |
| `test_nest_captcha_image.py` | 验证码图片调试 |
| `test_nest_captcha_multi.py` | 多轮验证码测试 |
| `test_nest_captcha_repeat.py` | 验证码重复请求测试 |
| `_test_nest_jwt_diag.py` | JWT 诊断 |
| `test_media_popup.py` | 媒体弹窗 Playwright 人工配合测试 |
| `scratch/test_flask_minimal.py` | 最小 Flask 示例（与主项目无关） |
| `legacy/` | 旧 JNSpider / JNTools 遗留脚本 |

## 自动化测试

请使用仓库根目录：

```bash
pytest tests/unit -q
pytest tests/integration --run-playwright -q
pytest --run-online -m online
```

详见 [`docs/testing/README.md`](../docs/testing/README.md)。
