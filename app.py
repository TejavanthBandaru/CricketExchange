# app.py
import os
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

import requests
import time
import json
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from flask import Flask, abort, render_template, jsonify, request, url_for, redirect, Response, session

# ======================
# CONFIG (from config.py, with env overrides)
# ======================
try:
    import config as _cfg
    BASE = os.getenv("ENTITYSPORT_BASE", getattr(_cfg, "ENTITYSPORT_BASE", "https://restapi.entitysport.com/v2"))
    ACCESS_KEY = os.getenv("ENTITYSPORT_ACCESS_KEY", getattr(_cfg, "ENTITYSPORT_ACCESS_KEY", None))
    SECRET_KEY = os.getenv("ENTITYSPORT_SECRET_KEY", getattr(_cfg, "ENTITYSPORT_SECRET_KEY", None))
except Exception:
    BASE = os.getenv("ENTITYSPORT_BASE", "https://restapi.entitysport.com/v2")
    ACCESS_KEY = os.getenv("ENTITYSPORT_ACCESS_KEY")
    SECRET_KEY = os.getenv("ENTITYSPORT_SECRET_KEY")

# Validate required credentials
if not ACCESS_KEY or not SECRET_KEY:
    print("WARNING: Using default API credentials. For production, set environment variables:")
    print("export ENTITYSPORT_ACCESS_KEY=your_access_key")
    print("export ENTITYSPORT_SECRET_KEY=your_secret_key")

app = Flask(__name__)
app.secret_key = 'cricket_dashboard_secret_key_2024'  # Change this in production

# ======================
# STATIC FILES & PARTIALS
# ======================
@app.route('/partials/header.html')
def serve_header_partial():
    """Serve the header partial for dynamic loading"""
    try:
        with open(os.path.join(os.path.dirname(__file__), 'partials', 'header.html'), 'r', encoding='utf-8') as f:
            content = f.read()
        response = Response(content, mimetype='text/html')
        # Add cache control headers to ensure fresh header content
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
        return response
    except FileNotFoundError:
        return Response("<!-- Header partial not found -->", mimetype='text/html', status=404)

# ---------- HTTP session with keep-alive & retries ----------
_session = requests.Session()
_session.mount(
    "https://",
    HTTPAdapter(max_retries=Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504]))
)

# ---------- Simple token cache ----------
_token_cache: Dict[str, float] = {"token": "", "exp": 0.0}

# ----------------------
# Simple in-memory cache (used by API and SSE)
# ----------------------
_cache_store: Dict[str, Tuple[float, object]] = {}

def cache_get(key: str):
    try:
        exp, val = _cache_store.get(key, (0.0, None))
        if exp > time.time():
            return val
    except Exception:
        pass
    return None

def cache_set(key: str, value: object, ttl: int):
    try:
        _cache_store[key] = (time.time() + ttl, value)
    except Exception:
        pass

# ======================
# AUTH
# ======================
def get_token() -> str:
    """Authenticate and return a token (raises on failure)."""
    # Reuse cached token for ~50 minutes
    if _token_cache["token"] and time.time() < _token_cache["exp"]:
        return _token_cache["token"]
    try:
        r = _session.post(
            f"{BASE}/auth/",
            data={"access_key": ACCESS_KEY, "secret_key": SECRET_KEY, "extend": 1},
            timeout=20,
        )
        r.raise_for_status()
    except requests.RequestException as e:
        raise SystemExit(f"[AUTH] HTTP error: {e}")

    try:
        j = r.json()
    except ValueError:
        raise SystemExit(f"[AUTH] Non-JSON response: {r.text[:400]}")

    if j.get("status") != "ok" or "token" not in (j.get("response") or {}):
        raise SystemExit(f"[AUTH] Failed: {j}")
    tok = j["response"]["token"]
    _token_cache["token"] = tok
    _token_cache["exp"] = time.time() + 3000  # ~50 minutes TTL
    return tok

# ======================
# HELPERS
# ======================
def fetch_matches(
    token: str,
    *,
    status: Optional[int] = None,   # 1=Upcoming, 2=Result, 3=Live, 4=Cancelled
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    per_page: int = 50,
    pre_squad: Optional[bool] = None
) -> List[Dict]:
    """Fetch matches with pagination."""
    params: Dict[str, str] = {"token": token, "per_page": str(per_page), "paged": "1"}
    if status is not None:
        params["status"] = str(status)
    if date_from:
        params["date_from"] = date_from
    if date_to:
        params["date_to"] = date_to
    if pre_squad is True:
        params["pre_squad"] = "true"
    elif pre_squad is False:
        params["pre_squad"] = "false"

    items: List[Dict] = []
    retried_auth = False
    while True:
        res = _session.get(f"{BASE}/matches/", params=params, timeout=25)
        if res.status_code in (401, 403) and not retried_auth:
            # refresh token once
            _token_cache["exp"] = 0.0
            params["token"] = get_token()
            retried_auth = True
            res = _session.get(f"{BASE}/matches/", params=params, timeout=25)
        if res.status_code in (401, 403):
            # give up gracefully for this endpoint/page
            break
        res.raise_for_status()
        j = res.json()
        # If plan doesn't allow this variant (e.g., pre_squad), retry once without it
        if j.get("status") in ("noaccess", "accessdenied") and params.get("pre_squad") is not None:
            params.pop("pre_squad", None)
            retried_auth = True  # avoid another token refresh
            continue
        if j.get("status") != "ok":
            break

        batch = j.get("response", {}).get("items", []) or []
        items.extend(batch)
        total_pages = int(j.get("response", {}).get("total_pages", 1) or 1)
        cur_page = int(params["paged"])
        if cur_page >= total_pages:
            break
        params["paged"] = str(cur_page + 1)
    return items

def get_mid(m: Dict) -> str:
    return str(m.get("match_id") or m.get("mid") or m.get("id") or "")

def get_cid(m: Dict) -> str:
    if m.get("cid") is not None:
        return str(m.get("cid"))
    comp = m.get("competition") or {}
    return str(comp.get("cid") or "")

def build_match_urls(mid: str, token: str, cid: Optional[str] = None) -> Dict[str, str]:
    urls = {
        "scorecard":          f"{BASE.rstrip('/')}/matches/{mid}/scorecard?token={token}",
        "squads":             f"{BASE.rstrip('/')}/matches/{mid}/squads?token={token}",
        "commentary":         f"{BASE.rstrip('/')}/matches/{mid}/commentary?token={token}",
        "live":               f"{BASE.rstrip('/')}/matches/{mid}/live?token={token}",
        "fantasy_summary":    f"{BASE.rstrip('/')}/matches/{mid}/fantasy-summary?token={token}",
        "fantasy_scorecard":  f"{BASE.rstrip('/')}/matches/{mid}/fantasy-scorecard?token={token}",
        "fantasy_points":     f"{BASE.rstrip('/')}/matches/{mid}/point?token={token}",
    }
    if cid:
        urls["fantasy_roster"] = f"{BASE.rstrip('/')}/competitions/{cid}/squads/{mid}?token={token}"
        urls["comp_info"]      = f"{BASE.rstrip('/')}/competitions/{cid}?token={token}"
        urls["comp_standings"] = f"{BASE.rstrip('/')}/competitions/{cid}/standings?token={token}"  # primary
    return urls

# Focused helper for completed (previous) matches
def build_previous_match_urls(mid: str, token: str, cid: Optional[str] = None) -> Dict[str, str]:
    """
    Return only the useful URLs for a completed (previous) match.
    """
    urls: Dict[str, str] = {
        "scorecard":         f"{BASE}/matches/{mid}/scorecard?token={token}",
        "squads":            f"{BASE}/matches/{mid}/squads?token={token}",
        "commentary":        f"{BASE}/matches/{mid}/commentary?token={token}",
        "live_snapshot":     f"{BASE}/matches/{mid}/live?token={token}",
        "fantasy_summary":   f"{BASE}/matches/{mid}/fantasy-summary?token={token}",
        "fantasy_scorecard": f"{BASE}/matches/{mid}/fantasy-scorecard?token={token}",
        "fantasy_points":    f"{BASE}/matches/{mid}/point?token={token}",
    }
    if cid:
        urls["competition_info"] = f"{BASE}/competitions/{cid}?token={token}"
        urls["competition_standings"] = f"{BASE}/competitions/{cid}/standings?token={token}"
    return urls

def unique_competitions(*lists: List[Dict]) -> List[Tuple[str, str]]:
    """Return [(cid, comp_title)] unique from provided match lists."""
    seen = set()
    comps: List[Tuple[str, str]] = []
    for L in lists:
        for m in L:
            cid = get_cid(m)
            if not cid or cid in seen:
                continue
            title = (m.get("competition") or {}).get("title") or (m.get("title") or "")
            # If title is a match title, chop "Team A vs Team B" — use competition.title when available
            comp_title = (m.get("competition") or {}).get("title") or f"Competition {cid}"
            seen.add(cid)
            comps.append((cid, comp_title))
    return comps

# --- Minimal helpers for Playing XI (Starting XI) and News ---
def build_squads_url(mid: str, token: str) -> str:
    """
    Playing XI / squads for a match.
    Example shape:
    https://restapi.entitysport.com/v2/matches/{mid}/squads?token={token}
    """
    return f"{BASE.rstrip('/')}/matches/{mid}/squads?token={token}"


def build_news_urls(token: str, cid: Optional[str] = None, per_page: int = 30) -> Dict[str, str]:
    """
    Returns general cricket news and (optionally) competition-specific news.
    Example shapes:
      General:
        https://restapi.entitysport.com/v2/news/?sport=cricket&per_page=30&token={token}
      Competition:
        https://restapi.entitysport.com/v2/competitions/{cid}/news?per_page=30&token={token}
    """
    urls: Dict[str, str] = {
        "general": f"{BASE.rstrip('/')}/news/?sport=cricket&per_page={per_page}&token={token}"
    }
    if cid:
        urls["competition"] = f"{BASE.rstrip('/')}/competitions/{cid}/news?per_page={per_page}&token={token}"
    return urls

