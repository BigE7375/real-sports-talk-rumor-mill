#!/usr/bin/env python3
"""Real Sports Talk: curated, near-live sports transaction and rumor headlines."""
import argparse
import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from pathlib import Path

STATE = Path("state/seen.json")
UTC = dt.timezone.utc
COMMON = ["espn.com", "apnews.com", "cbssports.com", "nbcsports.com", "sportsnet.ca",
          "nytimes.com", "reuters.com"]
# League: (search terms, official domains, specialist/credible outlets, direct RSS)
LEAGUES = {
    "NFL": ("NFL", ["nfl.com"], ["profootballrumors.com", "nfltraderumors.co"], ["https://www.profootballrumors.com/feed", "https://www.espn.com/espn/rss/nfl/news"]),
    "NCAA": ('("college football" OR "college basketball" OR NCAA)', ["ncaa.com", "ncaa.org"], ["on3.com", "247sports.com"], ["https://www.espn.com/espn/rss/ncf/news", "https://www.espn.com/espn/rss/ncb/news", "https://www.espn.com/espn/rss/ncw/news"]),
    "NBA": ("NBA", ["nba.com"], ["hoopsrumors.com"], ["https://www.hoopsrumors.com/feed", "https://www.espn.com/espn/rss/nba/news"]),
    "MLB": ("MLB", ["mlb.com"], ["mlbtraderumors.com"], ["https://www.mlbtraderumors.com/feed", "https://www.espn.com/espn/rss/mlb/news"]),
    "NHL": ("NHL", ["nhl.com"], ["prohockeyrumors.com", "tsn.ca", "dailyfaceoff.com"], ["https://www.prohockeyrumors.com/feed", "https://www.espn.com/espn/rss/nhl/news"]),
    "SPHL": ('(SPHL OR "Southern Professional Hockey League")', ["thesphl.com"], ["flohockey.tv", "fieldpasshockey.com", "postandcourier.com"], ["https://www.thesphl.com/feed"]),
    "ECHL": ("ECHL", ["echl.com"], ["flohockey.tv", "fieldpasshockey.com", "dailyfaceoff.com"], []),
    "AHL": ('(AHL OR "American Hockey League")', ["theahl.com"], ["flohockey.tv", "fieldpasshockey.com", "dailyfaceoff.com"], ["https://theahl.com/feed"]),
    "FPHL": ('(FPHL OR "Federal Prospects Hockey League")', ["federalhockey.com"], ["flohockey.tv", "fieldpasshockey.com"], []),
    "PWHL": ('(PWHL OR "Professional Women\x27s Hockey League")', ["thepwhl.com"], ["theicegarden.com", "flohockey.tv", "tsn.ca", "dailyfaceoff.com"], []),
    "WWE": ("WWE", ["wwe.com"], ["fightful.com", "pwinsider.com", "f4wonline.com"], []),
}
EMOJI = {"NFL":"🏈","NCAA":"🎓","NBA":"🏀","MLB":"⚾","NHL":"🏒","SPHL":"🏒",
         "ECHL":"🏒","AHL":"🏒","FPHL":"🏒","PWHL":"🏒","WWE":"🤼"}
# Restrict to sports-business/roster developments, not general news or gossip.
MOVEMENT = re.compile(r"\b(trad(?:e|es|ed|ing)|sign(?:s|ed|ing|ings)?|re-sign(?:s|ed|ing)?|"
    r"free agenc(?:y|ies)|free agents?|contracts?|extensions?|waiv(?:e|es|ed|ers)|"
    r"acquir(?:e|es|ed|ing)|recall(?:s|ed)?|assign(?:s|ed|ment)?|"
    r"roster moves?|transactions?|transfer portal|transfer(?:s|red|ring)?|"
    r"recruit(?:s|ing|ment)?|commit(?:s|ted|ment)?|decommit(?:s|ted)?|"
    r"realignment|expansion|relocation|franchise|"
    r"coach(?:es|ing)?|manager|general manager|"
    r"hir(?:e|es|ed|ing)|fir(?:e|es|ed|ing)|"
    r"release(?:s|d)?|return(?:s|ed|ing)?|retir(?:e|es|ed|ement|ing))\b", re.I)
