import pymysql
conn = pymysql.connect(
    host='127.0.0.1',
    port=3306,
    user='root',
    password='834677',       # 加引号：密码永远是字符串，哪怕全是数字
    database='school_db',    # 不写会报 ERROR 1046 No database selected
    charset='utf8mb4',
)
cur = conn.cursor()   #游标
cur.execute('select student_no,name from student limit 10')
print(cur.fetchall())
cur.close()
conn.close()