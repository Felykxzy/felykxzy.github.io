# Zexora Shared AI (staging, disabled)
Separate Cloudflare Worker and D1 database; do not attach this to Slovopad or publish an OpenRouter secret in GitHub, Pages or a desktop executable.

- Worker entrypoint: `worker.mjs`, endpoint POST `/v1/mods`.
- Create a separate D1 database, execute `schema.sql`, bind it as `DB`.
- In Worker secrets configure `OPENROUTER_API_KEY` and a random private `QUOTA_SALT`. Use a restricted separate OpenRouter key with a provider-side spend limit. Never send the values in chat or commit them.
- Variables: `MODEL` must be `openrouter/free` or an available OpenRouter model ending in `:free`; `DAILY_LIMIT` (default 30, hard maximum 100); leave `ENABLED` unset until verified. Add a daily cron for retention.
- Add edge abuse controls before public use. Three attempts per client IP/day and a global quota are enforced by D1; these protect the model budget, not against all denial of service. Shared networks can share quota. No raw IP or prompts stored in D1.
- Set the public HTTPS endpoint in `ZEXORA_AI_PROXY_URL` to test with no local OpenRouter key. After deployment/validation set `SHARED_AI_URL` to that URL for all builds. Users with their own key retain the existing route.
- Tell users that their modpack description is sent to the external AI service. Do not send personal information.
- Test disabled/missing secret, malformed and oversized input, quota races, model failures, and requests without client IP before enabling. The isolated Worker and quota database are provisioned, with daily cleanup configured. The Worker remains disabled, has no upstream API key, and the launcher default endpoint remains unset. No upstream inference or live end-to-end acceptance test has been performed. OpenRouter requires users to be at least 18 years old; do not enable it for ineligible users. Evaluate an appropriately licensed, self-hosted model as an alternative.