SPECULATION = re.compile(r"\b(rumou?rs?|reportedly|reports?|sources?|"
    r"could|might|may|potential|possible|expected|likely|"
    r"interested|interest in|target(?:s|ing)?|linked|"
    r"explor(?:e|es|ing)|consider(?:s|ing)?|"
    r"talks|negotiat(?:e|es|ing|ions)|eyeing|"
    r"predictions?|proposals?|would|should|plans? to|"
    r"close to|set to|on the verge|in the mix)\b|\?", re.I)
DEFINITIVE = re.compile(r"\b(announc(?:e|es|ed)|confirm(?:s|ed)|"
    r"signs|signed|re-signs|re-signed|trades|traded|acquires|acquired|"
    r"hires|hired|fires|fired|waives|waived|"
    r"released|releases|recalls|recalled|assigns|assigned|"
    r"transactions|retires|retired|commits|committed|"
    r"agrees to|named head coach|parts ways)\b", re.I)
EXCLUDE = re.compile(r"\b(arrest(?:ed|s)?|assault|accus(?:ed|ation|ations)|alleg(?:ed|ations)|"
    r"criminal|lawsuit|scandal|abuse|investigation|domestic violence|"
    r"medical|diagnos(?:is|ed)|injur(?:y|ies|ed)|death|dies|"
    r"betting|odds|fantasy|mock draft|power rankings|game recap|"
    r"what if|dream trade|hypothetical|trade ideas|trade simulator|"
    r"rumor roundup|rumour roundup|rumor mill|rumors roundup|grades)\b", re.I)
# A generic coaching headline is not a coaching-change story.
COACH_ONLY = re.compile(r"\b(coach(?:es|ing)?|manager)\b", re.I)
COACH_CHANGE = re.compile(r"\b(hir(?:e|es|ed|ing)|fir(?:e|es|ed|ing)|search|"
    r"candidate|vacancy|replacement|interview(?:s|ed)?|resign(?:s|ed)?|"
    r"extension|contract|dismiss(?:ed|al)?|parts ways|named|retir(?:es|ed|ement))\b", re.I)

