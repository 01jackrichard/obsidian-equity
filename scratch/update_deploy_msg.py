import os
import re

p = os.path.expanduser(r'~\.gemini\antigravity\brain\9162c44f-aa0d-4996-9a3a-45c75eb26138\scratch\deploy_web.py')
with open(p, 'r', encoding='utf-8') as f:
    text = f.read()

text = re.sub(
    r'-m",\s*"[^"]+"',
    '-m", "Refine Refresh button with icon-only animated interaction, style Load Chart action button, and refine Show All constituent buttons"',
    text
)

with open(p, 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated deploy message cleanly!')
