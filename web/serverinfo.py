# -*- coding: utf-8 -*-
"""web/serverinfo.py —— “访问信息”页：列出本机地址、生成扫码二维码

只给管理员看：这些地址是局域网入口，不需要展示给普通读者。
"""

import io
import socket

from flask import Blueprint, Response, abort, render_template, request, url_for

from web.auth import role_required

access_bp = Blueprint('access', __name__)


def lan_ips():
    """本机可用于局域网访问的 IPv4（排除回环和常见虚拟网卡）"""
    ips = set()
    try:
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
    # 虚拟网卡地址（VMware/虚拟网卡常见网段）放在后面，避免误导
    real, virtual = [], []
    for ip in ips:
        if ip.startswith('127.'):
            continue
        (virtual if ip.startswith(('192.168.64.', '192.168.226.')) else real).append(ip)
    return sorted(real) + sorted(virtual)


@access_bp.route('/access')
@role_required(1)
def index():
    port = request.environ.get('SERVER_PORT', '5000')
    local = f'http://127.0.0.1:{port}'
    lan = [f'http://{ip}:{port}' for ip in lan_ips()]
    qr_url = lan[0] if lan else local
    return render_template('access.html', local=local, lan=lan, qr_url=qr_url,
                           qr_src=url_for('access.qr', url=qr_url))


@access_bp.route('/access/qr')
@role_required(1)
def qr():
    """把访问地址画成二维码，手机扫码直接进站，省得手输 IP"""
    url = request.args.get('url', '').strip()
    if not url.startswith('http://') or len(url) > 80:
        abort(400)
    try:
        import qrcode
    except Exception:
        abort(500)
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return Response(buf.getvalue(), mimetype='image/png',
                    headers={'Cache-Control': 'no-store'})