# --- helper: tiny logger
def _log(msg, *args):
    try:
        print("[tournament]", msg % args if args else msg, flush=True)
    except Exception:
        pass

# ---------- helper: fetch competition header ----------
def fetch_competition_info(token: str, cid: str) -> dict:
    info = {
        "cid": str(cid),
        "title": f"Tournament {cid}",
        "abbr": "", "season": "", "format": "",
        "start_date": "", "end_date": "", "logo": "",
    }
    url = f"{BASE.rstrip('/')}/competitions/{cid}"
    try:
        r = _session.get(url, params={"token": token}, timeout=25)
        _log("GET %s -> %s", url, r.status_code)
        if r.ok:
            j = r.json()
            if j.get("status") == "ok":
                c = j.get("response") or {}
                info.update({
                    "title": c.get("title") or info["title"],
                    "abbr": c.get("abbr") or "",
                    "season": (c.get("season") or c.get("season_year") or ""),
                    "format": c.get("format") or c.get("type") or "",
                    "start_date": c.get("datestart") or c.get("start_date") or "",
                    "end_date": c.get("dateend") or c.get("end_date") or "",
                    "logo": (c.get("logo_url") or c.get("image") or ""),
                })
    except Exception as e:
        _log("competition info error: %s", e)
    return info

# Normalize a simple Starting XI list from squads
def extract_starting_eleven(squads_obj: Dict[str, Dict]) -> Dict[str, List[Dict[str, str]]]:
    def _norm(players: List[Dict]) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for p in players or []:
            if not isinstance(p, dict):
                name = str(p)
                if name:
                    out.append({"name": name, "role": "Player"})
                continue
            name = (p.get("name") or p.get("player") or p.get("player_name") or "").strip()
            role = (p.get("role") or p.get("player_role") or p.get("type") or "Player").strip()
            if name:
                out.append({"name": name, "role": role or "Player"})
        return out

    result = {"team1": [], "team2": []}
    try:
        t1 = squads_obj.get("team1") or {}
        t2 = squads_obj.get("team2") or {}
        t1_xi = _norm((t1.get("playing_xi") or [])[:11])
        t2_xi = _norm((t2.get("playing_xi") or [])[:11])
        # Fallback to first 11 from full squad if XI missing
        if not t1_xi:
            t1_xi = _norm((t1.get("squad") or [])[:11])
        if not t2_xi:
            t2_xi = _norm((t2.get("squad") or [])[:11])
        result["team1"] = t1_xi
        result["team2"] = t2_xi
    except Exception:
        pass
    return result

# ======================
# STANDINGS / POINTS TABLE
# ======================
def fetch_comp_standings(token: str, cid: str) -> Dict:
    """
    Try dedicated standings endpoint first.
    Fallback to competition info (some plans embed standings inside).
    Returns a normalized dict:
    {
      'standing_type': 'completed'|'per_round'|...,
      'groups': [
          {'name': 'Group A', 'rows': [ { 'team': '...', 'p': 0, 'w': 0, ... }, ... ]},
          ...
      ]
    }
    """
    # 1) Dedicated standings endpoint
    url = f"{BASE.rstrip('/')}/competitions/{cid}/standings"
    try:
        r = requests.get(url, params={"token": token}, timeout=25)
        if r.ok:
            j = r.json()
            if j.get("status") == "ok":
                resp = j.get("response") or {}
                return normalize_standings(resp)
    except Exception:
        pass

    # 2) Fallback: Competition Info may embed standings
    url2 = f"{BASE.rstrip('/')}/competitions/{cid}"
    try:
        r2 = requests.get(url2, params={"token": token}, timeout=25)
        if r2.ok:
            j2 = r2.json()
            if j2.get("status") == "ok":
                resp2 = j2.get("response") or {}
                if "standings" in resp2:
                    return normalize_standings(resp2["standings"])
    except Exception:
        pass

    return {"standing_type": "unavailable", "groups": []}

def normalize_standings(raw: Dict) -> Dict:
    """
    Convert EntitySport standings payload into a simple structure our template can render,
    handling both 'completed' tables and per-round/group tables.
    """
    if not raw:
        return {"standing_type": "unavailable", "groups": []}

    standing_type = raw.get("standing_type") or raw.get("type") or "completed"
    groups = []

    # Common shapes we’ve seen:
    # raw['standings'] -> list of groups OR direct rows
    # Each group may have 'group_name'/'round_name' and 'standings' rows
    root = raw.get("standings") or raw

    if isinstance(root, list):
        # list of groups
        for g in root:
            gname = g.get("group_name") or g.get("round_name") or g.get("name") or "Standings"
            rows_raw = g.get("standings") or g.get("rows") or []
            rows = [normalize_row(r) for r in rows_raw]
            if rows:
                groups.append({"name": gname, "rows": rows})
    elif isinstance(root, dict):
        # maybe a single table
        rows_raw = root.get("standings") or root.get("rows") or []
        rows = [normalize_row(r) for r in rows_raw]
        if rows:
            groups.append({"name": root.get("group_name") or "Standings", "rows": rows})

    return {"standing_type": standing_type, "groups": groups}

def normalize_row(r: Dict) -> Dict:
    """Map various possible keys to a common set."""
    return {
        "team": r.get("team_name") or r.get("team") or (r.get("team_short_name") or r.get("short_name")) or "",
        "p":    r.get("played") or r.get("p") or r.get("matches") or 0,
        "w":    r.get("won") or r.get("w") or 0,
        "l":    r.get("lost") or r.get("l") or 0,
        "t":    r.get("tied") or r.get("t") or 0,
        "n":    r.get("nr") or r.get("n") or r.get("noresult") or 0,
        "nr":   r.get("nrr") or r.get("netrr") or r.get("net_run_rate") or "",
        "pts":  r.get("points") or r.get("pts") or 0,
        "form": r.get("recent_form") or r.get("form") or "",
    }

# ======================
# NEWS (best-effort across plans)
# ======================
def fetch_news(token: str, cid: Optional[str] = None) -> List[Dict]:
    """
    Some subscriptions expose a news feed. We’ll try a few common endpoints:
      1) /v2/news/?sport=cricket
      2) /v2/competitions/{cid}/news
    If not permitted, we gracefully show empty.
    """
    candidates = []
    if cid:
        candidates.append((f"{BASE}/competitions/{cid}/news", {"token": token, "per_page": 30}))
    candidates.append((f"{BASE}/news/", {"token": token, "sport": "cricket", "per_page": 30}))

    for url, params in candidates:
        try:
            r = requests.get(url, params=params, timeout=20)
            if r.ok:
                j = r.json()
                if j.get("status") == "ok":
                    items = j.get("response", {}).get("items", []) or j.get("response", []) or []
                    # Normalize minimal fields for display
                    out = []
                    for it in items:
                        out.append({
                            "title": it.get("title") or it.get("headline") or "News",
                            "published": it.get("published") or it.get("pubdate") or it.get("date") or "",
                            "link": it.get("url") or it.get("link") or "",
                            "summary": it.get("summary") or it.get("description") or "",
                            "source": (it.get("source") or {}).get("name") if isinstance(it.get("source"), dict) else it.get("source"),
                        })
                    if out:
                        return out
        except Exception:
            pass
    return []

# ======================
# NEWS API ROUTE
# ======================
@app.route("/api/news")
def api_news():
    try:
        cache_key = f"news_{request.args.get('cid') or 'global'}"
        cached = cache_get(cache_key)
        if cached is not None:
            return jsonify({"news": cached})
        try:
            token = get_token()
        except BaseException as e:  # catch SystemExit too
            return jsonify({"news": [], "error": "auth_error", "detail": str(e)}), 200
        cid = request.args.get("cid") or None
        items = fetch_news(token, cid)
        cache_set(cache_key, items, ttl=120)
        return jsonify({"news": items})
    except BaseException as e:
        return jsonify({"news": [], "error": "upstream_error", "detail": str(e)}), 200

# ======================
# ROUTES
# ======================
def line(m: Dict) -> str:
    return f"{m.get('status_str')} - {m.get('title')} - {m.get('date_start')}"

@app.route("/")
def index():
    return render_template("index1.html")

@app.route("/match/<mid>")
def match_detail(mid: str):
    # Build Playing XI (squads) URL and general News URLs for this match page
    squads_url = None
    news_urls = {}
    try:
        token = get_token()
        squads_url = build_squads_url(mid, token)
        # No competition context here; provide general news URLs
        news_urls = build_news_urls(token, cid=None, per_page=30)
    except BaseException:
        pass
    return render_template("dashboard.html", squads_url=squads_url, news_urls=news_urls, mid=mid)

 

@app.route("/competition/<cid>/standings")
def standings(cid: str):
    return render_template("index1.html")

@app.route("/news")
def news():
    # Provide News URLs (competition-specific if cid is supplied, otherwise general)
    cid = request.args.get("cid") or None
    news_urls = {}
    try:
        token = get_token()
        news_urls = build_news_urls(token, cid=cid, per_page=30)
    except BaseException:
        pass
    return render_template("index1.html", news_urls=news_urls, cid=cid)

