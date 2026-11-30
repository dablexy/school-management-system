# 学生信息管理系统

基于 Flask + MySQL 的校园信息管理系统，覆盖选课、成绩、图书借阅与站内消息四块业务，按角色分配权限。
课程项目，四位角色走同一套登录体系：管理员、教师、学生、图书管理员。

**技术栈**：Python 3.12 · Flask · PyMySQL · MySQL 8 · Jinja2 模板 · 原生 CSS

**代码结构**

| 目录 | 内容 |
|---|---|
| `core/` | 数据库连接池、执行器、事务、统一日志与异常 |
| `web/` | 应用工厂、蓝图（auth / school / exam / library / admin / message）、40 余个模板 |
| `school/` | 课程与学生选课的业务逻辑与 DAO |
| `exam/` | 成绩录入、校验、统计分析、报表导出 |
| `library/` | 图书、读者、借阅、预约、逾期提醒 |
| `tools/` | 造数、压测、跨设备检查、冒烟测试脚本 |
| `文档/` | 项目计划书与实践报告 |

**功能要点**

- 四种角色登录后看到不同的导航与数据范围，接口层按角色校验，越权请求统一拦截
- 选课：课程容量、时间冲突与重复选课校验
- 成绩：录入、校验、班级与个人成绩分析、趋势图、成绩单导出
- 图书：借还、预约、逾期计算与到期提醒推送
- 站内消息：发布、列表、已读状态与公告推送
- 数据库访问统一走自建连接池（`core/db.py`），上层只调用 query / execute / transaction

**界面预览**

<p align="center">
<img src="docs/screenshots/login.png" width="440" alt="登录页">&nbsp;
<img src="docs/screenshots/admin-home.png" width="440" alt="管理员首页">
<br>
<img src="docs/screenshots/student-home.png" width="440" alt="学生首页">&nbsp;
<img src="docs/screenshots/exam-analysis.png" width="440" alt="成绩分析">
<br>
<img src="docs/screenshots/trend.png" width="440" alt="跨学期趋势">&nbsp;
<img src="docs/screenshots/loans.png" width="440" alt="借阅记录">
</p>

<p align="center"><sub>登录 · 管理员首页（角色入口 + 馆藏与分数段分布） · 学生首页（各科成绩条形图） · 成绩分析（箱线图 / 班级对比） · 跨学期趋势 · 借阅记录</sub></p>

**运行方式**

1. 安装依赖：`pip install flask pymysql`
2. 设置环境变量（密码与密钥不写进仓库）：
   ```
   set DB_PASSWORD=你的MySQL密码
   set SECRET_KEY=随便一串字符串
   ```
3. 建库建表：运行 `web/init_db.py`（会按 `core/db.py` 的配置自动建库并建表）
4. 启动：运行 `run_web.py`，浏览器访问 `http://127.0.0.1:5000`（局域网内可用本机 IP 访问）

> 数据库默认 `127.0.0.1:3306`、用户 `root`、库名 `school_db`，可在 `core/db.py` 的 `BASE_CONFIG` 里调整。

**已知边界**：课程项目，未做 HTTPS、限流与审计日志持久化；部署到公网前需要补这些。
