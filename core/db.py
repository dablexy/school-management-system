# -*- coding: utf-8 -*-
"""
core/db.py —— 数据库公共层：连接池 + 执行器 + 事务
学生库、图书库、成绩库三个系统共用这一个文件。
上层（dao）只调用 query_all / query_one / execute / executemany / transaction，
不自己 connect、不自己 commit。
"""

# ==================== 区域 1：导入与连接参数 ====================
# 作用：引入需要的库，定好连库的基础参数和池的规模。

import queue
# 标准库队列。Queue(maxsize) 是线程安全的先进先出容器，最适合当“空闲连接的存放处”
import os
# 读取环境变量，数据库密码不写进代码
import threading
# 线程模块，这里只用它的 Lock 来保护建池那段
import time
# time.perf_counter() 用来做高精度计时，算每条 SQL 花了多少毫秒
from contextlib import contextmanager
# contextmanager 装饰器：把一个生成器函数变成支持 with 的上下文管理器

import pymysql
# MySQL 的 Python 驱动，需先 pip install pymysql 到当前解释器
from pymysql.cursors import DictCursor
# DictCursor：让查询结果每行是字典（按列名取值），默认元组没有列名

from core.logger import log_query
# 统一用 logger 模块记录每条 SQL 的耗时与行数

BASE_CONFIG = {
    # 字典保存连库基础参数，建连接时拷一份再补 database
    'host': '127.0.0.1',
    # 数据库地址，本机就是回环地址
    'port': 3306,
    # MySQL 默认端口
    'user': 'root',
    # 用户名
    'password': os.environ.get('DB_PASSWORD', ''),
    # 密码从环境变量 DB_PASSWORD 读取，不写进仓库；本机运行前先设置这个变量
    'charset': 'utf8mb4',
    # 字符集，能存中文与表情符号，和建表时一致
}

DEFAULT_DB = 'school_db'
# 调用方没指定 database 时，默认连这个库

POOL_SIZE = 5
# 每个库最多缓存 5 条空闲连接；多了就关，少了就新建

GET_TIMEOUT = 10
# 从池里取连接最长等 10 秒（connection 里可选用 get(timeout=...)）


# ==================== 区域 2：连接池 ====================
# 作用：管住“一个库最多几条连接”，并负责取、还、重连、关闭。
# 池里存的是“连接”，不是查询结果——每次执行都真去查库。

class ConnectionPool:
    """一个库对应一个实例"""

    def __init__(self, database):
        self.database = database
        # 记住本池负责哪个库，建连接时要写进参数
        self._free = queue.Queue(maxsize=POOL_SIZE)
        # 空闲连接容器。maxsize 封顶：归还时满了就关掉多余的那条

    def _create(self):
        """新建一条连接到本库"""
        cfg = dict(BASE_CONFIG)
        # dict() 复制一份，避免修改全局配置影响别的库
        cfg['database'] = self.database
        # 补上库名，这条连接之后就默认在这个库里执行 SQL
        cfg['cursorclass'] = DictCursor
        # 在连接级设定游标类型，之后 conn.cursor() 都返回字典行
        cfg['autocommit'] = False
        # 关自动提交：写操作要显式 commit，事务边界才由我们掌控
        return pymysql.connect(**cfg)
        # **cfg 把字典拆成关键字参数传给 connect（等价于 connect(host=..., port=...))

    def _put_back(self, conn):
        """把连接归还到池里；池满就关掉，不无限增长"""
        if conn is None:
            # 空连接直接忽略，防止后面调属性报错
            return
        try:
            if conn.open:
                conn.commit()
                # 收尾提交：结束可能残留的隐式事务，避免下次拿到带旧快照的连接
                # 如果刚才是显式事务，这里已 commit 过，再 commit 是空操作
        except Exception:
            # 归还阶段的异常不该影响主流程，吞掉即可
            pass
        try:
            self._free.put_nowait(conn)
            # put_nowait：不阻塞地放入队列；满了会抛 queue.Full
        except queue.Full:
            # 队列已满，说明并发下降了，多余的连接直接关闭释放会话
            conn.close()

    @contextmanager
    def connection(self):
        """取一条连接交给 with 使用，用完自动归还（不管你写不写 return）"""
        try:
            conn = self._free.get_nowait()
            # get_nowait：不阻塞地取一条；队列空会抛 queue.Empty
        except queue.Empty:
            conn = self._create()
            # 池里没有空闲连接，就新建一条

        if not conn.open:
            # conn.open 是 pymysql 连接的存活标志；空闲超过 wait_timeout（默认 8 小时）
            # 会被 MySQL 服务端主动断开，这时 open 变成 False
            conn = self._create()
            # 就地重连，避免拿一条死连接去 execute 然后报错

        try:
            yield conn
            # 把连接交出去，with 块体在这里执行
        except Exception:
            try:
                conn.rollback()
                # 出错先回滚，保证不留下半截写入
            except Exception:
                pass
            self._put_back(conn)
            raise
            # raise 单独写：原样重抛，保留原始 traceback（不要 raise e）
        else:
            # else 只在 with 块正常结束时执行
            self._put_back(conn)
            # 正常归还，供下次复用

    def close_all(self):
        """关闭池里所有空闲连接（程序退出前可调，避免 MySQL 背僵尸会话）"""
        while True:
            # 一直取到队列空为止
            try:
                conn = self._free.get_nowait()
                # 取一条
                conn.close()
                # 关闭它
            except queue.Empty:
                # 取空了，结束循环
                break