@app.route("/player/<player_id>")
def player_profile(player_id: str):
    """Fetch and display detailed player profile information."""
    token = get_token()
    player_data = {}
    
    try:
        # Build multiple player profile URLs
        player_urls = {
            "profile": f"{BASE.rstrip('/')}/players/{player_id}?token={token}",
            "stats": f"{BASE.rstrip('/')}/players/{player_id}/stats?token={token}",
            "career": f"{BASE.rstrip('/')}/players/{player_id}/career?token={token}",
            "recent": f"{BASE.rstrip('/')}/players/{player_id}/recent?token={token}"
        }
        
        # Fetch data from multiple endpoints
        for endpoint, url in player_urls.items():
            try:
                response = _session.get(url, timeout=20)
                if response.ok:
                    data = response.json()
                    if data.get("status") == "ok":
                        response_data = data.get("response", {})
                        if response_data:
                            player_data[endpoint] = response_data
                            print(f"Fetched {endpoint} data for player {player_id}")
            except Exception as e:
                print(f"Error fetching {endpoint} data: {e}")
        
        # Merge all data into a single player_data object
        merged_data = {}
        for endpoint_data in player_data.values():
            if isinstance(endpoint_data, dict):
                merged_data.update(endpoint_data)
        
        # Add specific endpoint data as nested objects
        if "profile" in player_data:
            merged_data["profile_details"] = player_data["profile"]
        if "stats" in player_data:
            merged_data["detailed_stats"] = player_data["stats"]
        if "career" in player_data:
            merged_data["career_stats"] = player_data["career"]
        if "recent" in player_data:
            merged_data["recent_performance"] = player_data["recent"]
        
        player_data = merged_data
        
        print(f"Final player data keys: {list(player_data.keys())}")
    
    except Exception as e:
        print(f"Error fetching player profile: {e}")
    
    return render_template("dashboard.html", 
                         player_data=player_data, 
                         player_id=player_id,
                         show_player_profile=True)

@app.route("/api/player/<player_id>")
def api_player_profile(player_id: str):
    """API endpoint to fetch player profile data for AJAX requests."""
    token = get_token()
    player_data = {}
    
    try:
        # Build multiple player profile URLs
        player_urls = {
            "profile": f"{BASE.rstrip('/')}/players/{player_id}?token={token}",
            "stats": f"{BASE.rstrip('/')}/players/{player_id}/stats?token={token}",
            "career": f"{BASE.rstrip('/')}/players/{player_id}/career?token={token}",
            "recent": f"{BASE.rstrip('/')}/players/{player_id}/recent?token={token}"
        }
        
        # Fetch data from multiple endpoints
        for endpoint, url in player_urls.items():
            try:
                response = _session.get(url, timeout=20)
                if response.ok:
                    data = response.json()
                    if data.get("status") == "ok":
                        response_data = data.get("response", {})
                        if response_data:
                            player_data[endpoint] = response_data
                            print(f"Fetched {endpoint} data for player {player_id}")
            except Exception as e:
                print(f"Error fetching {endpoint} data: {e}")
        
        # Merge all data into a single player_data object
        merged_data = {}
        for endpoint_data in player_data.values():
            if isinstance(endpoint_data, dict):
                merged_data.update(endpoint_data)
        
        # Add specific endpoint data as nested objects
        if "profile" in player_data:
            merged_data["profile_details"] = player_data["profile"]
        if "stats" in player_data:
            merged_data["detailed_stats"] = player_data["stats"]
        if "career" in player_data:
            merged_data["career_stats"] = player_data["career"]
        if "recent" in player_data:
            merged_data["recent_performance"] = player_data["recent"]
        
        player_data = merged_data
        
    except Exception as e:
        print(f"Error fetching player profile: {e}")
    
    return jsonify({"player_data": player_data})

@app.route("/api/theme", methods=["GET", "POST"])
def theme_preference():
    """Handle theme preference storage and retrieval."""
    if request.method == "POST":
        theme = request.json.get("theme", "dark")
        # Store theme preference in session or database
        session["theme"] = theme
        return jsonify({"status": "success", "theme": theme})
    else:
        # Get current theme preference
        theme = session.get("theme", "dark")
        return jsonify({"theme": theme})

# ======================
# CONSOLE SAMPLE (kept)
# ======================
def print_sample():
    token = get_token()
    today = date.today().isoformat()
    ystart = f"{date.today().year}-01-01"
    yend   = f"{date.today().year}-12-31"

    upcoming = fetch_matches(token, status=1, date_from=today, date_to=yend)
    previous = fetch_matches(token, status=2, date_from=ystart, date_to=today)

    print(f"\n=== UPCOMING (from today) ({len(upcoming)}) ===")
    for m in upcoming[:2]:
        mid, cid = get_mid(m), get_cid(m)
        urls = build_match_urls(mid, token, cid)
        print(line(m))
        print("Scorecard URL:", urls["scorecard"])

    print(f"\n=== PREVIOUS / RESULT (this year) ({len(previous)}) ===")
    for m in previous[:3]:
        mid, cid = get_mid(m), get_cid(m)
        urls = build_match_urls(mid, token, cid)
        print(line(m))
        print("Scorecard URL:", urls["scorecard"])

# ======================
# HELPER FUNCTIONS
# ======================

def normalize_list(items: List[Dict]) -> List[Dict]:
    """Slim match list for cards (names, time, comp, venue, ids)."""
    out, seen = [], set()
    for m in items or []:
        mid = str(m.get("match_id") or m.get("mid") or m.get("id") or "")
        if not mid or mid in seen: 
            continue
        seen.add(mid)
        out.append({
            "match_id": mid,
            "title": m.get("title") or "",
            "status": m.get("status") or m.get("status_str"),
            "status_str": m.get("status_str") or "",
            "status_note": m.get("status_note") or m.get("note") or "",
            "date_start": m.get("date_start") or "",
            "teama": (m.get("teama") or {}),
            "teamb": (m.get("teamb") or {}),
            "competition": (m.get("competition") or {}),
            "venue": (m.get("venue") or {}),
        })
    return out

# ======================
# JSON API (shaped for your UI)
# ======================
@app.route("/api/live-matches")
def api_live_matches():
    try:
        cache_key = "live_matches"
        if request.args.get("force") not in ("1","true","yes"):
            cached = cache_get(cache_key)
            if cached is not None:
                return jsonify({"matches": cached})
        token = get_token()
        today = date.today().isoformat()
        items = fetch_matches(token, status=3, date_from=today, date_to=today)
        data = normalize_list(items)
        if data:
            cache_set(cache_key, data, ttl=7)  # short TTL for live
        return jsonify({"matches": data})
    except BaseException as e:
        return jsonify({"matches": [], "error": "upstream_error", "detail": str(e)}), 200

@app.route("/api/upcoming-matches")
def api_upcoming_matches():
    try:
        cache_key = "upcoming_matches"
        if request.args.get("force") not in ("1","true","yes") and request.args.get("grouped") not in ("1","true","yes"):
            cached = cache_get(cache_key)
            if cached is not None:
                return jsonify({"matches": cached})
        token = get_token()
        today = date.today().isoformat()
        yend   = f"{date.today().year}-12-31"
        items = fetch_matches(token, status=1, date_from=today, date_to=yend, pre_squad=True)
        if request.args.get("grouped") in ("1","true","yes"):
            by = (request.args.get("group_by") or "date").lower()
            groups_map = {}
            for m in normalize_list(items):
                if by == "series" or by == "competition":
                    key = (m.get("competition") or {}).get("title") or "Series"
                else:
                    key = (m.get("date_start") or "").split("T")[0] or "Date"
                groups_map.setdefault(key, []).append(m)
            groups = [{"series": k, "matches": v} for k, v in sorted(groups_map.items())]
            return jsonify({"groups": groups})
        flat = normalize_list(items)
        if not flat:
            items2 = fetch_matches(token, status=1)
            flat = normalize_list(items2)
        if flat:
            cache_set(cache_key, flat, ttl=30)
        return jsonify({"matches": flat})
    except BaseException as e:
        return jsonify({"matches": [], "groups": [], "error": "upstream_error", "detail": str(e)}), 200

@app.route("/api/recent-matches")
def api_recent_matches():
    try:
        cache_key = "recent_matches"
        if request.args.get("force") not in ("1","true","yes"):
            cached = cache_get(cache_key)
            if cached is not None:
                return jsonify({"matches": cached})
        token = get_token()
        today = date.today().isoformat()
        ystart = f"{date.today().year}-01-01"
        # Attempt 1: YTD up to today
        data = normalize_list(fetch_matches(token, status=2, date_from=ystart, date_to=today))
        if not data:
            # Attempt 2: Include tomorrow as date_to to capture late results
            tomorrow = (date.today() + timedelta(days=1)).isoformat()
            data = normalize_list(fetch_matches(token, status=2, date_to=tomorrow))
        if not data:
            # Attempt 3: No date filters
            data = normalize_list(fetch_matches(token, status=2))
        if data:
            cache_set(cache_key, data, ttl=60)
        return jsonify({"matches": data})
    except BaseException as e:
        return jsonify({"matches": [], "error": "upstream_error", "detail": str(e)}), 200

# Alias for previous matches for frontend clarity
@app.route("/api/previous-matches")
def api_previous_matches():
    try:
        cache_key = "recent_matches"
        if request.args.get("force") not in ("1","true","yes"):
            cached = cache_get(cache_key)
            if cached is not None:
                return jsonify({"matches": cached})
        token = get_token()
        today = date.today().isoformat()
        ystart = f"{date.today().year}-01-01"
        # Attempt 1: YTD up to today
        data = normalize_list(fetch_matches(token, status=2, date_from=ystart, date_to=today))
        if not data:
            # Attempt 2: Include tomorrow to capture late-logged results
            tomorrow = (date.today() + timedelta(days=1)).isoformat()
            data = normalize_list(fetch_matches(token, status=2, date_to=tomorrow))
        if not data:
            # Attempt 3: No date filters
            data = normalize_list(fetch_matches(token, status=2))
        if data:
            cache_set(cache_key, data, ttl=60)
        return jsonify({"matches": data})
    except BaseException as e:
        return jsonify({"matches": [], "error": "upstream_error", "detail": str(e)}), 200

