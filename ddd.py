from exam import analysis
df = analysis.load_detail('2025-2026-1')
print(analysis.overview(df))
print(analysis.rebuild_summary(df))          # 预期 4（C001~C004 四门课有数据）
print('对账差异：', analysis.compare_with_sql(df))   # 预期 []