# ==================== 区域 3：池登记表 ====================
# 作用：按库名保存池对象，保证“一个库只有一个池”，其他模块都从 get_pool 拿。

_pools = {}
# 全局字典：键是库名，值是 ConnectionPool 实例
_pool_lock = threading.Lock()
# 互斥锁：同一时刻只允许一个线程进入“建池”那段，防止两个线程同时建池互相覆盖

def get_pool(database=None):
    """按库名取池；没有就建一个再返回"""
    database = database or DEFAULT_DB
    # 没传库名就用默认库
    if database not in _pools:
        # 外层判断：绝大多数情况池已存在，直接返回，不用抢锁（性能考虑）
        with _pool_lock:
            # with 锁：进入时 acquire 加锁，离开时自动 release 解锁
            # 用 with 而不是手写 acquire/release，是为了异常时也能保证解锁
            if database not in _pools:
                # 锁内再判断一次（双重检查）：可能刚有别的线程建好了
                _pools[database] = ConnectionPool(database)
                # 真正建池并登记
    return _pools[database]


# ==================== 区域 4：执行器 ====================
# 作用：对上层屏蔽“取连接、开游标、提交、记日志”这些细节。
# 参数统一走 params，禁止 f-string 拼 SQL，从根上避免注入。

def query_all(sql, params=None, database=None):
    """执行查询，返回 list[dict]，没有数据返回 []"""
    params = params or []
    # 没传参数当成空列表，便于日志打印和 execute 调用
    pool = get_pool(database)
    # 按库名拿池（不传就用默认库）
    t0 = time.perf_counter()
    # 开始计时，perf_counter 精确到纳秒，适合短耗时
    with pool.connection() as conn:
        # 取连接，with 结束自动归还
        with conn.cursor() as cur:
            # 开游标，with 结束自动 close
            cur.execute(sql, params)
            # 执行；pymysql 会按 %s 占位符转义参数，防 SQL 注入
            rows = cur.fetchall()
            # fetchall 取回全部行，每行是 dict
    cost = (time.perf_counter() - t0) * 1000
    # 算耗时：秒差乘 1000 变毫秒
    log_query(sql, params, rows=len(rows), cost_ms=cost)
    # 关键字传参：rows 一定是行数、cost_ms 一定是毫秒，顺序不会再错位
    return rows