@app.route("/api/tournaments")
def api_tournaments():
    """
    Returns aggregated tournaments with counts and extra details:
      - counts: live/upcoming/previous
      - abbr, title, logo (from competition)
      - years: unique years observed (from match date_start or comp season)
      - season: pretty string like "2025" or "2024–2025"
      - formats: list like ["T20","ODI","Test"]
    """
    try:
        cache_key = "tournaments_cache"
        if request.args.get("force") not in ("1","true","yes"):
            cached = cache_get(cache_key)
            if cached is not None:
                return jsonify(cached)

        token = get_token()
        today = date.today().isoformat()
        ystart = f"{date.today().year}-01-01"
        yend   = f"{date.today().year}-12-31"

        live = fetch_matches(token, status=3, date_from=today, date_to=today)
        upcoming = fetch_matches(token, status=1, date_from=today, date_to=yend)
        previous = fetch_matches(token, status=2, date_from=ystart, date_to=today)

        n_live = normalize_list(live)
        n_up   = normalize_list(upcoming)
        n_prev = normalize_list(previous)

        comps = {}

        def infer_format_str(m, comp_title=""):
            t = ((m.get("format_str") or m.get("format") or "") + " " + (comp_title or "")).lower()
            if "t20" in t: return "T20"
            if "odi" in t or "one day" in t: return "ODI"
            if "test" in t: return "Test"
            # fallback by overs if scores exist
            try:
                tA = (m.get("teama") or {})
                tB = (m.get("teamb") or {})
                sA = tA.get("scores_full") or tA.get("scores") or ""
                sB = tB.get("scores_full") or tB.get("scores") or ""
                import re as _re
                def ov(s):
                    mm = _re.search(r"\(([^)]+)\)", s or "")
                    if not mm: return None
                    mm2 = _re.search(r"(\d+(?:\.\d+)?)", mm.group(1))
                    return float(mm2.group(1)) if mm2 else None
                ovA, ovB = ov(sA), ov(sB)
                ovv = max([v for v in [ovA, ovB] if v is not None], default=None)
                if ovv is not None:
                    if ovv <= 20.1: return "T20"
                    if ovv <= 50.1: return "ODI"
                    return "Test"
            except Exception:
                pass
            return ""

        def add_counts(lst, bucket):
            for m in lst:
                comp = m.get("competition") or {}
                cid = str(comp.get("cid") or "")
                if not cid:
                    continue
                title = comp.get("title") or "Series"
                logo  = comp.get("logo_url") or comp.get("thumb_url") or ""
                abbr  = comp.get("abbr") or comp.get("short_name") or ""
                # year from match date or comp season
                ds = (m.get("date_start") or "")[:10]
                yr = None
                if ds and len(ds) >= 4 and ds[:4].isdigit():
                    yr = int(ds[:4])
                elif (comp.get("season") or "").isdigit():
                    yr = int(comp["season"])

                item = comps.setdefault(cid, {
                    "cid": cid,
                    "title": title,
                    "abbr": abbr,
                    "logo": logo,
                    "counts": {"live":0,"upcoming":0,"previous":0},
                    "years": set(),
                    "formats": set(),
                })
                item["counts"][bucket] = item["counts"].get(bucket,0) + 1
                if yr: item["years"].add(yr)
                f = infer_format_str(m, title)
                if f: item["formats"].add(f)

        add_counts(n_live, "live")
        add_counts(n_up, "upcoming")
        add_counts(n_prev, "previous")

        # finalize
        tournaments = []
        for cid, v in comps.items():
            yrs = sorted(list(v.get("years") or []))
            if yrs:
                season = f"{yrs[0]}" if len(yrs) == 1 else f"{yrs[0]}–{yrs[-1]}"
            else:
                season = ""
            tournaments.append({
                "cid": cid,
                "title": v.get("title"),
                "abbr": v.get("abbr") or "",
                "logo": v.get("logo") or "",
                "counts": v.get("counts") or {"live":0,"upcoming":0,"previous":0},
                "years": yrs,
                "season": season,
                "formats": sorted(list(v.get("formats") or [])),
            })

        tournaments.sort(key=lambda x: (x["counts"]["live"], x["counts"]["upcoming"], x["counts"]["previous"], x["title"]), reverse=True)

        out = {"tournaments": tournaments}
        cache_set(cache_key, out, ttl=60)
        return jsonify(out)
    except Exception as e:
        return jsonify({"tournaments": [], "error": "upstream_error", "detail": str(e)}), 200

@app.route("/api/tournament/<cid>")
def api_tournament_detail(cid):
    """
    Returns tournament header + fixtures (live/upcoming/previous) for a competition.
    Uses broad fallbacks so older series still return data.
    """
    cid = str(cid).strip()
    if not cid:
        return jsonify({"error": "cid required"}), 400

    cache_key = f"tournament:{cid}"
    cached = cache_get(cache_key)
    if cached:
        return jsonify(cached)

    token = get_token()
    comp = fetch_competition_info(token, cid)

    def _norm(items):
        out = []
        for m in items or []:
            try:
                compo = m.get("competition") or {}
                if str(compo.get("cid") or "") != cid:
                    continue
                out.append({
                    "mid": str(m.get("match_id") or m.get("mid") or m.get("id") or ""),
                    "title": m.get("title") or "",
                    "subtitle": m.get("subtitle") or "",
                    "status": m.get("status") or m.get("status_str") or "",
                    "venue": (m.get("venue") or {}).get("name") or "",
                    "datestart": m.get("date_start") or m.get("datestart") or m.get("date") or "",
                    "teams": {
                        "a": (m.get("teama") or {}).get("name") or "",
                        "b": (m.get("teamb") or {}).get("name") or "",
                    },
                    "scores": {
                        "a": (m.get("teama") or {}).get("scores_full") or (m.get("teama") or {}).get("scores") or "",
                        "b": (m.get("teamb") or {}).get("scores_full") or (m.get("teamb") or {}).get("scores") or "",
                    },
                })
            except Exception:
                pass
        return out

    # primary windows (this year)
    today  = date.today().isoformat()
    ystart = f"{date.today().year}-01-01"
    yend   = f"{date.today().year}-12-31"

    try:
        live     = _norm(fetch_matches(token, status=3, date_from=today,  date_to=today))
        upcoming = _norm(fetch_matches(token, status=1, date_from=today,  date_to=yend))
        previous = _norm(fetch_matches(token, status=2, date_from=ystart, date_to=today))
    except Exception as e:
        _log("primary fetch error: %s", e)
        live = upcoming = previous = []

    # broad fallbacks if nothing found for this CID
    if not any((live, upcoming, previous)):
        _log("fallback: broad fetch for cid=%s", cid)
        try:
            live     = _norm(fetch_matches(token, status=3))
            upcoming = _norm(fetch_matches(token, status=1))
            previous = _norm(fetch_matches(token, status=2))
        except Exception as e:
            _log("fallback fetch error: %s", e)

    # final payload
    out = {
        "ok": True,
        "competition": comp,
        "counts": {
            "live": len(live),
            "upcoming": len(upcoming),
            "previous": len(previous),
        },
        "fixtures": {
            "live":     sorted(live,     key=lambda x: x.get("datestart") or ""),
            "upcoming": sorted(upcoming, key=lambda x: x.get("datestart") or ""),
            "previous": sorted(previous, key=lambda x: x.get("datestart") or "", reverse=True),
        }
    }
    cache_set(cache_key, out, ttl=60)
    return jsonify(out)

# Minimal list endpoint used by dashboard fallback logic
@app.route("/api/live")
def api_live_list_raw():
    try:
        token = get_token()
        today = date.today().isoformat()
        items = fetch_matches(token, status=3, date_from=today, date_to=today)
        data = normalize_list(items)
        return jsonify(data)
    except BaseException:
        return jsonify([])

# ======================
# JSON proxy endpoints (safe for frontend)
# ======================
@app.route("/api/match/<mid>/scorecard")
def api_match_scorecard(mid: str):
    try:
        token = get_token()
        r = requests.get(f"{BASE}/matches/{mid}/scorecard", params={"token": token}, timeout=25)
        return jsonify(r.json())
    except BaseException as e:
        return jsonify({"status": "error", "detail": str(e)}), 200

@app.route("/api/match/<mid>/squads")
def api_match_squads(mid: str):
    try:
        token = get_token()
        r = requests.get(f"{BASE}/matches/{mid}/squads", params={"token": token}, timeout=25)
        return jsonify(r.json())
    except BaseException as e:
        return jsonify({"status": "error", "detail": str(e)}), 200

@app.route("/api/match/<mid>/commentary")
def api_match_commentary(mid: str):
    try:
        token = get_token()
        r = requests.get(f"{BASE}/matches/{mid}/commentary", params={"token": token}, timeout=25)
        return jsonify(r.json())
    except BaseException as e:
        return jsonify({"status": "error", "detail": str(e)}), 200

@app.route("/api/player/<player_id>")
def api_player_details(player_id: str):
    try:
        token = get_token()
        r = requests.get(f"{BASE}/players/{player_id}", params={"token": token}, timeout=25)
        return jsonify(r.json())
    except BaseException as e:
        return jsonify({"status": "error", "detail": str(e)}), 200

