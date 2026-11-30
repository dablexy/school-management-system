# -*- coding: utf-8 -*-
"""core/logger.py —— 日志：同时写控制台和 logs/app.log"""

# ==================== 区域 1：导入与配置 ====================

import logging
# 标准库的日志模块
import os
# 拼路径、建目录
import sys
# 拿标准输出流
import time
# 计时用（文件里主要给调用方算耗时，这里只用 typing 场景不涉及，留着通用）

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'logs')
# abspath(__file__)：本文件的绝对路径 …\core\logger.py
# 内层 dirname → …\core；外层 dirname → 项目根
# join(项目根, 'logs') → 项目根\logs，日志固定落在这里

SLOW_MS = 50
# 慢查询阈值：超过 50 毫秒的 SQL 记成 WARNING，方便事后筛


# ==================== 区域 2：拿 logger ====================

def get_logger(name='app'):
    """
    取一个 logger，重复调用不会重复加处理器。
    参数：name —— 日志器名字，同一名字返回同一个对象
    """
    logger = logging.getLogger(name)
    # getLogger 按名字取，已存在就直接返回旧的
    if logger.handlers:
        # handlers 非空说明已经配置过，直接返回，避免日志重复打印
        return logger

    logger.setLevel(logging.INFO)
    # 级别：DEBUG < INFO < WARNING < ERROR，设 INFO 表示 INFO 及以上都输出
    os.makedirs(LOG_DIR, exist_ok=True)
    # 建 logs 目录；exist_ok=True 表示已存在不报错

    fmt = logging.Formatter('%(asctime)s %(levelname)s %(message)s')
    # 格式串：时间 级别 正文，与你终端里看到的那行长一样

    file_handler = logging.FileHandler(os.path.join(LOG_DIR, 'app.log'), encoding='utf-8')
    # 文件处理器，写 app.log；encoding 必须指定 utf-8，否则中文会乱码
    file_handler.setFormatter(fmt)
    # 给文件处理器套上格式

    stream_handler = logging.StreamHandler(sys.stdout)
    # 控制台处理器，输出到 PyCharm 的“运行”窗口
    stream_handler.setFormatter(fmt)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    # 两个处理器都挂上：日志同时出现在控制台和文件
    return logger


# ==================== 区域 3：SQL 专用输出 ====================

_logger = get_logger()
# 模块加载时先拿一次日志器，后面直接用

def log_query(sql, params=None, rows=None, cost_ms=0.0):
    """
    记一条 SQL 的执行情况。
    参数：
      sql     —— 执行的语句
      params  —— 参数列表
      rows    —— 影响/返回的行数
      cost_ms —— 耗时，单位毫秒
    """
    msg = f'{cost_ms:.1f}ms rows={rows} sql={sql} params={params}'
    # {cost_ms:.1f}：保留 1 位小数，和终端里的 0.6ms、0.4ms 对得上
    if cost_ms >= SLOW_MS:
        # 慢查询单独标 WARNING，可控地筛出来优化
        _logger.warning(msg)
    else:
        _logger.info(msg)
