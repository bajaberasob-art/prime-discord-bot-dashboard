# PRIME Arcade final expansion (V-E/F/G)
Owner requested cancellation of new realtime session recovery (V-D). No restoration system was added; pre-existing durable sessions remain intact.

## Implemented
- Six named computer personas with local vector avatars, four difficulty choices (easy, medium, hard, mixed), separate synthetic identities. Guild-specific maximum/default counts and switches for all 34 catalog entries.
- Original native live lobbies: add/remove/fill seats, host-only difficulty selection. All eight realtime game engines have automated turn branches. UNO uses real playable hands; Connect4 Power evaluates legal actions; Mafia uses role-scoped votes and templated public dialogue; Chairs uses varied reaction time; Roulette uses available skills; Heist and Vaults use existing decision APIs; Buckshot uses fictional game state. These are local policies, not LLM agents.
- /game smart: public mixed-human casual rooms for 11 registered turn-based games, private action selectors, spectators through public board, rematch and close. /game practice retains private 13-engine academy with persona avatars.
- /game party_ai: 1–7 simulated opponents for each of 15 party games; Geo supports eight total seats, private country picker and coordinate input. Simulated quiz/geographic accuracy, not actual photo recognition. All AI party results are transient and excluded from ranking.
- /game ranked: seven classic duels, opponent acceptance, fixed rules, per-guild monthly Elo and tiers, three counted/active meetings per pair within rolling 24h, exactly-once rating transaction. /game season and /game history, player profile past-season title (at least five matches), dashboard standings. Existing watch/replay, world privacy and automatic tournament publishing retained.
- Four new room games and shared party prompt cards use Eclipse visuals. Added 25 trivia items, 29 unique additional words, 4 odd-one-out and 7 typing phrases. Geo retains static result map; country/coordinate controls are interactive, not a clickable world map.
- AI games do not enter persistent human rank/reward claims. Existing durable human economy rules unchanged.

## Verification boundaries
CI and live Discord/dashboard smoke tests must pass before merge. These are rules-based policies, not human-level reasoning. Public AI lobbies for durable games are separate casual rooms, not injected into saved ranked sessions. No new global Elo, automatic seasonal currency payouts, animated map, additional verified street imagery or redesigned tournament engine. No live session restore. Existing world and tournament features remain in place; no claim of completed deployment. 