# ======================
# Curated previous-match details (scorecard + playing XI)
# ======================
@app.route("/api/previous/<mid>")
def api_previous_match(mid: str):
    try:
        token = get_token()
        urls = build_previous_match_urls(mid, token)

        # Try multiple endpoints to build a comprehensive, dashboard-friendly payload
        endpoints = {
            "scorecard": urls.get("scorecard", ""),
            "squads": urls.get("squads", ""),
            "commentary": urls.get("commentary", ""),
            "fantasy_summary": urls.get("fantasy_summary", ""),
        }

        responses: Dict[str, Dict] = {}
        for key, url in endpoints.items():
            if not url:
                continue
            try:
                r = requests.get(url, timeout=20)
                if r.ok:
                    j = r.json()
                    if j.get("status") == "ok":
                        responses[key] = j.get("response") or {}
            except Exception as e:
                print(f"Error fetching {key}: {e}")
                continue

        sc_resp = responses.get("scorecard") or {}
        # Fallback to live snapshot if scorecard missing
        if not sc_resp and urls.get("live_snapshot"):
            try:
                live = requests.get(urls.get("live_snapshot", ""), timeout=20)
                if live.ok:
                    lj = live.json()
                    if lj.get("status") == "ok":
                        sc_resp = lj.get("response") or {}
            except Exception as e:
                print(f"Live endpoint fallback failed: {e}")

        squads_data = responses.get("squads") or {}
        commentary_resp = responses.get("commentary") or {}
        fantasy_resp = responses.get("fantasy_summary") or {}

        # Extract basics
        title = sc_resp.get("title") or f"Match {mid}"
        status_str = sc_resp.get("status_str") or "Result"
        status_note = sc_resp.get("status_note") or ""
        result = sc_resp.get("result") or ""
        date_start = sc_resp.get("date_start") or ""
        teama = sc_resp.get("teama") or {}
        teamb = sc_resp.get("teamb") or {}
        venue = sc_resp.get("venue") or {}
        competition = sc_resp.get("competition") or {}
        innings = sc_resp.get("innings") or []
        mom_name = (sc_resp.get("man_of_the_match") or {}).get("name") or ""

        # Display scores
        teama_score = teama.get("scores_full") or teama.get("scores") or ""
        teamb_score = teamb.get("scores_full") or teamb.get("scores") or ""

        # Commentary list
        commentary = []
        try:
            rows = commentary_resp.get("commentary") or commentary_resp.get("items") or []
            for r in rows[:120]:
                if isinstance(r, dict):
                    text = r.get("text") or r.get("comment") or ""
                    over = r.get("over") or r.get("o") or ""
                    if text:
                        commentary.append({"text": text, "over": over})
                else:
                    commentary.append({"text": str(r), "over": ""})
        except Exception:
            pass

        # Fantasy players top 8
        fantasy_top = []
        try:
            players = fantasy_resp.get("players") or []
            for p in players[:8]:
                if not isinstance(p, dict):
                    continue
                name = p.get("name") or p.get("player_name") or ""
                pts = p.get("points") or p.get("fantasy_points") or 0
                if name:
                    fantasy_top.append({"name": name, "points": pts})
        except Exception:
            pass

        # Format simple venue string for UI convenience
        venue_str = ""
        try:
            if isinstance(venue, dict):
                parts = []
                if venue.get("name"): parts.append(str(venue.get("name")))
                city = venue.get("city") or venue.get("location")
                if city: parts.append(str(city))
                venue_str = ", ".join(parts)
        except Exception:
            venue_str = ""

        # Derive UI date/time similar to match-details
        disp_date, disp_time = "", ""
        try:
            ds = str(date_start or "").replace("T", " ").split("+")[0].strip()
            if ds:
                dt = datetime.strptime(ds, "%Y-%m-%d %H:%M:%S")
                disp_date = dt.strftime("%d %b %Y")
                disp_time = dt.strftime("%I:%M %p").lstrip("0")
        except Exception:
            pass

        # Friendly series title
        series_title = ""
        try:
            series_title = (competition.get("title") if isinstance(competition, dict) else "") or ""
        except Exception:
            series_title = ""

        payload = {
            "match_id": mid,
            "title": title,
            "status": status_str,
            "status_str": status_str,
            "status_note": status_note,
            "result": result,
            "date_start": date_start,
            "date": disp_date,
            "time": disp_time,
            "teama": teama,
            "teamb": teamb,
            "teama_display_score": teama_score,
            "teamb_display_score": teamb_score,
            "venue": venue_str or venue,
            "competition": competition,
            "series": series_title,
            "innings": innings,
            "scorecard": innings,
            "scorecard_raw": sc_resp or {},
            "man_of_the_match": mom_name,
            "live_data": {
                "batters": [],
                "bowlers": [],
                "recent_balls": [],
                "first_batting_score": teama_score,
                "second_batting_score": teamb_score
            },
            "commentary": commentary,
            "highlights": [],
            "fantasy_top": fantasy_top,
            "squads": squads_data,
            "display": {
                "team1_name": teama.get("name") or "",
                "team2_name": teamb.get("name") or "",
                "team1_score": teama_score,
                "team2_score": teamb_score,
                "team1_logo": teama.get("logo_url") or teama.get("thumb_url") or "",
                "team2_logo": teamb.get("logo_url") or teamb.get("thumb_url") or "",
            },
        }

        return jsonify(payload)
    except BaseException as e:
        return jsonify({"error": "upstream_error", "detail": str(e)}), 200

# ----------------------
# JSON NEWS (attached to active app instance)
# ----------------------
@app.route("/api/news-json")
def api_news_json():
    try:
        cache_key = f"news_{request.args.get('cid') or 'global'}"
        cached = cache_get(cache_key)
        if cached is not None:
            return jsonify({"news": cached})
        token = get_token()
        cid = request.args.get("cid") or None
        items = fetch_news(token, cid)
        cache_set(cache_key, items, ttl=120)
        return jsonify({"news": items})
    except Exception as e:
        return jsonify({"news": [], "error": "upstream_error", "detail": str(e)}), 200

# Simple API request logging for debugging data flow
@app.after_request
def after_request(response):
    try:
        if request.path.startswith('/api/'):
            app.logger.info(f"{request.method} {request.path} - {response.status_code}")
    except Exception:
        pass
    return response

