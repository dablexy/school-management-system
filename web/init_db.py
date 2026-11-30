# -*- coding: utf-8 -*-
"""web/init_db.py —— 建 portal_db 与用户表，并写入四个演示账号"""

import pymysql
from werkzeug.security import generate_password_hash

from core.db import BASE_CONFIG, query_one

DB = 'portal_db'

DDL_USER = """
CREATE TABLE IF NOT EXISTS app_user (
  id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  username VARCHAR(20) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  real_name VARCHAR(20) NOT NULL,
  role TINYINT NOT NULL,
  student_no CHAR(13) NULL,
  reader_no CHAR(10) NULL,
  status TINYINT NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_username (username),
  KEY idx_role (role),
  CONSTRAINT ck_role CHECK (role IN (1, 2, 3, 4)),
  CONSTRAINT ck_status CHECK (status IN (0, 1))
) ENGINE=InnoDB
"""

SEED = [
    # username, password, real_name, role, student_no  (role: 1管理员 2教师 3学生 4图书管理员)
    ('admin', 'admin123', '系统管理员', 1, None),
    ('teacher01', '123456', '王老师', 2, None),
    ('2507112020202', '123456', '耿博宇', 3, '2507112020202'),
    ('lib01', '123456', '张管理', 4, None),
]

DDL_RESERVE = """
CREATE TABLE IF NOT EXISTS reserve (
  id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  book_id INT UNSIGNED NOT NULL,
  reader_id INT UNSIGNED NOT NULL,
  status TINYINT NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_res (book_id, reader_id, status),
  KEY idx_reader (reader_id),
  CONSTRAINT fk_res_book FOREIGN KEY (book_id) REFERENCES book (id),
  CONSTRAINT fk_res_reader FOREIGN KEY (reader_id) REFERENCES reader (id),
  CONSTRAINT ck_res_status CHECK (status IN (1, 2, 3))
) ENGINE=InnoDB
"""


def _ensure_library_schema():
    """图书库升级：borrow 加续借次数、新增预约表"""
    conn = pymysql.connect(**BASE_CONFIG, database='library_db',
                           cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM information_schema.columns "
                        "WHERE table_schema = 'library_db' AND table_name = 'borrow' "
                        "AND column_name = 'renew_count'")
            if cur.fetchone()['n'] == 0:
                cur.execute("ALTER TABLE borrow ADD COLUMN renew_count TINYINT NOT NULL DEFAULT 0")
                print('已补充列 borrow.renew_count')
            else:
                print('列 borrow.renew_count 已存在')
            cur.execute(DDL_RESERVE)
            print('表 reserve 就绪')
            conn.commit()
    finally:
        conn.close()


DDL_LOG = """
CREATE TABLE IF NOT EXISTS app_log (
  id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  user_id INT UNSIGNED NULL,
  username VARCHAR(20) NOT NULL,
  action VARCHAR(50) NOT NULL,
  detail VARCHAR(255) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_time (created_at)
) ENGINE=InnoDB
"""

DDL_NOTICE = """
CREATE TABLE IF NOT EXISTS app_notice (
  id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  user_id INT UNSIGNED NOT NULL,
  title VARCHAR(120) NOT NULL,
  detail VARCHAR(255) NULL,
  url VARCHAR(120) NULL,
  is_read TINYINT NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_user (user_id, is_read),
  CONSTRAINT ck_notice_read CHECK (is_read IN (0, 1))
) ENGINE=InnoDB
"""

DDL_ENROLL = """
CREATE TABLE IF NOT EXISTS enrollment (
  id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  student_id INT UNSIGNED NOT NULL,
  course_id INT UNSIGNED NOT NULL,
  term VARCHAR(20) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_enroll (student_id, course_id, term),
  KEY idx_student (student_id),
  KEY idx_course (course_id)
) ENGINE=InnoDB
"""

