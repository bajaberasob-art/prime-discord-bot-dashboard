# PRIME Eclipse / visual phase 1
- Shared theme tokens, static backdrop caching, Arabic-aware pixel-fitted text, state-aware player cards, pills, progress meters, result footer and capped victory GIF encoding.
- XO classic, tactical and grand use the same new visual engine with original X/O vector marks, frozen square, oldest-piece and winning-cell indicators.
- Connect 4 uses an orbital board, disc highlights, gravity and per-player power status.
- Memory uses custom vector symbols (no emoji font dependency), hidden relic cards, combo meters and boost status. Hidden symbols never affect closed-card pixels.
- Normal boards stay PNG. Finished wins for these three games use a six-frame victory GIF when <=3 MiB, otherwise PNG. Rendering and encoding are offloaded from the event loop.
- No gameplay, currency, dashboard or database changes. Phase 2: dice, RPS, quiz and word. Existing other game renderers remain in use. Live Discord/mobile visual QA still required.
