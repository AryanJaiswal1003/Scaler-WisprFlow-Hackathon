from pathlib import Path
import re

tests = Path(r"d:\Scaler-WisprFlow-Hackathon\backend\tests")
pattern = re.compile(r'client\.post\(\s*"/api/v1/complaint-drafts"[^\n]*json=\{([^}]*)\}', re.S)
for f in tests.glob("test_*.py"):
    text = f.read_text(encoding="utf-8")
    for m in pattern.finditer(text):
        body = m.group(1)
        if "latitude" not in body:
            print(f"{f.name}: {body[:120]!r}")
print("done")
