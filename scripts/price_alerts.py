#!/usr/bin/env python3
"""Checks the Steam price of every game on a wishlist and writes price-drop
alerts to Supabase, where the site's bell reads them.

Runs from GitHub Actions twice a day. No key beyond the site's public
publishable key (the same one index.html ships with), no paid service.

First run only records the current prices (no alerts). Every run after that
compares with the stored price and writes an alert when it is lower.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

SB_URL = os.environ.get("SB_URL") or "https://ffwwdpjdbbfpcbkvnblw.supabase.co"
SB_KEY = os.environ.get("SB_KEY") or "sb_publishable_wgIEwaNhrXsoyaeP0nuQUw_gXSPJhB4"
CC = os.environ.get("STEAM_CC") or "eg"        # Egypt store prices
BATCH = 40
PAUSE = 2.0
KEEP_DAYS = 30
UA = "CheckpointPriceCheck/1.0 (+https://belalshinog44-jpg.github.io/game-vault-v2/)"
DRY = "--dry" in sys.argv
HERE = os.path.dirname(os.path.abspath(__file__))
GAMES_JSON = os.path.join(HERE, "..", "games.json")


def log(msg):
    print(msg, flush=True)


def http(method, url, body=None, headers=None, timeout=40):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", UA)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:600]
    except Exception as e:  # network
        return 0, str(e)[:300]


def sb(method, path, body=None, headers=None):
    h = {"apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY,
         "Content-Type": "application/json"}
    h.update(headers or {})
    status, raw = http(method, SB_URL.rstrip("/") + path, body, h)
    if status < 200 or status >= 300:
        raise RuntimeError("supabase %s %s -> %s %s" % (method, path, status, raw[:200]))
    return json.loads(raw) if raw.strip() else None


def load_games():
    with open(GAMES_JSON, encoding="utf-8") as f:
        games = json.load(f)
    by_id, by_steam = {}, {}
    for g in games:
        gid = g.get("id")
        sid = g.get("steamId")
        if gid is None:
            continue
        by_id[str(gid)] = g
        if sid:
            by_steam[int(sid)] = g
    return by_id, by_steam


def wishlist():
    rows = sb("GET", "/rest/v1/wishlist?select=id,parent&limit=20000") or []
    out = []
    for r in rows:
        if r.get("id") and r.get("parent"):
            out.append((str(r["id"]), str(r["parent"])))
    return out


def steam_prices(appids):
    prices = {}
    for i in range(0, len(appids), BATCH):
        chunk = appids[i:i + BATCH]
        q = urllib.parse.urlencode({
            "appids": ",".join(str(a) for a in chunk),
            "cc": CC,
            "filters": "price_overview",
            "l": "english",
        })
        status, raw = http("GET", "https://store.steampowered.com/api/appdetails?" + q)
        if status != 200:
            log("steam batch %d-%d failed: %s %s" % (i, i + len(chunk), status, raw[:120]))
            time.sleep(PAUSE * 2)
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            log("steam batch %d-%d: bad json" % (i, i + len(chunk)))
            continue
        for appid in chunk:
            entry = data.get(str(appid)) or {}
            po = (entry.get("data") or {}).get("price_overview") if entry.get("success") else None
            if po and po.get("final") is not None:
                prices[int(appid)] = {
                    "final": int(po.get("final")),
                    "initial": int(po.get("initial") or po.get("final") or 0),
                    "currency": po.get("currency") or "",
                    "finalText": po.get("final_formatted") or "",
                    "initialText": po.get("initial_formatted") or "",
                    "pct": int(po.get("discount_percent") or 0),
                }
        time.sleep(PAUSE)
    return prices


def stored_prices():
    rows = sb("GET", "/rest/v1/steam_prices?select=id,data&limit=20000") or []
    out = {}
    for r in rows:
        try:
            out[int(r["id"])] = r.get("data") or {}
        except (TypeError, ValueError):
            continue
    return out


def main():
    by_id, by_steam = load_games()
    wl = wishlist()
    log("wishlist rows: %d" % len(wl))
    wanted = {}                      # appid -> [(gameId, uid)]
    skipped = 0
    for gid, uid in wl:
        g = by_id.get(gid)
        if not g or not g.get("steamId"):
            skipped += 1
            continue
        wanted.setdefault(int(g["steamId"]), []).append((g.get("id"), uid))
    log("games with a Steam id: %d (skipped %d with none)" % (len(wanted), skipped))
    if not wanted:
        log("nothing to check")
        return 0

    now = steam_prices(sorted(wanted))
    log("steam answered for %d of %d" % (len(now), len(wanted)))
    old = stored_prices()

    alerts = []
    upserts = []
    drops = 0
    for appid, cur in sorted(now.items()):
        prev = old.get(appid)
        upserts.append({"id": str(appid), "data": dict(cur, at=datetime.now(timezone.utc).isoformat(timespec="seconds"))})
        if not prev or prev.get("final") is None:
            continue                 # first time we see it: just remember the price
        if cur["final"] >= int(prev["final"]):
            continue                 # not cheaper
        drops += 1
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        for gid, uid in wanted.get(appid, []):
            g = by_id.get(str(gid)) or by_steam.get(appid) or {}
            alerts.append({
                "id": "%s_%s_%s_%s" % (uid, appid, cur["final"], day),
                "uid": uid,
                "data": {
                    "game": (g.get("title") or "لعبة")[:80],
                    "gameId": g.get("id"),
                    "steamId": appid,
                    "newText": cur["finalText"],
                    "oldText": prev.get("finalText") or "",
                    "pct": cur["pct"],
                    "currency": cur["currency"],
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                },
            })
    log("price drops: %d, alerts to write: %d" % (drops, len(alerts)))

    if DRY:
        log("dry run, nothing written")
        return 0

    if upserts:
        sb("POST", "/rest/v1/steam_prices?on_conflict=id", upserts,
           {"Prefer": "resolution=merge-duplicates,return=minimal"})
    if alerts:
        sb("POST", "/rest/v1/price_alerts?on_conflict=id", alerts,
           {"Prefer": "resolution=merge-duplicates,return=minimal"})

    cut = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    sb("DELETE", "/rest/v1/price_alerts?created_at=lt." + urllib.parse.quote(cut), None,
       {"Prefer": "return=minimal"})
    log("done")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log("FAILED: %r" % (e,))
        sys.exit(1)
