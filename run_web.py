# -*- coding: utf-8 -*-
"""run_web.py —— 网站启动脚本：在 PyCharm 里直接运行这个文件即可

默认监听 0.0.0.0:5000，同一局域网内的手机、其他电脑都能用
http://<这台电脑的局域网IP>:5000 访问。

注意：数据库（MySQL 3306）始终只在这台电脑上，访客访问的是 Flask 网站，
网站再在本机读写 MySQL，所以他们能用数据库里的数据，但连不到你的数据库本身。
"""

import socket

from web import create_app

app = create_app()


def lan_ips():
    """列出本机可能被局域网访问的 IPv4 地址（过滤掉 127 和虚拟网卡常见段）"""
    ips = set()
    try:
        # 连一个外网地址只为让系统选出默认出口网卡，不会真的发数据
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    return sorted(ip for ip in ips if not ip.startswith('127.'))


if __name__ == '__main__':
    port = 5000
    print('=' * 60)
    print('网站已启动（按 Ctrl+C 停止）')
    print(f'  本机访问  ：http://127.0.0.1:{port}')
    ips = lan_ips()
    if ips:
        for ip in ips:
            print(f'  局域网访问：http://{ip}:{port}   ← 手机/别的电脑用这个')
    else:
        print('  局域网访问：未探测到局域网 IP，可运行 ipconfig 查看')
    print('  手机需与本电脑连同一个 Wi‑Fi；连不上先检查 Windows 防火墙是否放行 5000 端口')
    print('  数据库只在本机，访客通过网站间接读写，无法直连 MySQL')
    print('=' * 60)
    # debug=False：不要把调试器暴露给局域网里的其他人
    app.run(host='0.0.0.0', port=port, debug=False, threaded=True)
