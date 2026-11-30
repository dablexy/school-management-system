import os

import pymysql

conn = pymysql.connect(
    host='127.0.0.1',
    port=3306,
    user='root',
    password=os.environ.get('DB_PASSWORD', ''),  # 从环境变量读，别把密码写进代码
    database='school_db',    # 不写会报 ERROR 1046 No database selected
    charset='utf8mb4',
)
cur = conn.cursor()   #游标
cur.execute('select student_no,name from student limit 10')
print(cur.fetchall())
cur.close()
conn.close()