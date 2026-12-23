# Radar

A personal news page. Every 15 minutes GitHub Actions reads about seventy public feeds, groups reports of the same event, ranks them, and publishes one page with at most fifteen events on top. No account, no key, no secrets, no cost.

Ranking: a small open model (Qwen3.5-4B, Apache 2.0, run with llama.cpp on the free runner) reads each headline once and rates its importance, what kind of statement it is, and whether two similar headlines are one event. Rules then add or subtract points. A second small model (bge-m3, MIT) turns headlines into vectors, so reports of one event are grouped by meaning, in any language (`packages/radar/meaning.py`). A story that only one outlet has, with no official source, never reaches the top level. If the models fail, rules alone decide and nothing reaches the top two levels. The model can be wrong.

Only headlines, links, times and the short summaries that the feeds publish are kept, for seven days. All rights stay with the sources.

Each event gets an importance level and a support level (which outlets report it, first-hand or not, whether the headline is an accusation or rumour). Outlets with the same headline count once, because they usually print one agency story. An unconfirmed claim never reaches the top level. The support level is not a fact check.

- Change sources: `packages/radar/feeds.json`
- Change ranking: `packages/radar/weights.json`
- Change the questions for the model: `packages/radar/prompts.json`
- `packages/radar/feature_model.json`: a small classifier trained on 348 hand-labelled headlines; it tells features from news using the same vectors
- Times: the first known publication time, never later than the first sighting; sources that give only a date are marked as such on the page
- Read marks live in the reader's browser. A read event returns only after a new development with three outlets (or two and a high rating), or a jump in the death toll. Events shown on several visits and never opened sink.
- Tests: `python3 -m unittest discover -s tests/radar -p 'test_*.py'`
- Rhythm: `relay.yml` waits in the `half-hour` environment (wait timer 13 minutes), then starts the next run
- Stop it: Actions → relay → Disable workflow, then the same for radar
