# -*- coding: utf-8 -*-
import re
import zipfile

path = r'C:\Users\lenovo\Desktop\Python与数据库技术综合实践项目报告.docx'
with zipfile.ZipFile(path) as z:
    xml = z.read('word/document.xml').decode('utf-8', 'ignore')
text = re.sub(r'<[^>]+>', '\n', xml)
lines = [l.strip() for l in text.split('\n') if l.strip()]
print('\n'.join(lines[:200]))
