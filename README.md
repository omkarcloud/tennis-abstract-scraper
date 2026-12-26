# 🚀 Tennis Abstract Scraper

Tennis Abstract Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Tennis Abstract data for free.

## ✨ What Can I Get?

- 👤 **Full profiles of 3,800+ ranked ATP & WTA players** — country, birth date, plays, backhand, current & peak rank, Elo, titles, career splits and head-to-heads
- 🎾 **Every match of a career — 1,526 for Novak Djokovic alone** — date, tournament, surface, round, score, opponent, both ranks, aces, double faults, serve and break points
- 📊 **18,600+ matches charted shot by shot** — serve direction, return depth, rally length, winners, forced & unforced errors, and every point in order
- 🏆 **Results back to 1877, 1,200+ tournaments a season** — draws, scores, seeds, player stat totals, Elo ratings, live forecasts and 43 stat reports

## 🎾 Example: A Full Player Profile

```json
{
  "id": "104925/NovakDjokovic",
  "name": "Novak Djokovic",
  "tour": "atp",
  "country": "SRB",
  "link": "https://www.tennisabstract.com/cgi-bin/player.cgi?p=NovakDjokovic",
  "birth_date": "1987-05-22",
  "plays": "Right",
  "backhand": "two-handed",
  "current_rank": 12,
  "peak_rank": 1,
  "peak_rank_date": "2011-07-04",
  "elo_rank": 4,
  "elo_rating": 2047,
  "wikipedia_link": "https://en.wikipedia.org/wiki/Novak_Djokovic",
  "tables": {
    "recent_events": { "title": "Major and Recent Events", "rows": [
      { "event": "Australian Open", "years": 21, "matches": 119, "wins": 108, "losses": 11, "win_percent": 90.8, "best": "W" }
    ] },
    "career_splits": { "title": "Career Tour-Level Splits", "rows": [
      { "split": "Hard", "matches": 902, "wins": 758, "losses": 144, "win_percent": 84.0, "hold_percent": 87.2, "break_percent": 30.9 }
    ] },
    "head_to_heads": { "title": "Most Frequent Head-to-Heads", "rows": [
      { "meetings": 60, "opponent": { "name": "Rafael Nadal", "country": "ESP" }, "wins": 31, "losses": 29, "first": 2006, "last": 2024 }
    ] }
  }
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Tennis Abstract Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/tennis-abstract-scraper
cd tennis-abstract-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Tennis Abstract answers your own connection, so you need no proxy. It allows 3 player, tournament or season pages per 10 seconds per address, so those calls wait their turn, 4 seconds apart. To skip the wait, set `TENNIS_ABSTRACT_PROXY=http://user:pass@host:port` to a rotating proxy.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/players/profile?player=NovakDjokovic"
```

```json
{
  "id": "104925/NovakDjokovic",
  "name": "Novak Djokovic",
  "tour": "atp",
  "country": "SRB",
  "birth_date": "1987-05-22",
  "plays": "Right",
  "backhand": "two-handed",
  "current_rank": 12,
  "peak_rank": 1,
  "elo_rank": 4,
  "elo_rating": 2047,
  "twitter": "DjokerNole",
  "tables": {
    "year_end_rankings": { "title": "Year-End Rankings", "rows": [
      { "year": 2025, "atp_rank": 4, "points": 4820, "elo_rank": 3, "hard_elo": 2042, "clay_elo": 2047, "grass_elo": 2000 }
    ] },
    "recent_finals": { "title": "Recent Titles and Finals", "rows": [
      { "date": "2026-09-30", "tournament": "Beijing", "round": "F", "result": "W", "opponent": { "name": "Alex De Minaur" }, "score": "7-6(3) 0-1 RET" }
    ] }
  }
}
```

All 16 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

16 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Player Profile | `/players/profile` | A player's full profile, titles, splits and head-to-heads in one call |
| Search Players | `/players/search` | The player id behind any name, for every player endpoint |
| Player Matches | `/players/matches` | Every match of a career with score, ranks and serve stats |
| Player Match Stats / Player Charting Stats | `/players/match-stats`, `/players/charting` | Serve speed, winners, errors and shot-by-shot stats, match by match |
| Official Rankings / Elo Ratings | `/rankings/official`, `/rankings/elo` | Every ranked player, plus Elo ratings overall and by surface |
| Current Tournaments / Tournament Forecast | `/tournaments/current`, `/tournaments/forecast` | Live events and each player's chance of reaching every round |
| Tournaments / Tournament Results | `/tournaments/list`, `/tournaments/results` | Every event since 1877 with its draw, scores and stat totals |
| Charted Matches / Charted Match Stats / Charted Match Points | `/charted-matches/list`, `/charted-matches/details`, `/charted-matches/points` | 18,600+ matches charted shot by shot, every point in order |
| Reports / Report Details | `/reports/list`, `/reports/details` | 43 stat reports: leaderboards, rankings by age, head-to-head grids |


## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/tennis-abstract-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=tennis-abstract-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/tennis-abstract-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=tennis-abstract-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://tennis-abstract-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/players/profile",
    params={"player": "NovakDjokovic"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Tennis Abstract Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/tennis-abstract-scraper-github-whatsapp)

[![Ask Us by Email about Tennis Abstract Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Tennis%20Abstract%20Scraper%20API&body=I%20need%20help%20using%20the%20Tennis%20Abstract%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/tennis-abstract-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/tennis-abstract-scraper)
