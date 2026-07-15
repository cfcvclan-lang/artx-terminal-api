"""
ARTX TERMINAL - backend
Pont entre le terminal HTML et Yahoo Finance (+ flux news RSS).

Deploiement Render.com :
  Build Command : pip install -r requirements.txt
  Start Command : uvicorn main:app --host 0.0.0.0 --port $PORT
"""

import time
import feedparser
import yfinance as yf
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="ARTX Terminal API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # a restreindre a ton domaine en prod
    allow_methods=["GET"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------- cache
_CACHE = {}
_TTL = 300  # 5 min : evite de se faire rate-limiter par Yahoo


def _cached(key, producer, ttl=_TTL):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = producer()
    _CACHE[key] = (now, val)
    return val


# ---------------------------------------------------------------- quotes
def _fetch_quotes(symbols):
    out = {}
    tk = yf.Tickers(" ".join(symbols))
    for s in symbols:
        try:
            t = tk.tickers[s.upper()]
            fi = t.fast_info
            last = fi.get("lastPrice")
            prev = fi.get("previousClose")
            out[s] = {
                "last": last,
                "prev": prev,
                "open": fi.get("open"),
                "high": fi.get("dayHigh"),
                "low": fi.get("dayLow"),
                "vol": fi.get("lastVolume"),
                "chg": (last - prev) if (last and prev) else None,
                "chgPct": ((last / prev - 1) * 100) if (last and prev) else None,
                "ccy": fi.get("currency"),
                "ok": last is not None,
            }
        except Exception as e:  # symbole invalide, delisting, etc.
            out[s] = {"ok": False, "err": str(e)[:120]}
    return out


@app.get("/quotes")
def quotes(symbols: str = Query(..., description="Liste separee par des virgules")):
    syms = [s.strip() for s in symbols.split(",") if s.strip()][:200]
    key = "q:" + ",".join(sorted(syms))
    data = _cached(key, lambda: _fetch_quotes(syms))
    return {"ts": int(time.time()), "data": data}


# ---------------------------------------------------------------- history
@app.get("/history")
def history(symbol: str, period: str = "6mo", interval: str = "1d"):
    def go():
        h = yf.Ticker(symbol).history(period=period, interval=interval)
        return {
            "symbol": symbol,
            "t": [int(i.timestamp()) for i in h.index],
            "c": [None if v != v else round(float(v), 4) for v in h["Close"]],
        }
    return _cached(f"h:{symbol}:{period}:{interval}", go, ttl=900)


# ---------------------------------------------------------------- news
FEEDS = {
    "MKT": "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",
    "BIZ": "https://feeds.a.dj.com/rss/WSJcomUSBusiness.xml",
    "WORLD": "https://feeds.a.dj.com/rss/RSSWorldNews.xml",
    "FR": "https://www.lemonde.fr/economie/rss_full.xml",
    "TECH": "https://feeds.a.dj.com/rss/RSSWSJD.xml",
    "REU": "https://www.investing.com/rss/news_25.rss",
    "CMD": "https://www.investing.com/rss/commodities_Metals.rss",
    "FX": "https://www.investing.com/rss/market_overview_Fundamental.rss",
}


@app.get("/news")
def news(limit: int = 60):
    def go():
        items = []
        for tag, url in FEEDS.items():
            try:
                f = feedparser.parse(url)
                for e in f.entries[:15]:
                    items.append({
                        "tag": tag,
                        "title": e.get("title", "")[:180],
                        "link": e.get("link", ""),
                        "ts": int(time.mktime(e.published_parsed))
                        if e.get("published_parsed") else int(time.time()),
                        "src": f.feed.get("title", tag)[:40],
                    })
            except Exception:
                continue
        items.sort(key=lambda x: x["ts"], reverse=True)
        return items[:limit]
    return {"ts": int(time.time()), "items": _cached(f"n:{limit}", go, ttl=600)}


@app.get("/")
def root():
    return {"status": "ARTX TERMINAL API up", "endpoints": ["/quotes", "/history", "/news"]}
