# Real Sports Talk — Rumor Mill

Automatically posts roster, trade, signing, coaching, expansion and related headlines to one Discord text channel, with a five-minute GitHub Actions schedule (runs can be delayed by GitHub).

## Setup

1. In the Discord Rumor Mill text channel, open Edit Channel → Integrations → Webhooks → New Webhook. Copy the webhook URL.
2. In this repository, open Settings → Secrets and variables → Actions → New repository secret. Name it `DISCORD_WEBHOOK_URL`, paste the webhook URL as the value, and add the secret. Do not commit the URL or share it in a public message.
3. Open Actions → Real Sports Talk Rumor Mill → Run workflow. Select `test-webhook` and run it. Look for the connection test in Discord.
4. Run again with `dry-run` to inspect eligible headlines in the run logs without posting, or `live` to post eligible new stories.
5. Scheduled runs continue automatically. If the history-saving step fails, confirm Actions can write repository contents and the default branch permits the workflow's commits.

## Coverage and labels

NFL, NCAA (college football and basketball, recruiting and realignment), NBA, MLB, NHL, SPHL, ECHL, AHL, FPHL, PWHL and WWE. Sources are limited to a publisher-domain allowlist, including official leagues, ESPN, AP, specialist trade-rumor publications and wrestling outlets. Direct RSS is preferred where available; indexed items link to the publisher through Google News. Smaller leagues may have few or no recent items.

- 🟡 **RUMOR / UNCONFIRMED** — wording suggests speculation or an attributed report.
- 🔵 **REPORTED / NOT OFFICIALLY CONFIRMED** — a definitive-sounding media headline, not official verification.
- 🟢 **OFFICIALLY CONFIRMED** — definitive headline on an allowlisted official league domain, without speculative wording.

Labels are conservative, automated headline heuristics, not human fact-checking or an independent verification of every claim. Click through to read the source. The feed only posts headline text and links; it excludes general gossip, speculative match activity, and sensitive/off-field allegations using keyword filters.

Posts at most six eligible new headlines per run, with persistent 14-day URL/title and near-title duplicate history in `state/seen.json`. A changed status can be posted as an update. Similar stories written very differently can still appear twice, and interruption between Discord acceptance and saving history may cause a duplicate. Feed availability and indexing delays vary. No external API key or paid service is required by this code. No posts are generated when sources are unavailable.

## Maintenance

`python3 rumor_mill.py --self-test` runs offline checks. GitHub's manual dry run checks live feeds without posting. The source allowlist and keyword filters are in `rumor_mill.py`. A public repo's GitHub-hosted runners normally have free standard minutes; scheduled workflows may stop after 60 days without repository activity or be delayed/dropped under heavy GitHub load.

