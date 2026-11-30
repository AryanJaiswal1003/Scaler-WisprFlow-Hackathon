# NagarSuno

**A voice-first, multilingual civic grievance platform.**

Built for the **Scaler × Wispr Flow Hackathon**.




NagarSuno helps citizens report civic issues such as potholes, garbage, broken streetlights and water leaks in **English, Hindi or Kannada**. Citizens can describe an issue conversationally, attach evidence and track its status. Officers can review assigned work, record actions and submit resolution updates.

> **Hackathon prototype:** Authority routing and external escalation connectors are simulated unless explicitly configured. NagarSuno does not submit complaints to real government departments by default. Provider-backed capabilities require appropriate credentials and do not fabricate model outputs when unavailable.

## Table of contents

- [Live demo](#live-demo)
- [Problem and solution](#problem-and-solution)
- [Core workflows](#core-workflows)
- [Quick start](#quick-start)
- [Feature availability](#feature-availability)
- [System architecture](#system-architecture)
- [Technology stack](#technology-stack)
- [Configuration](#configuration)
- [Testing and CI](#testing-and-ci)
- [Documentation](#documentation)
- [Limitations](#limitations)

## Live demo

| Resource | Link |
| --- | --- |
| Live application (Oracle Cloud Infrastructure) | [Open NagarSuno](https://129.159.236.63.nip.io/) |
| API readiness | [Health check](https://129.159.236.63.nip.io/health/ready) |
| Runtime capabilities | [Capabilities endpoint](https://129.159.236.63.nip.io/api/v1/system/capabilities) |
| API specification | [OpenAPI JSON](https://129.159.236.63.nip.io/openapi.json) |
| Source code | [Official GitHub repository](https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon) |
| CI | [GitHub Actions](https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon/actions) |

## Problem and solution

Reporting a civic issue can involve navigating unfamiliar forms, determining which department is responsible and repeatedly following up without knowing whether action has been taken. Language and accessibility barriers can make this process harder.

NagarSuno provides a conversational reporting interface, structured complaint intake, evidence attachment and a shared complaint lifecycle for citizens and officers. The prototype demonstrates how voice-enabled interaction and structured workflows can make civic reporting more accessible and traceable.

## Core workflows

### Citizen

1. Sign in using the citizen demo option.
2. Describe a civic issue in a supported language using text, or voice when available.
3. Provide location and supporting evidence as requested.
4. Review the complaint and confirm submission.
5. Track status and review resolution updates.

### Officer

1. Sign in using the officer demo option.
2. Review accessible complaints and assigned tasks.
3. Record actions and resolution evidence.
4. Submit updates for citizen review and follow-up.

For a connected citizen/officer demonstration, use the same demo group session where applicable. Demo sessions are isolated; an unrestricted demo administrator account is not supported.

```mermaid
flowchart TD
    A["Citizen describes issue"] --> B["Conversational intake"]
    B --> C["Location and evidence"]
    C --> D["Review and confirmation"]
    D --> E["Complaint created"]
    E --> F["Officer task and action"]
    F --> G["Resolution update"]
    G --> H["Citizen review and follow-up"]
```

## Quick start

### Prerequisites

- Git
- Docker with its engine running (Docker Desktop on Windows/macOS is suitable)
- Docker Compose v2

### Run locally

```bash
git clone https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon.git
cd Scaler-WisprFlow-Hackathon
docker compose up --build -d
```

Open **http://localhost:3000** in your browser after the services are ready.

- No `.env` file is required for the default local demo.
- No API keys are required to boot the application and access the main UI.
- Provider-backed features report their actual availability.
- External government submissions are disabled by default.

### Inspect or stop the local stack

```bash
docker compose ps
docker compose logs --tail=100
docker compose down
```

The stop command retains named volumes by default. Do not add `-v` unless you intentionally want to remove the local persistent volumes.

## Feature availability

| Feature | Without API keys | With providers configured |
| --- | --- | --- |
| Web application | Available | Available |
| Citizen and officer demo login | Available | Available |
| Conversational text complaint intake | Available | Available |
| Evidence upload and download | Available (database-backed) | Available |
| Image assessment | Keyless fallback only | Gemini or Azure integration, where configured |
| Live server speech-to-text | Not configured | Supported voice integration, subject to configuration |
| Server text-to-speech | Not configured | Sarvam, where configured |
| External escalation submission | Disabled | Configured HTTPS endpoint with appropriate safeguards |

The OCI deployment was previously verified for web access, demo login, text intake and evidence upload/download. Live provider calls require credentials and separate verification. Check the [runtime capabilities endpoint](https://129.159.236.63.nip.io/api/v1/system/capabilities) for the actual deployed configuration.

## System architecture

### Local development

```mermaid
flowchart LR
    U["Browser"] --> WEB["Nginx web server"]
    WEB --> API["FastAPI backend"]
    API --> PG[("PostgreSQL + PostGIS")]
    API --> R["Redis"]
    W["Celery worker + beat"] --> PG
    W --> R
```

- Browser → Web: `http://localhost:3000`
- Web → API: proxied as `/api/*`

### Production deployment (OCI)

```mermaid
flowchart LR
    U["Citizen or officer browser"] --> C["Caddy reverse proxy"]
    subgraph OCI["Oracle Cloud VM"]
        C --> WEB["Nginx frontend"]
        C --> API["FastAPI backend"]
        API --> PG[("PostgreSQL + PostGIS")]
        API --> R["Redis"]
        W["Celery worker + beat"] --> PG
        W --> R
    end
```

- Browser → Caddy: HTTPS

The diagrams describe the documented deployment topology; they are not live infrastructure discovery results.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React, Nginx |
| Backend API | Python, FastAPI |
| Agent workflow orchestration | LangGraph |
| Database and spatial data | PostgreSQL, PostGIS |
| Cache and task infrastructure | Redis, Celery |
| PDF rendering | Chromium with multilingual font support |
| Containerisation | Docker, Docker Compose |
| Production reverse proxy | Caddy |
| Cloud hosting | Oracle Cloud Infrastructure (OCI) |
| Testing and CI | pytest, Playwright, GitHub Actions, Gitleaks |

## Configuration

The default local demo is designed to work without API credentials. For optional integrations, consult [Provider configuration](docs/setup/PROVIDER_CONFIGURATION.md) and the repository's `.env.example`.

Provider integrations include speech-to-text, text-to-speech, image assessment and external escalation submission. Their availability depends on runtime configuration. Never commit real API keys, access tokens, private keys or production environment files.

## Testing and CI

The CI workflow checks five areas:

| Job | Purpose |
| --- | --- |
| `secret-scan` | Secret scanning |
| `compose-smoke` | Docker Compose startup and readiness |
| `backend` | Backend regression tests and database migrations |
| `web` | Frontend tests and production build |
| `e2e` | Playwright browser end-to-end tests |

**Recorded successful CI checkpoint:** [Run 46531809064](https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon/actions/runs/46531809064), commit [`f08a9e69`](https://github.com/AryanJaiswal1003/Scaler-WisprFlow-Hackathon/commit/f08a9e6990ece795482399bb5883fa91b0cfa678). All five jobs were reported passing. The local backend regression suite reported **240 passed, 19 skipped**.

These results describe a source-code verification checkpoint, not confirmation that the same commit has been deployed to OCI. The CI badge above reflects the workflow's current status.

- Backend tests: [`backend/tests/`](backend/tests/)
- Browser E2E tests: [`apps/web/e2e/`](apps/web/e2e/)
- Detailed results: [Test report](docs/testing/TEST_REPORT.md) and [Progress log](PROGRESS.md)

## Documentation

| Document | Purpose |
| --- | --- |
| [Documentation index](docs/README.md) | Navigate project documentation |
| [Local development](docs/setup/LOCAL_DEVELOPMENT.md) | Setup and judge evaluation instructions |
| [Provider configuration](docs/setup/PROVIDER_CONFIGURATION.md) | Optional integrations and credentials |
| [Production readiness](docs/audits/PRODUCTION_READINESS.md) | Deployment readiness evidence |
| [Hackathon submission checklist](docs/hackathon/SUBMISSION_CHECKLIST.md) | Submission requirements |
| [Test report](docs/testing/TEST_REPORT.md) | Recorded test results |
| [Progress log](PROGRESS.md) | Implementation and verification history |

## Limitations

- NagarSuno is a hackathon prototype, not an official government grievance portal.
- Authority routing and external submissions are simulated or disabled unless explicitly configured.
- Voice, image and other provider-backed functionality depends on credentials and service availability.
- A successful CI run does not independently establish production readiness or live provider functionality.
- Use synthetic complaints and avoid sharing sensitive personal information when evaluating the demo.

---

**NagarSuno — Built for the Scaler × Wispr Flow Hackathon.**
