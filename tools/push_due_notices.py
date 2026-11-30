# -*- coding: utf-8 -*-
"""tools/push_due_notices.py —— 每日到期提醒推送（供 Windows 计划任务调用）

逻辑：扫描未来 3 天内到期、且读者已绑定账号的借阅，各发一条站内通知；
同一天同一本书重复运行不会重复发（notices.notify_due_soon 内部去重）。
"""

import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from library import service  # noqa: E402
from web import notices  # noqa: E402


def main():
    rows = service.due_soon(None, 3)
    sent = notices.notify_due_soon(rows)
    line = (f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
            f"到期记录 {len(rows)} 条，发送通知 {sent} 条\n")
    log_dir = os.path.join(ROOT, 'logs')
    os.makedirs(log_dir, exist_ok=True)
    with open(os.path.join(log_dir, 'due_push.log'), 'a', encoding='utf-8') as f:
        f.write(line)
    print(line.strip())


if __name__ == '__main__':
    main()