def query_one(sql, params=None, database=None):
    """执行查询，只取第一行，返回 dict 或 None"""
    params = params or []
    pool = get_pool(database)
    t0 = time.perf_counter()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            # fetchone 只取一行；没有结果返回 None
    cost = (time.perf_counter() - t0) * 1000
    log_query(sql, params, rows=1 if row else 0, cost_ms=cost)
    # 三元表达式：有行记 1，没行记 0
    return row

def execute(sql, params=None, database=None):
    """执行单条写语句（INSERT/UPDATE/DELETE），返回受影响行数"""
    params = params or []
    pool = get_pool(database)
    t0 = time.perf_counter()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            affected = cur.execute(sql, params)
            # execute 的返回值就是受影响行数：插入 1 条是 1，更新没命中是 0
            conn.commit()
            # 显式提交，这一条才真正落库；不提交就还悬着
    cost = (time.perf_counter() - t0) * 1000
    log_query(sql, params, rows=affected, cost_ms=cost)
    return affected
    # 注意：如果 execute 抛异常（如 1062 唯一键冲突），不会走到 commit，
    # connection() 的异常分支会 rollback 并归还连接

def executemany(sql, rows, database=None):
    """同一 SQL 模板批量执行多组参数，返回总影响行数"""
    rows = rows or []
    # rows 是“每组参数”的列表，如 [('A',1), ('B',2)]
    pool = get_pool(database)
    t0 = time.perf_counter()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            affected = cur.executemany(sql, rows)
            # 循环执行同一模板，网络往返比逐条 execute 少，批量导入快很多
            conn.commit()
            # 一批一次提交（报告里“每 500 条提交一次”就是这个思路的极致版）
    cost = (time.perf_counter() - t0) * 1000
    log_query(sql, f'{len(rows)} 组参数', rows=affected, cost_ms=cost)
    # 参数太长不打印原值，只记“多少组”，日志才不会被撑爆
    return affected

@contextmanager
def transaction(database=None):
    """
    事务上下文管理器。
    用法：with transaction() as conn: with conn.cursor() as cur: 执行多条
    正常退出自动 commit，中途抛异常自动 rollback。
    """
    pool = get_pool(database)
    with pool.connection() as conn:
        # 先拿到一条连接（事务必须固定在同一条连接上）
        conn.begin()
        # begin 显式开启事务，之后所有语句都算同一批
        try:
            yield conn
            # 交出连接，调用方在块里执行多条 SQL
        except Exception:
            conn.rollback()
            # 任何一步失败，整批撤销，前面的也白写
            raise
            # 原样上抛，让上层知道失败了
        else:
            conn.commit()
            # 全部成功才提交

def close_all():
    """关闭所有池（程序正常退出前调一次，立刻释放 MySQL 会话）"""
    for pool in _pools.values():
        # 遍历登记表里的全部池
        pool.close_all()
        # 每个池关掉自己的空闲连接





































