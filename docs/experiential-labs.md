# Experiential Labs (P1 optional fallback)

This provider is disabled unless explicitly opted in. It is text-only and never used for action plans, attachments, or internal requests. It receives a fixed P1 identity prompt and the latest user message, not member memory, guild inventory, or conversation history. Free program data may be used for de-identified training/licensing; disclose that to members and never use for confidential content.

## Render setup
1. Create an account and complete the provider's card verification. Do not purchase credits; disable auto-recharge.
2. Create a dedicated API key in the provider dashboard and add it to the current PRIME service as `EXPLABS_API_KEY` (secret).
3. Confirm the user/key is entitled to a **free-only** alias via the authenticated GET /v1/models endpoint. Set `EXPLABS_FREE_MODEL` to a supported listed alias: `gpt-6-luna:free` (default), `deepseek-flash-latest:free`, or `deepseek-v4.1-flash:free`. If no alias appears, the provider intentionally remains unavailable; bare model IDs are not used because some core allowances can overflow into paid credits.
4. After member privacy disclosure, set `PRIME_AI_ALLOW_EXPLABS=1` and deploy. Set it to 0 to disable at any time.

The shared router limits this provider to 10 requests/minute per model and falls back on errors, including 402/429. The gateway enforces its own token windows; there is no separate durable local daily budget. Never set a paid model as a workaround.

Official references: https://docs.experientiallabs.ai/kb/free-models and https://docs.experientiallabs.ai/docs/quickstart.
