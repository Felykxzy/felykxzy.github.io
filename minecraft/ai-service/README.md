# Zexora Shared AI — local Ollama staging

The Cloudflare Worker `zexora-shared-ai` and separate D1 database `zexora-ai-quota` are provisioned. Inference is **disabled** until a trusted host is configured and validated. No OpenRouter account or API key is needed for the shared route.

## Local host (Windows)

Install Ollama from its official site and run it in local-only mode. In PowerShell, set `$env:OLLAMA_NO_CLOUD = "1"` before starting `ollama serve` (exit any existing Ollama process first). Keep the default loopback binding. Download the Apache-2.0-licensed local model with `ollama pull qwen3:8b`. Verify it is available with `ollama list`.

On the host, generate a random secret (at least 32 characters) locally, store it securely, and set the environment variable `ZEXORA_GATEWAY_SECRET` without committing or sharing the value. Run `python ollama_gateway.py` from this directory using Python 3.12+. The gateway listens only on 127.0.0.1:8765; the raw Ollama API remains at 127.0.0.1:11434. It exposes only POST /v1/mods, validates requests, requires a bearer secret, and permits one inference at a time.

## Private connection

Do not forward ports on the home router or expose the raw Ollama API. For a future shared deployment, use a dedicated authenticated tunnel to the gateway (not to Ollama), with edge abuse protections and a trusted host. The Worker requires `OLLAMA_GATEWAY_URL` (an HTTPS URL ending in /v1/mods) and a secret `OLLAMA_GATEWAY_SECRET` matching the gateway. Configure both privately, and keep `ENABLED=false` until the connection is verified. Existing `QUOTA_SALT` and D1 binding `DB` must be retained.

The worker enforces 3 requests per IP and 30 globally per UTC day by default; the latter can be reduced through `DAILY_LIMIT`. These quotas are not comprehensive DDoS protection. The daily cleanup removes old hashed quota records; do not store raw IPs, prompts or secrets in logs. The model host must be online to answer; local inference uses electricity and compute. Public use needs privacy disclosures and appropriate safeguards for users.

## Acceptance before enabling

Verify that invalid credentials, oversized bodies, unrelated requests and busy/offline model failures are handled. Verify the model's outputs against real compatible catalog entries; never execute generated commands or trust hallucinated mod names. Test the disabled endpoint and both D1 limits. Do not enable the shared endpoint or set the launcher's default `SHARED_AI_URL` until end-to-end checks pass. The current deployment is staging only; no live inference or connection to the user's computer has been tested.