@app.route("/api/match-details")
def api_match_details():
    """Single endpoint your dashboard uses to build the full view."""
    mid = (request.args.get("match_id") or "").strip()
    source = (request.args.get("source") or "").strip().lower()
    if not mid:
        return jsonify({"error": "match_id is required"}), 400

    # If explicitly coming from previous matches, try dedicated endpoint first
    if source == "previous":
        try:
            prev_resp = api_previous_match(mid)
            if hasattr(prev_resp, 'get_json'):
                prev_data = prev_resp.get_json() or {}
                if prev_data and not prev_data.get("error"):
                    prev_data["source"] = "previous"
                    return jsonify(prev_data)
        except Exception as e:
            print(f"Previous match endpoint failed: {e}")

    # Ensure safe defaults to avoid referencing undefined names when upstream fails
    scorecard = []
    live = {}
    try:
        token = get_token()
    except BaseException as e:
        return jsonify({"error": "auth_error", "detail": str(e)}), 200
    urls = build_match_urls(mid, token)

    title = f"Match {mid}"
    status_str = "—"
    date_start = None
    cid = ""
    teama = {}
    teamb = {}
    venue = {}

    # primary: scorecard (gives teams, venue, competition, innings list)
    comp = {}
    scorecard_raw = {}
    try:
        sc = _session.get(urls["scorecard"], timeout=25)
        if sc.status_code in (401, 403):
            # refresh token once and retry
            _token_cache["exp"] = 0.0
            token = get_token()
            urls = build_match_urls(mid, token)
            sc = _session.get(urls["scorecard"], timeout=25)
        if sc.ok:
            j = sc.json()
            if j.get("status") == "ok":
                resp = j.get("response", {}) or {}
                title = resp.get("title") or title
                status_str = resp.get("status_str") or status_str
                date_start = resp.get("date_start") or date_start
                teama = resp.get("teama") or {}
                teamb = resp.get("teamb") or {}
                venue = resp.get("venue") or {}
                comp = resp.get("competition") or {}
                cid = str(comp.get("cid") or "")
                scorecard = resp.get("innings") or resp.get("scorecard") or []
                scorecard_raw = resp
                # Prefill simple scores from scorecard teams when live feed is sparse
                try:
                    if isinstance(live, dict) and not live.get("live_score"):
                        t1s = (teama.get("scores_full") or teama.get("scores") or "").strip()
                        t2s = (teamb.get("scores_full") or teamb.get("scores") or "").strip()
                        if t1s and not t2s:
                            live.update({"live_score": {"team_a": {"scores": t1s}, "team_b": {}}})
                        elif t2s and not t1s:
                            live.update({"live_score": {"team_a": {}, "team_b": {"scores": t2s}}})
                        elif t1s or t2s:
                            live.update({"live_score": {"team_a": {"scores": t1s}, "team_b": {"scores": t2s}}})
                except Exception:
                    pass
        # do not abort on failure; continue to use live/squads fallbacks
    except Exception:
        pass

    # optional: live & squads (don’t fail page if not present)
    try:
        lr = _session.get(urls["live"], timeout=20)
        if lr.ok:
            lj = lr.json()
            if lj.get("status") == "ok":
                live = lj.get("response") or {}
                # Backfill core fields from live if scorecard failed
                try:
                    if not teama and isinstance(live, dict):
                        teama = live.get("teama") or teama
                        teamb = live.get("teamb") or teamb
                        venue = live.get("venue") or venue
                        comp = live.get("competition") or comp
                        if isinstance(comp, dict) and not cid:
                            cid = str(comp.get("cid") or cid)
                        title = live.get("title") or title
                        status_str = live.get("status_str") or status_str
                        date_start = live.get("date_start") or date_start
                except Exception:
                    pass
    except Exception:
        pass

    squads = {}
    try:
        sr = _session.get(urls["squads"], timeout=20)
        if sr.ok:
            sj = sr.json()
            if sj.get("status") == "ok":
                squads = sj.get("response") or {}
                # Backfill teams/comp/title from squads if still missing
                try:
                    if not teama and isinstance(squads, dict):
                        teama = squads.get("teama") or squads.get("team1") or teama
                        teamb = squads.get("teamb") or squads.get("team2") or teamb
                    if not comp:
                        comp = squads.get("competition") or comp
                        if isinstance(comp, dict) and not cid:
                            cid = str(comp.get("cid") or cid)
                except Exception:
                    pass
    except Exception:
        pass

    # ---- Normalize live_data expected by dashboard ----
    live_data = {
        "first_batting_score": "",
        "second_batting_score": "",
        "crr": "",
        "rrr": "",
        "current_over": "",
        "target": "",
        "batters": [],
        "bowlers": [],
        "recent_balls": []
    }
    try:
        # Common live shapes
        ls = live.get("live_score") if isinstance(live, dict) else None
        if isinstance(ls, dict):
            ta = ls.get("team_a") or {}
            tb = ls.get("team_b") or {}
            if isinstance(ta, dict):
                live_data["first_batting_score"] = ta.get("scores") or ta.get("score") or ""
            if isinstance(tb, dict):
                live_data["second_batting_score"] = tb.get("scores") or tb.get("score") or ""
        live_data["crr"] = live.get("crr") or live.get("current_run_rate") or (ls.get("crr") if isinstance(ls, dict) else "") or ""
        live_data["rrr"] = live.get("rrr") or live.get("required_run_rate") or (ls.get("rrr") if isinstance(ls, dict) else "") or ""
        live_data["target"] = live.get("target") or ""
        live_data["current_over"] = live.get("current_over") or ""

        # Extract current batters
        bats = live.get("batters") or live.get("batsmen") or live.get("current_batsmen") or []
        if isinstance(bats, list) and bats:
            out_bats = []
            for b in bats[:2]:
                if not isinstance(b, dict):
                    continue
                out_bats.append({
                    "name": b.get("name") or b.get("batsman") or b.get("player_name") or "",
                    "runs": b.get("runs") or b.get("r") or 0,
                    "balls": b.get("balls") or b.get("b") or 0,
                    "fours": b.get("fours") or b.get("4s") or 0,
                    "sixes": b.get("sixes") or b.get("6s") or 0,
                })
            if out_bats:
                live_data["batters"] = out_bats

        # Extract current bowlers - enhanced field mapping
        bowls = live.get("bowlers") or live.get("current_bowlers") or []
        if isinstance(bowls, list) and bowls:
            out_bowls = []
            for bw in bowls[:6]:  # Show up to 6 bowlers instead of just 2
                if not isinstance(bw, dict):
                    continue
                # Enhanced field mapping for different API response formats
                name = (bw.get("name") or bw.get("bowler") or bw.get("player_name") or 
                       bw.get("player") or bw.get("bowler_name") or "")
                
                overs = (bw.get("overs") or bw.get("o") or bw.get("over") or 
                        bw.get("balls_bowled") or 0)
                
                wickets = (bw.get("wickets") or bw.get("w") or bw.get("wicket") or 
                          bw.get("wickets_taken") or 0)
                
                maidens = (bw.get("maidens") or bw.get("m") or bw.get("maiden") or 
                          bw.get("maiden_overs") or 0)
                
                runs_conceded = (bw.get("runs_conceded") or bw.get("r") or 
                               bw.get("runs") or bw.get("runs_given") or 0)
                
                # Additional bowling stats - enhanced field mapping
                dot_balls = (bw.get("dot_balls") or bw.get("dots") or bw.get("0s") or 
                           bw.get("dot_balls_conceded") or bw.get("zeroes") or 0)
                fours = (bw.get("fours") or bw.get("4s") or bw.get("fours_conceded") or 
                        bw.get("boundary_4s") or bw.get("fours_given") or 0)
                sixes = (bw.get("sixes") or bw.get("6s") or bw.get("sixes_conceded") or 
                        bw.get("boundary_6s") or bw.get("sixes_given") or 0)
                
                # Debug logging to see what data is available
                print(f"Bowler {name} - Available fields: {list(bw.keys())}")
                print(f"4s data: {bw.get('fours')}, {bw.get('4s')}, {bw.get('fours_conceded')}")
                print(f"6s data: {bw.get('sixes')}, {bw.get('6s')}, {bw.get('sixes_conceded')}")
                
                if name:  # Only add if we have a name
                    out_bowls.append({
                        "name": name,
                        "overs": overs,
                        "wickets": wickets,
                        "maidens": maidens,
                        "runs_conceded": runs_conceded,
                        "dot_balls": dot_balls,
                        "fours": fours,
                        "sixes": sixes,
                    })
            if out_bowls:
                live_data["bowlers"] = out_bowls

        # Recent balls
        recent = live.get("recent_balls") or live.get("recent") or []
        if isinstance(recent, list) and recent:
            out_rb = []
            for rb in recent[:12]:
                if isinstance(rb, dict):
                    out_rb.append({
                        "over": rb.get("over") or rb.get("o") or "",
                        "value": rb.get("value") or rb.get("r") or rb.get("event") or 0,
                        "text": rb.get("text") or rb.get("comment") or "",
                    })
                else:
                    out_rb.append({"over": "", "value": str(rb), "text": ""})
            if out_rb:
                live_data["recent_balls"] = out_rb
    except Exception:
        pass

    # Fallback: derive simple scores from first two innings if live missing
    try:
        if not live_data["first_batting_score"] and isinstance(scorecard, list) and len(scorecard) >= 1:
            inn = scorecard[0] or {}
            r = inn.get("r") or inn.get("runs")
            w = inn.get("w") or inn.get("wkts") or inn.get("wickets")
            o = inn.get("o") or inn.get("overs")
            if r is not None and w is not None:
                live_data["first_batting_score"] = f"{r}/{w}" + (f" ({o})" if o else "")
        if not live_data["second_batting_score"] and isinstance(scorecard, list) and len(scorecard) >= 2:
            inn2 = scorecard[1] or {}
            r2 = inn2.get("r") or inn2.get("runs")
            w2 = inn2.get("w") or inn2.get("wkts") or inn2.get("wickets")
            o2 = inn2.get("o") or inn2.get("overs")
            if r2 is not None and w2 is not None:
                live_data["second_batting_score"] = f"{r2}/{w2}" + (f" ({o2})" if o2 else "")

        # Also populate crr/current_over from current or latest innings equations
        current_inn = None
        if isinstance(scorecard, list) and scorecard:
            # 1) Prefer active innings (status==3)
            for inn in scorecard:
                if str(inn.get("status")) == "3":
                    current_inn = inn
                    break
            # 2) Else pick the latest completed innings (status==2) scanning from end
            if current_inn is None:
                for inn in reversed(scorecard):
                    if str(inn.get("status")) == "2":
                        current_inn = inn
                        break
            # 3) Else default to the last innings entry (most recent)
            if current_inn is None:
                current_inn = scorecard[-1]

        current_batting_team_key = ""
        if isinstance(current_inn, dict):
            eq = current_inn.get("equations") or {}
            if eq:
                live_data["crr"] = live_data["crr"] or eq.get("runrate") or ""
                live_data["current_over"] = live_data["current_over"] or eq.get("overs") or ""
                live_data["target"] = live_data["target"] or str(eq.get("target") or "")
            # Identify batting team from current innings name/short_name
            try:
                inn_name = (current_inn.get("name") or current_inn.get("short_name") or "").lower()
                t1_name = (teama.get("name") or "").lower()
                t1_abbr = (teama.get("short_name") or teama.get("abbr") or "").lower()
                t2_name = (teamb.get("name") or "").lower()
                t2_abbr = (teamb.get("short_name") or teamb.get("abbr") or "").lower()
                if inn_name:
                    if (t1_name and t1_name in inn_name) or (t1_abbr and t1_abbr in inn_name):
                        current_batting_team_key = "teama"
                    elif (t2_name and t2_name in inn_name) or (t2_abbr and t2_abbr in inn_name):
                        current_batting_team_key = "teamb"
            except Exception:
                pass
            # Batters
            if not live_data["batters"]:
                bats = current_inn.get("batsmen") or []
                if isinstance(bats, list) and bats:
                    out_bats = []
                    for b in bats:
                        if not isinstance(b, dict):
                            continue
                        # Prefer currently batting flags
                        out_bats.append({
                            "name": b.get("name") or "",
                            "runs": int(b.get("runs") or 0),
                            "balls": int(b.get("balls_faced") or b.get("balls") or 0),
                            "fours": int(b.get("fours") or 0),
                            "sixes": int(b.get("sixes") or 0),
                        })
                        if len(out_bats) >= 2:
                            break
                    if out_bats:
                        live_data["batters"] = out_bats
            # Bowlers - enhanced fallback logic
            if not live_data["bowlers"]:
                bowls = current_inn.get("bowlers") or []
                if isinstance(bowls, list) and bowls:
                    out_bowls = []
                    for bw in bowls[:6]:  # Show up to 6 bowlers
                        if not isinstance(bw, dict):
                            continue
                        
                        # Enhanced field mapping for scorecard data
                        name = (bw.get("name") or bw.get("bowler") or bw.get("player_name") or 
                               bw.get("player") or "")
                        
                        overs = bw.get("overs") or bw.get("o") or 0
                        wickets = int(bw.get("wickets") or bw.get("w") or 0)
                        maidens = int(bw.get("maidens") or bw.get("m") or 0)
                        runs_conceded = int(bw.get("runs_conceded") or bw.get("r") or 
                                          bw.get("runs") or 0)
                        
                        # Additional stats from scorecard - enhanced field mapping
                        dot_balls = int(bw.get("dot_balls") or bw.get("dots") or 
                                      bw.get("0s") or bw.get("dot_balls_conceded") or 
                                      bw.get("zeroes") or 0)
                        fours = int(bw.get("fours") or bw.get("4s") or 
                                  bw.get("fours_conceded") or bw.get("boundary_4s") or 
                                  bw.get("fours_given") or 0)
                        sixes = int(bw.get("sixes") or bw.get("6s") or 
                                  bw.get("sixes_conceded") or bw.get("boundary_6s") or 
                                  bw.get("sixes_given") or 0)
                        
                        # Debug logging for fallback data
                        print(f"Fallback Bowler {name} - Available fields: {list(bw.keys())}")
                        print(f"Fallback 4s data: {bw.get('fours')}, {bw.get('4s')}, {bw.get('fours_conceded')}")
                        print(f"Fallback 6s data: {bw.get('sixes')}, {bw.get('6s')}, {bw.get('sixes_conceded')}")
                        
                        if name:  # Only add if we have a name
                            out_bowls.append({
                                "name": name,
                                "overs": overs,
                                "wickets": wickets,
                                "maidens": maidens,
                                "runs_conceded": runs_conceded,
                                "dot_balls": dot_balls,
                                "fours": fours,
                                "sixes": sixes,
                            })
                    if out_bowls:
                        live_data["bowlers"] = out_bowls
    except Exception:
        pass

    # Derive display scores per team (handles multi-innings aggregate when API omits team-level scores)
    teama_display_score = (teama.get("scores_full") or teama.get("scores") or "").strip()
    teamb_display_score = (teamb.get("scores_full") or teamb.get("scores") or "").strip()
    try:
        if (not teama_display_score or not teamb_display_score) and isinstance(scorecard, list):
            t1_name = (teama.get("name") or "").lower()
            t1_abbr = (teama.get("short_name") or teama.get("abbr") or "").lower()
            t2_name = (teamb.get("name") or "").lower()
            t2_abbr = (teamb.get("short_name") or teamb.get("abbr") or "").lower()
            t1_parts = []
            t2_parts = []
            for inn in scorecard:
                try:
                    nm = (inn.get("name") or inn.get("short_name") or "").lower()
                    sc_full = (inn.get("scores_full") or inn.get("scores") or "").strip()
                    if not sc_full:
                        r = inn.get("r") or inn.get("runs")
                        w = inn.get("w") or inn.get("wkts") or inn.get("wickets")
                        o = inn.get("o") or inn.get("overs")
                        if r is not None and w is not None:
                            sc_full = f"{r}/{w}" + (f" ({o})" if o else "")
                    if not nm or not sc_full:
                        continue
                    if (t1_name and t1_name in nm) or (t1_abbr and t1_abbr in nm):
                        t1_parts.append(sc_full)
                    elif (t2_name and t2_name in nm) or (t2_abbr and t2_abbr in nm):
                        t2_parts.append(sc_full)
                except Exception:
                    continue
            if not teama_display_score and t1_parts:
                teama_display_score = " & ".join(t1_parts)
            if not teamb_display_score and t2_parts:
                teamb_display_score = " & ".join(t2_parts)
    except Exception:
        pass

    # Final backend safety-net for previous matches: if we still lack team names or scores,
    # refetch via the consolidated previous endpoint logic and merge minimal fields.
    try:
        need_team_info = not (teama.get("name") or teamb.get("name"))
        need_scores = not (teama_display_score or teamb_display_score)
        # Be more aggressive if source=previous
        if source == "previous" or need_team_info or need_scores:
            prev_urls = build_previous_match_urls(mid, token, cid or None)
            # scorecard
            sc2 = _session.get(prev_urls.get("scorecard", ""), timeout=20)
            if sc2.ok:
                pj = sc2.json()
                if pj.get("status") == "ok":
                    pr = pj.get("response") or {}
                    if need_team_info:
                        if not teama:
                            teama = pr.get("teama") or teama
                        if not teamb:
                            teamb = pr.get("teamb") or teamb
                        if not title:
                            title = pr.get("title") or title
                    if need_scores:
                        t1s = (teama.get("scores_full") or teama.get("scores") or "").strip() or (pr.get("teama") or {}).get("scores_full") or (pr.get("teama") or {}).get("scores")
                        t2s = (teamb.get("scores_full") or teamb.get("scores") or "").strip() or (pr.get("teamb") or {}).get("scores_full") or (pr.get("teamb") or {}).get("scores")
                        teama_display_score = teama_display_score or (t1s or "").strip()
                        teamb_display_score = teamb_display_score or (t2s or "").strip()
                    if not scorecard:
                        scorecard = pr.get("innings") or []
                    if not status_str:
                        status_str = pr.get("status_str") or status_str
                    if not scorecard_raw:
                        scorecard_raw = pr
    except Exception:
        pass

    # ---- Normalize squads to team1/team2 with squad/playing_xi keys ----
    def _map_team(obj):
        if not isinstance(obj, dict):
            return {"name": "", "abbr": "", "squad": [], "playing_xi": []}
        name = obj.get("name") or obj.get("team_name") or obj.get("title") or ""
        abbr = obj.get("short_name") or obj.get("abbr") or (name[:3].upper() if name else "")
        full = obj.get("squad") or obj.get("players") or obj.get("team_squad") or []
        xi = obj.get("playing_xi") or obj.get("playing11") or obj.get("playing") or []
        if not xi and isinstance(full, list):
            inferred = []
            for p in full:
                if not isinstance(p, dict):
                    continue
                flag = (
                    p.get("playing_xi") or p.get("playingXI") or p.get("playing_11") or p.get("playing11") or
                    p.get("is_playing") or p.get("isPlaying") or p.get("playing11_flag")
                )
                # normalize common numeric/string flags
                if isinstance(flag, str):
                    flag_norm = flag.strip().lower() in ("1", "true", "yes", "y")
                else:
                    flag_norm = bool(flag)
                status_txt = str(p.get("status") or p.get("category") or "").lower()
                if flag_norm or ("playing" in status_txt):
                    inferred.append(p)
            
            
            xi = inferred or []
            xi = inferred or []
        return {"name": name, "abbr": abbr, "squad": full, "playing_xi": xi}

    squads_norm = {"team1": {}, "team2": {}}
    try:
        # Common shapes from entity: teama/teamb or teams{"a","b"}
        t1 = squads.get("teama") or squads.get("team1") or (squads.get("teams", {}) if isinstance(squads.get("teams"), dict) else {}).get("a") or {}
        t2 = squads.get("teamb") or squads.get("team2") or (squads.get("teams", {}) if isinstance(squads.get("teams"), dict) else {}).get("b") or {}
        squads_norm["team1"] = _map_team(t1)
        squads_norm["team2"] = _map_team(t2)
    except Exception:
        pass

    series_title = ""
    try:
        series_title = (comp.get("title") if isinstance(comp, dict) else "") or ""
    except Exception:
        series_title = ""

    # Format venue string and date/time for frontend
    venue_str = ""
    try:
        if isinstance(venue, dict):
            parts = []
            if venue.get("name"): parts.append(str(venue.get("name")))
            # EntitySport uses location/city; support both
            city = venue.get("city") or venue.get("location")
            if city: parts.append(str(city))
            venue_str = ", ".join(parts)
    except Exception:
        venue_str = ""

    disp_date, disp_time = "", ""
    try:
        # date_start could be "YYYY-MM-DD HH:MM:SS" (UTC) or local; parse leniently
        ds = str(date_start or "").replace("T", " ").split("+")[0].strip()
        if ds:
            dt = datetime.strptime(ds, "%Y-%m-%d %H:%M:%S")
            disp_date = dt.strftime("%d %b %Y")
            disp_time = dt.strftime("%I:%M %p").lstrip("0")
    except Exception:
        pass

    # Commentary best-effort (append to payload)
    commentary = []
    try:
        cr = _session.get(urls.get("commentary", ""), timeout=20)
        if cr.ok:
            cj = cr.json()
            if cj.get("status") == "ok":
                rows = cj.get("response", {}).get("commentary", []) or cj.get("response", []) or []
                # Normalize to [{text, over}]
                for r in rows[:120]:
                    if isinstance(r, dict):
                        text = r.get("text") or r.get("comment") or ""
                        over = r.get("over") or r.get("o") or ""
                        if text:
                            commentary.append({"text": text, "over": over})
                    else:
                        commentary.append({"text": str(r), "over": ""})
    except Exception:
        pass

    # Fantasy summary (best-effort)
    fantasy_top = []
    try:
        fr = _session.get(urls.get("fantasy_summary", ""), timeout=20)
        if fr.ok:
            fj = fr.json()
            if fj.get("status") == "ok":
                items = (fj.get("response") or {}).get("players") or []
                for p in items[:8]:
                    if not isinstance(p, dict):
                        continue
                    name = p.get("name") or p.get("player_name") or ""
                    pts = p.get("points") or p.get("fantasy_points") or 0
                    if name:
                        fantasy_top.append({"name": name, "points": pts})
    except Exception:
        pass

    # Helpful meta for previous matches
    status_note = ""
    result_text = ""
    mom_name = ""
    try:
        status_note = scorecard_raw.get("status_note") or ""
        result_text = scorecard_raw.get("result") or ""
        mom = scorecard_raw.get("man_of_the_match") or {}
        mom_name = mom.get("name") or ""
    except Exception:
        pass

    payload = {
        "match_id": mid,
        "title": title,
        "status_str": status_str,
        "status": status_str,
        "status_note": status_note,
        "result": result_text,
        "date_start": date_start,
        "date": disp_date,
        "time": disp_time,
        "teama": teama,
        "teamb": teamb,
        "teama_display_score": teama_display_score,
        "teamb_display_score": teamb_display_score,
        "current_batting_team": current_batting_team_key,
        "venue": venue_str or venue,
        "series": series_title,
        "competition": {"cid": cid} if cid else {},
        "competition_full": comp or {},
        # UI expects scorecard; also provide innings for tolerance
        "scorecard": scorecard,
        "innings": scorecard,
        "scorecard_raw": scorecard_raw or {},
        "live": live,
        "live_data": live_data,
        "squads": squads_norm if (squads_norm.get("team1") or squads_norm.get("team2")) else squads,
        "squads_url": build_squads_url(mid, token),
        "news_urls": build_news_urls(token, cid=cid or None, per_page=30),
        "starting_eleven": extract_starting_eleven(squads_norm if (squads_norm.get("team1") or squads_norm.get("team2")) else {"team1": {}, "team2": {}}),
        "highlights": [],
        "commentary": commentary,
        "fantasy_top": fantasy_top,
        "man_of_the_match": mom_name,
        "urls": build_previous_match_urls(mid, token, cid or None),
    }

    # Add flat display fields to remove any front-end ambiguity for previous matches
    try:
        t1_name = (teama.get("name") if isinstance(teama, dict) else "") or (scorecard_raw.get("teama") or {}).get("name") or ""
        t2_name = (teamb.get("name") if isinstance(teamb, dict) else "") or (scorecard_raw.get("teamb") or {}).get("name") or ""
        t1_logo = (teama.get("logo_url") or teama.get("thumb_url") if isinstance(teama, dict) else "") or (scorecard_raw.get("teama") or {}).get("logo_url") or (scorecard_raw.get("teama") or {}).get("thumb_url") or ""
        t2_logo = (teamb.get("logo_url") or teamb.get("thumb_url") if isinstance(teamb, dict) else "") or (scorecard_raw.get("teamb") or {}).get("logo_url") or (scorecard_raw.get("teamb") or {}).get("thumb_url") or ""
        t1_score = teama_display_score or (scorecard_raw.get("teama") or {}).get("scores_full") or (scorecard_raw.get("teama") or {}).get("scores") or ""
        t2_score = teamb_display_score or (scorecard_raw.get("teamb") or {}).get("scores_full") or (scorecard_raw.get("teamb") or {}).get("scores") or ""
        payload["display"] = {
            "team1_name": t1_name,
            "team2_name": t2_name,
            "team1_score": t1_score,
            "team2_score": t2_score,
            "team1_logo": t1_logo,
            "team2_logo": t2_logo,
        }
    except Exception:
        pass
    return jsonify(payload)

