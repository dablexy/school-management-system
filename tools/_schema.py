# -*- coding: utf-8 -*-
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymysql
from core.db import BASE_CONFIG

c = pymysql.connect(**BASE_CONFIG, database='library_db', cursorclass=pymysql.cursors.DictCursor)
cur = c.cursor()
cur.execute('DESC borrow')
cols = cur.fetchall()
cur.execute('SHOW TABLES')
tabs = [list(r.values())[0] for r in cur.fetchall()]
cur.execute('DESC reader')
reader = cur.fetchall()
c.close()

open('probe_out.json', 'w', encoding='utf-8').write(
    json.dumps({'borrow': cols, 'tables': tabs, 'reader': reader}, ensure_ascii=False, default=str, indent=1))
