from pathlib import Path

updates = {
    "hi.ts": (
        '  draftNoPoint: "इस मसौदे का नक्शे पर बिंदु नहीं है।",\n',
        '  draftNoPoint: "इस मसौदे का नक्शे पर बिंदु नहीं है।",\n'
        '  saveMapPoint: "यह नक्शा बिंदु सहेजें",\n'
        '  "event_issue.map_point_added": "नक्शा बिंदु जोड़ा गया",\n',
    ),
    "kn.ts": (
        '  draftNoPoint: "ಈ ಕರಡಿಗೆ ನಕ್ಷೆಯ ಬಿಂದು ಇಲ್ಲ.",\n',
        '  draftNoPoint: "ಈ ಕರಡಿಗೆ ನಕ್ಷೆಯ ಬಿಂದು ಇಲ್ಲ.",\n'
        '  saveMapPoint: "ಈ ನಕ್ಷೆ ಬಿಂದು ಉಳಿಸಿ",\n'
        '  "event_issue.map_point_added": "ನಕ್ಷೆ ಬಿಂದು ಸೇರಿಸಲಾಗಿದೆ",\n',
    ),
}

root = Path(r"d:\Scaler-WisprFlow-Hackathon\apps\web\src\locales")
for name, (needle, replacement) in updates.items():
    path = root / name
    text = path.read_text(encoding="utf-8")
    if "saveMapPoint" in text:
        print(name, "already")
        continue
    if needle not in text:
        raise SystemExit(f"missing needle in {name}")
    path.write_text(text.replace(needle, replacement, 1), encoding="utf-8")
    print(name, "ok")
