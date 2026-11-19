import re

with open('services/api/app/main.py', 'r', encoding='utf-8') as f:
    text = f.read()

pattern = re.compile(r'@app\.(get|post|put|delete|patch)\(([^)]+)\)')
for match in pattern.finditer(text):
    method = match.group(1).upper()
    args = match.group(2).split(',')[0].strip('\'" \n')
    print(f"{method:6} {args}")