DDL_MESSAGE = """
CREATE TABLE IF NOT EXISTS app_message (
  id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  from_id INT UNSIGNED NULL,
  from_name VARCHAR(20) NOT NULL,
  to_id INT UNSIGNED NOT NULL,
  to_name VARCHAR(20) NULL,
  title VARCHAR(80) NOT NULL,
  body TEXT NOT NULL,
  is_read TINYINT NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_to (to_id, is_read),
  KEY idx_from (from_id),
  CONSTRAINT ck_msg_read CHECK (is_read IN (0, 1))
) ENGINE=InnoDB
"""


def _ensure_school_schema():
    """教务库升级：新增选课表（学生 ↔ 课程 ↔ 学期）"""
    conn = pymysql.connect(**BASE_CONFIG, database='school_db',
                           cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            cur.execute(DDL_ENROLL)
            print('表 enrollment 就绪')
            conn.commit()
    finally:
        conn.close()


def _ensure_teacher_column(cur):
    """老表补 teacher_id 列：先查 information_schema，没有才 ALTER"""
    cur.execute("SELECT COUNT(*) AS n FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = 'app_user' "
                "AND column_name = 'teacher_id'", (DB,))
    if cur.fetchone()['n'] == 0:
        cur.execute("ALTER TABLE app_user ADD COLUMN teacher_id INT UNSIGNED NULL")
        print('已补充列 app_user.teacher_id')
    else:
        print('列 app_user.teacher_id 已存在')


def init():
    """建库、建表、写演示账号；重复执行不会重复插入"""
    conn = pymysql.connect(**BASE_CONFIG, cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS {DB} "
                        "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
            cur.execute(f"USE {DB}")
            cur.execute(DDL_USER)
            print('表 app_user 就绪')
            cur.execute(DDL_LOG)
            print('表 app_log 就绪')
            cur.execute(DDL_NOTICE)
            print('表 app_notice 就绪')
            cur.execute(DDL_MESSAGE)
            print('表 app_message 就绪')
            _ensure_teacher_column(cur)

            for username, password, real_name, role, student_no in SEED:
                cur.execute("SELECT id FROM app_user WHERE username = %s", (username,))
                if cur.fetchone():
                    print(f'  已存在，跳过：{username}')
                    continue
                cur.execute(
                    "INSERT INTO app_user (username, password_hash, real_name, role, student_no) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (username, generate_password_hash(password), real_name, role, student_no))
                print(f'  已创建：{username} / {password}  角色 {role}')

            # 预绑定读者号：学生账号 → S20230001（耿博宇），教师账号 → T20230001（王老师）
            # 只在还没绑定时写，避免覆盖用户自己在个人中心改过的值
            for username, reader_no in (('2507112020202', 'S20230001'),
                                        ('teacher01', 'T20230001')):
                cur.execute("UPDATE app_user SET reader_no = %s "
                            "WHERE username = %s AND reader_no IS NULL",
                            (reader_no, username))
            print('读者号预绑定完成')
            conn.commit()
    finally:
        conn.close()

    print('\n演示账号：')
    print('  管理员      admin / admin123')
    print('  教师        teacher01 / 123456')
    print('  学生        2507112020202 / 123456')
    print('  图书管理员  lib01 / 123456')

    _bind_teacher()
    _ensure_library_schema()
    _ensure_school_schema()


def _bind_teacher():
    """把 teacher01 绑到 school_db 里同名的教师记录（王老师）"""
    teacher = query_one("SELECT id, name FROM teacher WHERE name = %s LIMIT 1",
                        ['王老师'], database='school_db')
    if not teacher:
        print('未找到“王老师”，跳过教师绑定')
        return
    from core.db import execute
    execute("UPDATE app_user SET teacher_id = %s WHERE role = 2 AND teacher_id IS NULL",
            [teacher['id']], database=DB)
    print(f'教师账号已绑定 teacher_id={teacher["id"]}（{teacher["name"]}）')


if __name__ == '__main__':
    init()
