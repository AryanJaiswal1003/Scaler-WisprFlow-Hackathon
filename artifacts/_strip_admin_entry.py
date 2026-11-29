from pathlib import Path

root = Path(r"d:\Scaler-WisprFlow-Hackathon\apps\web\src")

account = root / "features" / "account" / "AccountPages.tsx"
text = account.read_text(encoding="utf-8")
text = text.replace(
    'async function enter(persona: "citizen" | "officer" | "admin")',
    'async function enter(persona: "citizen" | "officer")',
)
old = """          {principal?.role === \"officer\" || principal?.role === \"admin\" ? <Link className=\"inline-flex min-h-11 items-center justify-center rounded-full bg-teal px-5 text-white\" to=\"/officer\">{principal.role === \"admin\" ? t(\"assignmentDesk\") : t(\"officerDesk\")}</Link> : null}
          {capabilities.data?.auth.demo_login ? (
            <>
              <Button type=\"button\" onClick={() => void enter(\"citizen\")}>{t(\"demoCitizen\")}</Button>
              <Button type=\"button\" tone=\"quiet\" onClick={() => void enter(\"officer\")}>{t(\"demoOfficer\")}</Button>
              <Button type=\"button\" tone=\"quiet\" onClick={() => void enter(\"admin\")}>{t(\"demoAdmin\")}</Button>
            </>
          ) : null}"""
new = """          {principal?.role === \"officer\" ? <Link className=\"inline-flex min-h-11 items-center justify-center rounded-full bg-teal px-5 text-white\" to=\"/officer\">{t(\"officerDesk\")}</Link> : null}
          {capabilities.data?.auth.demo_login ? (
            <>
              <Button type=\"button\" onClick={() => void enter(\"citizen\")}>{t(\"demoCitizen\")}</Button>
              <Button type=\"button\" tone=\"quiet\" onClick={() => void enter(\"officer\")}>{t(\"demoOfficer\")}</Button>
            </>
          ) : null}"""
if old not in text:
    raise SystemExit("AccountPages pattern not found")
account.write_text(text.replace(old, new), encoding="utf-8")
print("AccountPages ok")

officer = root / "features" / "officer" / "OfficerPage.tsx"
ot = officer.read_text(encoding="utf-8")
ot = ot.replace('role === "admin" ? t("assignmentDesk") : t("officerDesk")', 't("officerDesk")')
ot = ot.replace('role === "admin" ? t("adminLead") : t("officerLead")', 't("officerLead")')
officer.write_text(ot, encoding="utf-8")
print("OfficerPage ok")

for name in ("en.ts", "hi.ts", "kn.ts"):
    path = root / "locales" / name
    lines = path.read_text(encoding="utf-8").splitlines(True)
    out = [line for line in lines if not any(key in line for key in ("demoAdmin:", "assignmentDesk:", "adminLead:"))]
    path.write_text("".join(out), encoding="utf-8")
    print(name, "removed", len(lines) - len(out))

acc = account.read_text(encoding="utf-8")
en = (root / "locales" / "en.ts").read_text(encoding="utf-8")
assert "demoAdmin" not in acc
assert 'enter("admin")' not in acc
assert "demoAdmin" not in en
assert "assignmentDesk" not in en
print("VERIFY_OK")