# ======================
# ROUTES (UI pages)
# ======================
@app.route("/")
def home():
    return render_template("index1.html")

@app.route("/live")
def live_page():
    return render_template("scores.html", initial_section="live")

@app.route("/previous")
def previous_page():
    return render_template("scores.html", initial_section="previous")

@app.route("/upcoming")
def upcoming_page():
    return render_template("scores.html", initial_section="upcoming")

@app.route("/schedule")
def schedule_page():
    # unified: use the same Scores page, open the Upcoming tab (schedule = upcoming matches)
    return render_template("scores.html", initial_section="upcoming")

@app.route("/tournaments")
def tournaments_page():
    # unified: use the same Scores page, open the Tournaments tab
    return render_template("scores.html", initial_section="tournaments")

@app.route("/tournament/<cid>")
def tournament_detail_page(cid):
    """
    Render page + inject window.__TOURNAMENT__ for instant paint.
    """
    cid = str(cid).strip()
    payload = {}
    try:
        resp = api_tournament_detail(cid)
        payload = resp.get_json() if hasattr(resp, "get_json") else {}
    except Exception as e:
        _log("inject error: %s", e)
        payload = {"ok": False, "error": "Failed to load tournament"}

    return render_template("tournament_detail.html",
                           cid=cid,
                           tournament_json=json.dumps(payload or {}))


