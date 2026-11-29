# NagarSuno Provider Setup

This file records the provider interfaces that are actually implemented in the repository. Do not place real API keys in this file, commits, screenshots or logs.

## Minimum RC1 Stack

For a live hackathon RC1, the smallest useful provider stack is:

1. One speech-to-text provider: Deepgram or Wispr Flow.
2. Gemini Vision for photographic evidence analysis, if a valid Gemini vision model is available.
3. Azure OpenAI text embeddings plus Azure AI Vision image embeddings only if similarity-based duplicate/evidence matching is required.
4. A local or test-only escalation receiver for integration proof. Real civic submission requires explicit authorization and consent.

The current backend does not implement a general live chat/reasoning LLM adapter. Intake, routing and workflow control remain deterministic application logic plus optional provider calls for voice, image assessment and embeddings.

## Provider Matrix

| Provider | Implemented use | Required env | Optional env | Health check | Fallback / current status |
| --- | --- | --- | --- | --- | --- |
| Deepgram | Request/response speech transcription via `POST /api/v1/voice/transcribe` and voice sessions. Raw audio is not retained. | `DEEPGRAM_API_KEY` | `DEEPGRAM_MODEL`, `DEEPGRAM_LANGUAGE`, `DEEPGRAM_SMART_FORMAT`, `DEEPGRAM_PUNCTUATE`, `DEEPGRAM_TIMEOUT_SECONDS`, `VOICE_AUDIO_MAX_BYTES`, `VOICE_TRANSCRIPTION_PROVIDER=deepgram` | Configure key, grant microphone and external speech consent, submit bounded synthetic audio to `/api/v1/voice/transcribe?provider=deepgram`. | Text intake remains available. Live verification is blocked without credentials. |
| Wispr Flow | Request/response transcription through generated client token and `/client_api`. | `WISPR_FLOW_API_KEY` | `WISPR_FLOW_BASE_URL`, `WISPR_FLOW_LANGUAGES`, `WISPR_FLOW_TIMEOUT_SECONDS`, `WISPR_FLOW_TOKEN_DURATION_SECONDS`, `VOICE_TRANSCRIPTION_PROVIDER=wispr_flow` | Configure key, grant consents, submit bounded synthetic audio to `/api/v1/voice/transcribe?provider=wispr_flow`. | Text intake remains available. Continuous WebSocket streaming is not implemented. |
| Gemini Vision | Civic-image observation extraction with constrained JSON output. | `GEMINI_API_KEY`, `GEMINI_VISION_MODEL` | none currently | Upload synthetic civic image, call image analysis with `provider: "gemini"`, verify provider/model metadata and structured categories. | Keyless image metadata checks remain available. Failed Gemini calls are not misreported as successful analysis. |
| Azure OpenAI embeddings | Text vector generation for semantic similarity. | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` | `AZURE_OPENAI_API_VERSION`, `AZURE_OPENAI_TIMEOUT_SECONDS` | Submit synthetic text through the embedding path used by matching tests or a focused adapter test. | Similarity matching remains disabled when not configured. No chat/completion adapter exists. |
| Azure AI Vision embeddings | Image vector generation for relevance/duplicate matching. | `AZURE_AI_VISION_ENDPOINT`, `AZURE_AI_VISION_API_KEY` | `AZURE_AI_VISION_API_VERSION`, `AZURE_AI_VISION_MODEL_VERSION`, `AZURE_AI_VISION_TIMEOUT_SECONDS` | Submit a sanitized synthetic image through `embed_image` and verify vector shape. | Photos can still be stored and keyless-checked, but not semantically matched. |
| External escalation endpoint | Configured HTTP POST of approved escalation dossier with idempotency key and required consent. | `NAGARSUNO_ESCALATION_SUBMISSION_URL` | `NAGARSUNO_ESCALATION_SUBMISSION_TOKEN`, `NAGARSUNO_ESCALATION_SUBMISSION_TIMEOUT_SECONDS` | Use an explicitly labeled local test receiver. Response must be JSON with non-empty `reference`. | Manual export remains available. Real government submission is disabled unless an authorized destination is configured. |
| S3-compatible storage | Optional evidence object storage for new uploads. | `NAGARSUNO_EVIDENCE_STORAGE=s3`, `NAGARSUNO_S3_ENDPOINT`, `NAGARSUNO_S3_BUCKET`, `NAGARSUNO_S3_ACCESS_KEY`, `NAGARSUNO_S3_SECRET_KEY` | `NAGARSUNO_S3_REGION` | Upload synthetic image and verify tracked object metadata/checksum. | Database evidence storage remains default. |

## Capability Reporting Rules

`GET /api/v1/system/capabilities`, `/api/v1/health/providers` and `/api/v1/voice/capabilities` must never treat an environment variable alone as live verification. Until a bounded live probe has run, report providers as configured or available for attempted use, but keep `live_verified: false`.

## Activation Order

1. Populate a local `.env` from `.env.example`; never commit it.
2. Start backend and verify `/health/ready`.
3. Call `/api/v1/system/capabilities` and confirm no secrets appear.
4. Grant the required consent purposes in the app before testing speech, image or external submission.
5. Run one bounded synthetic provider test per configured provider.
6. Record sanitized provider, model, duration and outcome in `PROGRESS.md` or `RELEASE_READINESS.md`.
