# -*- coding: utf-8 -*-
"""tools/smoke_web14.py —— 第十四轮：访问信息页、扫码二维码"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from web import create_app
from web.serverinfo import lan_ips

app = create_app()
ok = True


def check(name, cond):
    global ok
    print(('  OK   ' if cond else '  FAIL ') + name)
    if not cond:
        ok = False


def main():
    ips = lan_ips()
    check('能探测到局域网 IP', any(not ip.startswith('127.') for ip in ips))

    with app.test_client() as c:
        c.post('/login', data={'username': 'admin', 'password': 'admin123'})
        body = c.get('/access').get_data(as_text=True)
        check('页面 200 且含本机地址', '127.0.0.1' in body)
        check('页面列出局域网地址', '局域网访问' in body and 'http://' in body)
        check('复制按钮存在', 'copy-btn' in body and '已复制' in body)
        check('二维码 img 存在', '/access/qr' in body)
        check('排查说明含防火墙命令', 'netsh advfirewall' in body)
        check('跨网络方案表格', '内网穿透' in body and '云服务器' in body)

        r = c.get('/access/qr?url=http://127.0.0.1:5000')
        check('二维码接口 200', r.status_code == 200)
        check('二维码是 PNG', r.mimetype == 'image/png' and len(r.data) > 500)
        check('二维码首字节是 PNG 头', r.data[:8] == b'\x89PNG\r\n\x1a\n')
        check('非法地址被拒', c.get('/access/qr?url=javascript:alert(1)').status_code == 400)
        c.get('/logout')

        # 非管理员不能看
        c.post('/login', data={'username': '2507112020202', 'password': '123456'})
        r = c.get('/access')
        check('学生访问被拦', r.status_code in (302, 403))
        c.get('/logout')

    print('\n结果：' + ('全部通过' if ok else '有用例失败'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
