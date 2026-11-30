# Provider configuration (optional)

NagarSuno starts and runs **without any external provider credentials**. Optional providers are used **only when configured** and only behind explicit consent gates where applicable. This file documents the adapters that exist in the repository and their configuration.

## Minimum provider setup for a “full” demo

- **Credential-free demo (recommended for judging)**: no providers required.
- **Live server speech-to-text**: configure **one** provider (Deepgram *or* Wispr Flow).
- **Server speech synthesis** (optional; only needed if a device has no Hindi/Kannada voice): Sarvam.
- **Photo “same problem” matching** (optional): Azure AI Foundry (vision + text models) *or* Azure AI Vision + Azure OpenAI embeddings (legacy path).
- **External escalation submission** (optional): set a dedicated HTTPS receiver endpoint; never enable a real government submission.

## Provider matrix (implemented adapters)

| Provider | Purpose | Required env vars | Optional env vars | Cost implications | Live OCI status (today) | Verification status |
|---|---|---|---|---|---|---|
| Deepgram | Speech-to-text (`/api/v1/voice/transcribe`) | `DEEPGRAM_API_KEY` | `DEEPGRAM_MODEL`, `DEEPGRAM_LANGUAGE`, `DEEPGRAM_TIMEOUT_SECONDS`, `DEEPGRAM_SMART_FORMAT`, `DEEPGRAM_PUNCTUATE`, `VOICE_AUDIO_MAX_BYTES` | Paid per audio minute (provider billing) | Not configured | Runtime capability reports “not configured”; live transcription blocked without key |
| Wispr Flow | Speech-to-text (`/api/v1/voice/transcribe`) via client token + `/client_api` | `WISPR_FLOW_API_KEY` | `WISPR_FLOW_BASE_URL`, `WISPR_FLOW_LANGUAGES`, `WISPR_FLOW_TIMEOUT_SECONDS`, `WISPR_FLOW_TOKEN_DURATION_SECONDS`, `VOICE_TRANSCRIPTION_PROVIDER` | Paid per usage (provider billing) | Not configured | Runtime capability reports “not configured”; live transcription blocked without key |
| Sarvam | Server text-to-speech (`/api/v1/voice/synthesize`) | `SARVAM_API_KEY` | `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER` | Paid per character (provider billing) | Not configured | Runtime capability reports “not configured”; live TTS blocked without key |
| Gemini Vision | Image observations + candidate categories | `GEMINI_API_KEY`, `GEMINI_VISION_MODEL` | none | Paid per token / image (provider billing) | Not configured | Adapter validates model id; live calls blocked without key |
| Azure AI Foundry | “Same problem” photo description + matching judge | `FOUNDRY_CHAT_ENDPOINT`, `FOUNDRY_CHAT_API_KEY`, `FOUNDRY_CHAT_MODEL`, `FOUNDRY_VISION_MODEL` | `FOUNDRY_TIMEOUT_SECONDS` | Paid per token | Not configured | Adapter exists; live calls blocked without credentials |
| Azure OpenAI | Text embeddings (legacy similarity) | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | `AZURE_OPENAI_API_VERSION`, `AZURE_OPENAI_TIMEOUT_SECONDS` | Paid per token | Not configured | Adapter exists; live calls blocked without credentials |
| Azure AI Vision | Image embeddings (legacy similarity) | `AZURE_AI_VISION_ENDPOINT`, `AZURE_AI_VISION_API_KEY` | `AZURE_AI_VISION_API_VERSION`, `AZURE_AI_VISION_MODEL_VERSION`, `AZURE_AI_VISION_TIMEOUT_SECONDS` | Paid per call | Not configured | Adapter exists; live calls blocked without credentials |
| External submission endpoint | POST approved escalation payload to a configured HTTPS receiver | `NAGARSUNO_ESCALATION_SUBMISSION_URL` | `NAGARSUNO_ESCALATION_SUBMISSION_TOKEN`, `NAGARSUNO_ESCALATION_SUBMISSION_TIMEOUT_SECONDS` | Depends on your endpoint | Not configured | Adapter exists; disabled unless explicitly set |
| S3-compatible storage | Store evidence outside Postgres | `NAGARSUNO_EVIDENCE_STORAGE=s3`, `NAGARSUNO_S3_ENDPOINT`, `NAGARSUNO_S3_BUCKET`, `NAGARSUNO_S3_ACCESS_KEY`, `NAGARSUNO_S3_SECRET_KEY` | `NAGARSUNO_S3_REGION` | Storage + egress depends on provider | Not used on OCI (DB storage) | Implemented; local/OCI default is database-backed evidence |

Notes:

- Provider configuration must not be added to git history. Use `.env` locally or SOPS (`config/secrets.dev.sops.env`) for development.
- The production deployment is intentionally configured to avoid paid providers by default.
