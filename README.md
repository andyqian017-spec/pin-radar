# Radar

A personal news page. Every 15 minutes (hourly from midnight to 6 am in California) GitHub Actions reads about seventy public feeds, groups reports of the same event, ranks them, and publishes one page with at most fifteen events on top. No account, no key, no cost.

Ranking: a small open model (Qwen3.5-4B, Apache 2.0, run with llama.cpp on the free runner) reads each headline once and rates its importance, what kind of statement it is, and whether two similar headlines are one event. Rules then add or subtract points. A second small model (bge-m3, MIT) turns headlines into vectors, so reports of one event are grouped by meaning, in any language (`packages/radar/meaning.py`). A story that only one outlet has, with no official source, never reaches the top level. If the models fail, rules alone decide and nothing reaches the top two levels. The model can be wrong.

Only headlines, links, times and the short summaries that the feeds publish are kept, for seven days. All rights stay with the sources.

Each event gets an importance level and a support level (which outlets report it, first-hand or not, whether the headline is an accusation or rumour). Outlets with the same headline count once, because they usually print one agency story. An unconfirmed claim never reaches the top level. In a wide event only the reports of the development in the headline count, not everything written about the affair. What is only being considered ("weighs", "could") never reaches the top level either. The support level is not a fact check.

- Change sources: `packages/radar/feeds.json`
- Change ranking: `packages/radar/weights.json`
- Change the questions for the model: `packages/radar/prompts.json`
- `packages/radar/feature_model.json`: a small classifier trained on 348 hand-labelled headlines; it tells features from news using the same vectors
- Times: the first known publication time, never later than the first sighting; sources that give only a date are marked as such on the page
- Read marks live in the reader's browser. A read event returns only after a new development with three outlets (or two and a high rating), or a jump in the death toll. Events shown on several visits and never opened sink.
- Headline of a large event: the wording that most outlets share, not simply the newest one
- Strangers in a wide event: the model is asked about each part once; parts it calls another story (under 0.10) become their own event. On 169 hand-labelled parts this took out 82 of 107 strangers and wrongly cut 6 of 62 that belonged
- A line that only Wikipedia's list has loses points; it needs a second outlet
- A story that no second established outlet has picked up after four hours loses ten points in all (of nine big stories in 3.5 days of December 2026, eight had a second outlet within four hours). A post that only Hacker News has stays below "worth reading", except a model release
- A single accident or crime with fewer than fifty dead loses up to 22 points: sad for those hit, but it ends there. Two more questions to the small model decide this; on 170 headlines labelled by hand (2026-12-26) they found 18 of 22 and were wrong on 1 of 148. The wording was chosen on the same headlines, so expect somewhat worse
- "重点关注" adds 18 points to a field, 9 if a story still waits for a second outlet, none to a bare Hacker News post, and never makes a story 必看. A link can set it: `#up=ai_cs,business&down=tech`; the choice stays in that browser
- The search box at the foot finds any of the listed events of the last three days, in English or Chinese
- Run it without GitHub: `bash packages/radar/local.sh` (Linux tested; Mac needs `brew install llama.cpp` and is untested). It makes one update and sets up no timer
- Two headlines count as one event only if the model says so in both orders on average; one order alone joined a farm bill to a coal tariff
- "求讲解" copies a question with the links, to paste into Claude; the page itself sends nothing
- Chinese lines under the English ones, made by the same local model with a list of names (`glossary.json`); dropped if a number is missing or the model doubts its own translation; an unsure one is made twice and the surer one kept. A button hides them. Some shown are still wrong or odd; a translation-only model (Hy-MT2-1.8B) was faster but wrong more often
- Phone message through ntfy.sh, only if the repository secret `NTFY_TOPIC` is set: 90 points or more, five outlets, well supported, first seen within six hours, at most three a day, silent from 10 pm to 7 am. Remove the secret to stop it
- Several events of one affair: the first keeps its place, the next ones move down by up to a fifth
- `daily.json`: the ten weightiest events of each of the last thirty days
- Self-check at the foot of the page: how many items of Wikipedia's hand-made list of current events were ranked worth reading, and which were not
- `packages/radar/static/`: icon, manifest and a small service worker, so the page can sit on a phone's home screen and open without a network
- The model files (3 GB) are kept in the Actions cache, so they are not downloaded every run
- Tests: `python3 -m unittest discover -s tests/radar -p 'test_*.py'`
- Rhythm: `relay.yml` waits in the `half-hour` environment (wait timer 13 minutes), then starts the next run
- Stop it: Actions → relay → Disable workflow, then the same for radar
