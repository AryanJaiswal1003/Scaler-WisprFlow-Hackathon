from pathlib import Path

a = Path(r"d:\Scaler-WisprFlow-Hackathon\apps\web\src\features\account\AccountPages.tsx").read_text(encoding="utf-8")
e = Path(r"d:\Scaler-WisprFlow-Hackathon\apps\web\src\locales\en.ts").read_text(encoding="utf-8")
print("admin_btn", "demoAdmin" in a)
print("enter_admin", 'enter("admin")' in a)
print("en_demoAdmin", "demoAdmin" in e)
print("en_saveMapPoint", "saveMapPoint" in e)
print("en_assignment", "assignmentDesk" in e)
print("snippet", [line.strip() for line in a.splitlines() if "enter(" in line or "demo" in line][:10])