def domain(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""

def allowed(host, domains):
    return any(host == d or host.endswith("." + d) for d in domains)

def normalize(value):
    return " ".join(re.findall(r"\w+", value.casefold()))

def key(value):
    return hashlib.sha256(value.encode()).hexdigest()

def clean_text(value):
    return " ".join(html.unescape(value or "").split())

def parse_date(value):
    try:
        value = email.utils.parsedate_to_datetime(value)
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        return None

def classify(title, official):
    if EXCLUDE.search(title) or not MOVEMENT.search(title):
        return None
    if not MOVEMENT.search(COACH_ONLY.sub("", title)) and not COACH_CHANGE.search(title):
        return None
    if SPECULATION.search(title):
        return "RUMOR / UNCONFIRMED"
    if official and DEFINITIVE.search(title):
        return "OFFICIALLY CONFIRMED"
    if DEFINITIVE.search(title):
        return "REPORTED / NOT OFFICIALLY CONFIRMED"
    return None

def google_url(league):
    topic, official, specialist, _ = LEAGUES[league]
    domains = official + specialist + COMMON
    sites = "(" + " OR ".join("site:" + d for d in domains) + ")"
    if league in {"SPHL","ECHL","AHL","FPHL","PWHL"}:
        # Official feeds often omit the league name in article titles.
        topic = "(" + topic + " OR " + " OR ".join("site:" + d for d in official) + ")"
    q = topic + ' (trade OR signing OR contract OR transactions OR "transfer portal" OR coach OR expansion OR rumors OR return) ' + sites + " when:1d"
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q":q,"hl":"en-US","gl":"US","ceid":"US:en"})

def fetch(league, feed, indexed):
    topic, official, specialist, _ = LEAGUES[league]
    try:
        request = urllib.request.Request(feed, headers={"User-Agent":"RealSportsTalkRumorMill/1.0 (RSS reader)"})
        with urllib.request.urlopen(request, timeout=15) as response:
            data = response.read(3_000_000)
        root = ET.fromstring(data)
        items = []
        for item in root.findall("./channel/item"):
            title = clean_text(item.findtext("title"))
            link = clean_text(item.findtext("link"))
            date = parse_date(item.findtext("pubDate"))
            source_node = item.find("source")
            source_url = source_node.get("url", "") if source_node is not None else feed
            source_name = clean_text(source_node.text if source_node is not None else domain(feed))
            host = domain(source_url)
            # Discard unknown outlets even if a search engine includes one.
            if not allowed(host, official + specialist + COMMON):
                continue
            if not indexed and not allowed(domain(link), official + specialist + COMMON):
                continue
            if indexed and domain(link) not in {"news.google.com", host} and not allowed(domain(link), official + specialist + COMMON):
                continue
            if not link.startswith("https://") and not link.startswith("http://"):
                continue
            if indexed and source_name and title.endswith(" - " + source_name):
                title = title[:-(len(source_name)+3)].strip()
            if not title or not date:
                continue
            status = classify(title, allowed(host, official))
            if status:
                items.append({"league":league, "title":title, "source":source_name or host,
                              "link":link, "date":date.isoformat(), "status":status,
                              "indexed":indexed, "normalized":normalize(title)})
        print(f"{league} / {domain(feed)}: {len(items)} eligible items")
        return items, True
    except Exception as exc:
        # A dead feed must not stop the other leagues. No secret URLs logged.
        print(f"::warning::{league} / {domain(feed)} feed unavailable ({type(exc).__name__})")
        return [], False

def unique_url(url):
    p = urllib.parse.urlsplit(url)
    if p.hostname == "news.google.com":
        return p.netloc + p.path
    return domain(url) + p.path.rstrip("/")

def duplicate(item, seen):
    for old in seen:
        if (old.get("status") != item["status"]):
            continue
        if old.get("url") == key(unique_url(item["link"])):
            return True
        if old.get("title") == item["normalized"]:
            return True
        if old.get("league") == item["league"]:
            a, b = set(old.get("title","").split()), set(item["normalized"].split())
            if len(a & b) >= 4 and len(a & b) / max(len(a | b), 1) >= .80:
                return True
            if SequenceMatcher(None, old.get("title",""), item["normalized"]).ratio() >= .90:
                return True
    return False

def remember(item):
    return {"url":key(unique_url(item["link"])), "title":item["normalized"],
            "league":item["league"], "status":item["status"], "at":dt.datetime.now(UTC).isoformat()}

def save(seen):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    target = STATE.with_suffix(".tmp")
    target.write_text(json.dumps(seen, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    target.replace(STATE)

def load():
    if not STATE.exists():
        return []
    cutoff = dt.datetime.now(UTC) - dt.timedelta(days=14)
    return [x for x in json.loads(STATE.read_text(encoding="utf-8"))
            if dt.datetime.fromisoformat(x["at"]) >= cutoff]

def discord_escape(text):
    return re.sub(r"([\\*_~\x60|<>])", r"\\\1", text).replace("@", "@\u200b")

def embed(item):
    status = item["status"]
    confirmed = status == "OFFICIALLY CONFIRMED"
    rumor = status.startswith("RUMOR")
    marker = "🟢" if confirmed else "🟡" if rumor else "🔵"
    color = 0x2EBD85 if confirmed else 0xEAB308 if rumor else 0x4285F4
    source = discord_escape(item["source"][:100])
    note = "Publisher article via Google News" if item["indexed"] else "Read original article"
    link = item["link"].replace(" ", "%20").replace("(", "%28").replace(")", "%29")
    return {"username":"Real Sports Talk Rumor Mill","allowed_mentions":{"parse":[]},
            "embeds":[{"author":{"name":f'{EMOJI[item["league"]]}  {item["league"]}  |  REAL SPORTS TALK'},
                "title":item["title"][:250], "url":link,
                "description":f'**{marker}  {status}**\n\n**Source:** {source}\n[{note}]({link})',
                "color":color,"timestamp":item["date"],
                "footer":{"text":"RUMOR MILL • Automated headline classification"}}]}

def send(webhook, payload):
    # Only Discord HTTPS webhooks are accepted. Never print credentials.
    parts = urllib.parse.urlsplit(webhook)
    if (parts.scheme != "https" or parts.hostname not in {"discord.com","discordapp.com",
        "canary.discord.com","ptb.discord.com"} or not parts.path.startswith("/api/webhooks/")):
        raise RuntimeError("Invalid Discord webhook URL")
    url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "wait=true", ""))
    data = json.dumps(payload).encode()
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers={"Content-Type":"application/json",
                "User-Agent":"RealSportsTalkRumorMill/1.0"}, method="POST")
            with urllib.request.urlopen(req, timeout=20) as response:
                if response.status not in (200, 204):
                    raise RuntimeError("Discord returned unexpected status")
            return
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                wait = float(e.headers.get("Retry-After","2"))
                time.sleep(max(1, min(30, wait)))
                continue
            raise RuntimeError(f"Discord HTTP {e.code}; check webhook settings") from None
        except (urllib.error.URLError, TimeoutError):
            # A timeout might have delivered the message: avoid an immediate retry.
            raise RuntimeError("Discord connection failed; delivery may be uncertain") from None