# """连接池 + 执行器 + 事务边界，三个系统共用"""
# import threading           #提供 Lock 等线程同步工具
# import time                #用perf_counter 计时
# from contextlib import contextmanager  #从标准库取contextmanger:装饰器，把生成器编程with可用对象
# from queue import Queue, Empty    #从标准库取线程安全队列 Queue 与它的取空异常 Empty
#
# import pymysql      #mysql的纯python驱动
#
# # from .errors import friendly
# # from .logger import get_logger,log_query
#
#
#
# # --区域1:连接参数(三套系统只有库名不同)--
#
# BASE_CONFIG = dict (
#     host = '127.0.0.1',  #host:数据库地址，本机回环地址
#     port = 3306,         #port:端口号
#     user = 'root',       #user:登录账号
#     password = '你的MySQL密码', #password:密码，必须是字符串，给证书 pymysql 做哈希会报错
#     charset = 'utf8mb4', #charset:客户端字符集，utf8mb4才支持完整中午呢与 emoji
# )
# DEFAULT_DB = 'school_db'  #模块级常量:不指定库名时的默认库
# POOL_SIZE = 5             #模块级常量:每个库最多缓存的空闲连接数
#
# #_pools全局登记表记录 “哪个库的连接池已经建好了”；
# _pools = {}               #空字典:结构是 {库名: ConnectionPool 实例}
# _pool_lock = threading.Lock()  #Lock() 无参: 创建互斥锁；with是自动加锁、离开自动解锁
# log = get_logger('db')    #get_logger(name):按名字取日志器，name用于区分来源
#
#
# # --区域2:连接池 --
# class ConnectionPool:     #class把"管理连接"这件事封装成对象
#     def __init__(self,database,size = POOL_SIZE): #size是带默认值的参数
#         self.database = database
#         self.size = size
#         self._free = Queue(maxsize = size)   #Queue(maxsize = n):n为容量上限，满了再put会抛Full
#     def _create(self):  #内部方法(_开头表示不对外)
#         #autocommit = False :关闭自动提交，写了必须自己 commit,事务才有意义
#         return pymysql.connect(**BASE_CONFIG,database = self.database,autocommit = False)
#         #connect(**kwargs):**把字典展开为 host=...等关键字参数;database 指定默认库;范围 Connection 对象
#     @contextmanager                #装饰器:此后该函数返回的对象课用于 with...as...
#     def connection(self):          #借连接的方法;yield前的代码是"进入",之后的代码是"退出"
#         try:                       #先尝试可能失败的代码
#             conn = self._free.get_nowait()  #get_nowait():不等待立刻取;队列空泽抛Empty
#         except Empty:              #只捕获队列取空这一种异常
#             conn = self._create()
#         try:                        #第二个，专门负责归还和善后
#             if not conn.open:      #conn.open 是布尔属性；not取反，连接已断则为True
#                 conn = self._create()#断了换新连接，避免拿死连接去执行
#             yield conn              #yield:把值交出去并暂停函数;with块结束是从这里继续
#         except Exception as exc:    #as exc: 把异常对象绑到变量exc,便于取错误码
#             log.error('SQL 执行失败:%s',friendly(exc)) #%s是占位符；friendly(exv)把错误码翻译成中文
#             self._put_back(conn)    #调用本类另一个方法，把连接还回去
#             raise                   #raise:重新抛出当前异常，交给上层处理
#         else:                       #try块没有异常是才执行
#             self._put_back(conn)    #正常归还连接
#     def _put_back(self,conn):       #归还连接:参数conn 是要放回的连接对象
#         try:                        #试着放回
#             self._free.put_nowait(conn)#put_nowait(item):不等待立刻放入；满则抛Full
#         except Exception:           #放不进:队列已满
#             conn.close()            #close():关闭连接，释放服务器资源
# # --区域3:按库名取池(三系统并列的关键) --
# def get_pool(database = None):      #None表示可省略
#     database = database or DEFAULT_DB #or:左边为假(None、空串)时取右边
#     if database not in _pools:
#         with _pool_lock:            #with锁:进入加锁、离开自动解锁
#             if database not in _pools:  #锁内再判断一次(双重检查),防止排队线程重复建
#                 _pools[database] = ConnectionPool(database) #用库名做键，实例做值，写入字典
#     return _pools[database]         #返回该库的池对象
# # -- 区域4: 查 --
# def query_all(sql,params = None,database = None): # 查多条:sql语句、params参数元组、database库名
#     with get_pool(database).connection() as conn: #with ... as conn:拿连接，离开with自动执行归还
#         cur = conn.cursor(pymysql.cursors.DictCursor) #cursor(cursor=类):参数自定游标类型；
#
#
#
#
#
#
#
#
#         # cur = conn.cursor()         #cursor()不带参数就用默认游标（返回元组)
#         # t0 = time.perf_counter()    #计时开始
#         # try:                        #提交或回滚都在这一层
#         #     n = cur.execute(sql,params or ()) #executer(sql,args_list):按序把每组参数套进语句
#         #     conn.commit()           #一次性提交整批
#         #     log_query(sql,len(seq_params),(time.perf_counter()-t0),n) #第二次参数记批次大小
#         #     return n                #返回总影响行数
#         # exce
