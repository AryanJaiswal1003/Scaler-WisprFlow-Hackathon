## Known limitations (verified)

### Live speech providers (paid / key-gated)

- **Deepgram live mic tests** are guarded and skipped by default (requires `DEEPGRAM_API_KEY` and explicit opt-in).
- When no live speech provider is configured, the UI must remain honest (no “fake success” for live transcription).

### External semantic matching providers (paid / key-gated)

- Same-report photo/text matching providers (e.g. Azure/Gemini/Foundry) require explicit consent and provider configuration.
- In demo / keyless operation, the product verifies **the missing-provider state** rather than making paid calls.

### Performance

- Production web bundles include optional heavy features (e.g. diagramming/markdown rendering) that can increase JS size; chunk size warnings may appear in builds.