@app.route("/dashboard")
def dashboard():
    # Serve your dashboard; frontend JS will fetch details via /api/match-details
    return render_template("dashboard.html")

@app.route("/dashboard/previous")
def dashboard_previous():
    # Same dashboard design for previous matches with explicit context for previous
    print("DEBUG: /dashboard/previous route called")
    return render_template("dashboard.html", initial_section="previous")

@app.route("/dashboard/upcoming")
def dashboard_upcoming():
    # Same dashboard design for upcoming matches
    print("DEBUG: /dashboard/upcoming route called")
    return render_template("dashboard.html", initial_section="upcoming")


# (Optional) simple standings / news pages if you keep links around:
@app.route("/points")
def points():
    token = get_token()
    today = date.today().isoformat()
    ystart = f"{date.today().year}-01-01"
    yend   = f"{date.today().year}-12-31"
    upcoming = fetch_matches(token, status=1, date_from=today, date_to=yend)
    live_today = fetch_matches(token, status=3, date_from=today, date_to=today)
    previous = fetch_matches(token, status=2, date_from=ystart, date_to=today)
    comps = unique_competitions(upcoming, live_today, previous)
    
    return jsonify({"competitions": [{"cid": c, "title": t} for c, t in comps]})

# ======================
# DEV: quick probe
# ======================
@app.route("/api/_probe")
def api_probe():
    return jsonify({"ok": True})

@app.route("/api/search")
def api_search():
    """Search for teams, series, or matches"""
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({"results": [], "query": ""})
    
    token = get_token()
    results = []
    
    try:
        # Search in tournaments/competitions
        tournaments_resp = _session.get(f"{BASE}/competitions", params={"token": token, "per_page": 50})
        if tournaments_resp.ok:
            tournaments_data = tournaments_resp.json()
            if tournaments_data.get("status") == "ok":
                tournaments = tournaments_data.get("response", {}).get("items", [])
                for tournament in tournaments:
                    title = tournament.get("title", "")
                    if query.lower() in title.lower():
                        results.append({
                            "type": "tournament",
                            "id": tournament.get("cid"),
                            "title": title,
                            "url": f"/tournament/{tournament.get('cid')}"
                        })
        
        # Search in recent matches for team names
        matches_resp = _session.get(f"{BASE}/matches", params={"token": token, "per_page": 100})
        if matches_resp.ok:
            matches_data = matches_resp.json()
            if matches_data.get("status") == "ok":
                matches = matches_data.get("response", {}).get("items", [])
                for match in matches:
                    team_a = match.get("teama", {}).get("name", "")
                    team_b = match.get("teamb", {}).get("name", "")
                    match_title = match.get("title", "")
                    
                    if (query.lower() in team_a.lower() or 
                        query.lower() in team_b.lower() or 
                        query.lower() in match_title.lower()):
                        results.append({
                            "type": "match",
                            "id": match.get("match_id"),
                            "title": match_title,
                            "teams": f"{team_a} vs {team_b}",
                            "url": f"/dashboard?match_id={match.get('match_id')}"
                        })
    
    except Exception as e:
        print(f"Search error: {e}")
    
    response = jsonify({
        "results": results[:20],  # Limit to 20 results
        "query": query,
        "total": len(results)
    })
    
    # Add cache control headers to prevent stale search results
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    
    return response

@app.route('/favicon.ico')
def favicon():
    # Return a tiny 1x1 transparent PNG (200 OK) to avoid repeated 204s in logs
    png_1x1 = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
               b"\x00\x00\x00\nIDATx\x9cc``\x00\x00\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82")
    return Response(png_1x1, mimetype='image/png')

# ----------------------
# Server-Sent Events (SSE) for low-latency updates
# ----------------------
@app.route('/api/stream/live')
def sse_live():
    # Simple polling -> SSE bridge (no auth on stream; backend still calls auth)
    def event_stream():
        # Throttle frequency to avoid upstream overuse
        tick = 0
        while True:
            try:
                # recycle every ~10 seconds
                data = {}
                # Lightweight counts for header pills
                live = cache_get('live_matches')
                if live is None:
                    try:
                        token = get_token()
                        today = date.today().isoformat()
                        items = fetch_matches(token, status=3, date_from=today, date_to=today)
                        live = normalize_list(items)
                        cache_set('live_matches', live, ttl=7)
                    except Exception:
                        live = []

                upcoming = cache_get('upcoming_matches')
                if upcoming is None:
                    try:
                        token = get_token()
                        today = date.today().isoformat()
                        yend = f"{date.today().year}-12-31"
                        items = fetch_matches(token, status=1, date_from=today, date_to=yend, pre_squad=True)
                        upcoming = normalize_list(items)
                        if not upcoming:
                            items2 = fetch_matches(token, status=1)
                            upcoming = normalize_list(items2)
                        cache_set('upcoming_matches', upcoming, ttl=30)
                    except Exception:
                        upcoming = []

                recent = cache_get('recent_matches')
                if recent is None:
                    try:
                        token = get_token()
                        today = date.today().isoformat()
                        ystart = f"{date.today().year}-01-01"
                        items = fetch_matches(token, status=2, date_from=ystart, date_to=today)
                        recent = normalize_list(items)
                        if not recent:
                            items2 = fetch_matches(token, status=2)
                            recent = normalize_list(items2)
                        cache_set('recent_matches', recent, ttl=60)
                    except Exception:
                        recent = []
                data['counts'] = { 'live': len(live or []), 'upcoming': len(upcoming or []), 'previous': len(recent or []) }
                # Emit
                yield f"data: {json.dumps(data)}\n\n"
            except GeneratorExit:
                break
            except Exception:
                # keep-alive ping with minimal payload
                yield "data: {\"ping\":true}\n\n"
            time.sleep(10)

    return Response(event_stream(), mimetype='text/event-stream')

@app.route('/api/live-stream')
def api_live_stream():
    mid = (request.args.get('match_id') or '').strip()
    if not mid:
        return abort(400)
    def stream():
        while True:
            try:
                # Reuse existing logic through internal call
                with app.test_request_context(f"/api/match-details?match_id={mid}"):
                    resp = api_match_details()
                data = resp.get_json() if hasattr(resp, 'get_json') else {}
                recent = (((data or {}).get('live_data') or {}).get('recent_balls')) or []
                status = (data or {}).get('status') or (data or {}).get('status_str') or ''
                yield f"data: {json.dumps({'recent_balls': recent, 'status': status})}\n\n"
            except GeneratorExit:
                break
            except Exception:
                yield "data: {\"ping\":true}\n\n"
            time.sleep(3)
    return Response(stream(), mimetype='text/event-stream')

# ======================
# RUN
# ======================
if __name__ == "__main__":
    # Check if we're in production or development
    debug_mode = os.getenv("FLASK_DEBUG", "1") == "1"
    port = int(os.getenv("PORT", "5000"))
    app.run(debug=debug_mode, port=port, host="0.0.0.0")
