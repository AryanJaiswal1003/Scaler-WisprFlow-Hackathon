# Demonstration guide (credential-free first)

This guide is designed for hackathon judges who run NagarSuno with **no API keys**.

## 1) Start the stack

```bash
docker compose up --build
```

Open `http://localhost:3000`.

## 2) Enter as a demo citizen

- Choose **Enter as citizen** (demo).
- Start a text conversation and submit a simple civic issue.
- Upload a small image as evidence (stored privately in Postgres for the demo stack).

## 3) Enter as a demo officer

- Choose **Enter as officer** (demo).
- Inspect assigned work views and task actions.

## 4) What is intentionally disabled without providers

- Live server speech-to-text (Deepgram/Wispr Flow)
- Server text-to-speech (Sarvam)
- Live image model calls (Gemini / Foundry / Azure)
- External escalation submission (no endpoint is configured by default)

The UI and capability endpoints surface these as “not configured” instead of pretending they work.