def self_test():
    assert len(LEAGUES) == 11
    assert classify("Team signs veteran forward", True) == "OFFICIALLY CONFIRMED"
    assert classify("Team reportedly signs veteran forward", True) == "RUMOR / UNCONFIRMED"
    assert classify("Team signs veteran forward", False) == "REPORTED / NOT OFFICIALLY CONFIRMED"
    assert classify("Coach talks about last night's game", False) is None
    assert classify("Team trade rumors: player accused of assault", False) is None
    assert classify("Team could trade veteran receiver", False) == "RUMOR / UNCONFIRMED"
    now = dt.datetime.now(UTC).isoformat()
    item = {"league":"NFL","title":"Team could trade veteran receiver","normalized":"team could trade veteran receiver",
            "source":"Example","link":"https://example.com/article","status":"RUMOR / UNCONFIRMED","date":now,"indexed":False}
    assert duplicate(item, [remember(item)])
    assert not duplicate(dict(item, status="OFFICIALLY CONFIRMED"), [remember(item)])
    assert embed(item)["allowed_mentions"] == {"parse":[]}
    print("All offline checks passed.")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--test-webhook", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    webhook = os.environ.get("DISCORD_WEBHOOK_URL","").strip()
    if not args.dry_run and not webhook:
        raise RuntimeError("Set repository secret DISCORD_WEBHOOK_URL first.")
    if args.test_webhook:
        send(webhook, {"username":"Real Sports Talk Rumor Mill","allowed_mentions":{"parse":[]},
            "embeds":[{"title":"✅  RUMOR MILL CONNECTED","description":
            "**Connection successful!**\n\nYour Real Sports Talk rumor feed is ready.\nThis is a connection test, not a news report.",
            "color":0x2EBD85,"footer":{"text":"REAL SPORTS TALK • TEST"}}]})
        print("Test delivered.")
        return
    now = dt.datetime.now(UTC)
    seen = load()
    jobs = [(l, google_url(l), True) for l in LEAGUES]
    jobs += [(l, f, False) for l, (_, _, _, feeds) in LEAGUES.items() for f in feeds]
    all_items, healthy = [], set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch,*job):job[0] for job in jobs}
        for future in concurrent.futures.as_completed(futures):
            items, ok = future.result()
            all_items.extend(items)
            if ok:
                healthy.add(futures[future])
    if not healthy:
        raise RuntimeError("All RSS feeds failed; no fabricated stories were posted.")
    absent = sorted(set(LEAGUES)-healthy)
    if absent:
        print("::warning::No accessible feeds for: " + ", ".join(absent))
    cutoff = now - dt.timedelta(hours=24 if STATE.exists() else 6)
    recent = [x for x in all_items if cutoff <= dt.datetime.fromisoformat(x["date"]) <= now + dt.timedelta(minutes=10)]
    # Prefer a publisher's direct RSS link over a search-index copy of the same title.
    recent.sort(key=lambda x:(x["indexed"], -dt.datetime.fromisoformat(x["date"]).timestamp()))
    selected = []
    run_seen = list(seen)
    for item in recent:
        if duplicate(item, run_seen):
            continue
        selected.append(item)
        run_seen.append(remember(item))
    # Avoid a backlog flooding the channel: up to six recent headlines per run.
    selected.sort(key=lambda x:x["date"], reverse=True)
    selected = selected[:6]
    for item in reversed(selected):
        if args.dry_run:
            print(f'{item["league"]} | {item["status"]} | {item["title"]}')
            continue
        send(webhook, embed(item))
        seen.append(remember(item))
        save(seen)
        time.sleep(1)
    if not args.dry_run:
        save(seen)
    print(f"{len(selected)} {'candidate' if args.dry_run else 'delivered'} headlines; {len(healthy)}/11 leagues reachable.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Only controlled exception messages are exposed; webhook tokens stay secret.
        print(f"::error::{type(exc).__name__}: {str(exc) if isinstance(exc, RuntimeError) else 'Run failed; review configuration.'}")
        sys.exit(1)
