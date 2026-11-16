"""闲鱼商品数据层。

数据源统一走飞书多维表格（「闲鱼商品收藏」表），不再依赖本地 Excel：
    feishu_queue.py     读队列 + 下载商品图到本地缓存
    feishu_backfill.py  发布结果回写（上架状态/链接/时间/商品ID）
    models.py           ProductRecord 数据模型

历史：``loader.py`` / ``backfill.py`` 曾读写 ``闲鱼商品汇总.xlsx``，
2026-11-08 弃用并删除——缺文件就整页报错，且与飞书两套数据不一致。
"""
from spider.goofish.data.models import ProductRecord

__all__ = ['ProductRecord']
