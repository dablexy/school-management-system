# -*- coding: utf-8 -*-
"""core/errors.py —— 统一异常定义 + 数据库错误码中文映射"""

# ==================== 区域 1：异常类 ====================

class AppError(Exception):
    """所有业务异常的父类，界面层只要 catch 它就能兜住全部业务错误"""

    def __init__(self, message='操作失败'):
        # 构造函数：创建异常对象时自动调用，message 是要给人看的提示
        super().__init__(message)
        # super()：调父类 Exception 的构造，把消息存进 Exception 的标准位置
        self.message = message
        # 再额外存一份到实例属性，方便代码里 e.message 取值

class BusinessError(AppError):
    """通用业务错误：输入不合法、规则不满足等"""
    pass
    # pass 是空语句，表示这个类不需要额外写法，只靠继承

class NotFoundError(AppError):
    """查不到数据"""
    pass

class ConflictError(AppError):
    """唯一键冲突、重复录入"""
    pass


# ==================== 区域 2：错误码映射 ====================

DB_ERROR_HINTS = {
    # 键：MySQL 错误码；值：给用户看的中文
    1045: '数据库账号或密码错误',
    1046: '没有选择数据库',
    1049: '数据库不存在',
    1052: '列名有歧义，请写清表名',
    1054: '找不到这个字段，请检查列名拼写',
    1062: '记录重复：唯一键已存在',
    1064: 'SQL 语法错误',
    1091: '要删除的索引不存在',
    1111: '聚合函数不能用在 WHERE 里，请改用 HAVING',
    1136: '列数与值的个数不匹配',
    1406: '内容太长，超出字段长度',
    1451: '有子表记录引用了它，不能删除',
    1452: '引用的父记录不存在',
    1553: '这个索引正被外键使用，不能删除',
    3819: '违反 CHECK 约束，值超出允许范围',
}

def friendly(err):
    """
    把异常翻译成中文。
    参数：err —— 任意异常对象
    返回：一句中文提示
    """
    args = getattr(err, 'args', ())
    # getattr(对象, 名字, 默认)：安全取属性，取不到给默认空元组
    code = args[0] if args else None
    # 取第一个参数；pymysql 的错误第一个就是错误码
    if isinstance(code, int) and code in DB_ERROR_HINTS:
        # isinstance 判断类型；in 判断字典里有没有这个键
        return DB_ERROR_HINTS[code]
    return f'{err}'
    # 认不出就退回原始字符串，至少不丢信息
