# Reflection Answers

## 1. Briefly describe your process from start to finish, including assumptions, decisions, and tradeoffs.

I started by reducing the prompt to the smallest defensible backend: fetch prices, detect large daily moves, attach nearby news, expose that through one analysis endpoint, then add a narrow chat endpoint over cached analysis. I chose FastAPI, a small service layer, and a single SQLite cache table for final analysis payloads instead of building a larger schema. The main assumptions were that a 30-day window and a flat 2% adjusted-close threshold were acceptable for v1, and that the goal was evidence-based explanation rather than true causal attribution. The main tradeoff was simplicity and transparency over broader coverage or more advanced ranking.

## 2. Are you happy with your solution? Why or why not?

Yes, for the scope I chose. The app works end to end, the routes are small, the payloads are structured, the cache behavior is predictable, and the chat path stays grounded in cached evidence instead of acting like a general assistant. The weakest part is still news relevance, especially for macro or indirect drivers, but that was a deliberate tradeoff to keep the system small and reviewable.

## 3. What would you do differently if you got to do this over again?

I would spend more time on article quality and ranking. The first improvements would be better duplicate filtering, better handling of low-signal articles, and a lightweight cache freshness policy so repeated analyses stay predictable without becoming stale indefinitely.

## 4. Did you get stuck anywhere? How did you get unstuck?

The main issue was test infrastructure, not product logic. The in-memory SQLite database initially used separate connections, so the cache table was not visible across requests in the API tests. I fixed that by switching the test engine to `StaticPool`, which made the tests deterministic and shared the same DB across sessions. I also hit one small dependency issue early because FastAPI's test client needed `httpx`; adding it fixed testing and future HTTP integrations at the same time.
