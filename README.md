# Radar

A personal news page. Every 15 minutes GitHub Actions reads about fifty public feeds, groups reports of the same event, scores them with the rules in `packages/radar/weights.json`, and publishes one page with at most fifteen events on top. No AI and no secrets.

Only headlines, links, times and the short summaries that the feeds publish are kept, for seven days. All rights stay with the sources.

Each event gets an importance level and a support level (which outlets report it, first-hand or not, whether the headline is an accusation or rumour). The support level is not a fact check.

- Change sources: `packages/radar/feeds.json`
- Change ranking: `packages/radar/weights.json`
- Tests: `python3 -m unittest discover -s tests/radar -p 'test_*.py'`
- Rhythm: `relay.yml` waits in the `half-hour` environment (wait timer 13 minutes), then starts the next run
- Stop it: Actions → relay → Disable workflow, then the same for radar
