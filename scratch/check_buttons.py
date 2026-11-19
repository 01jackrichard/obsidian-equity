import glob, re

for p in glob.glob('apps/web/components/**/*.tsx', recursive=True):
    with open(p, 'r', encoding='utf-8', errors='ignore') as f:
        c = f.read()
        for m in re.finditer(r'<Button[^>]*>', c):
            tag = m.group(0)
            if 'variant=' not in tag or 'variant="primary"' in tag:
                print(f"{p}: {tag[:80]}")
