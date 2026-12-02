"""FZMovies API — FastAPI wrapper around a thefzmovies.com scraper.

Endpoints:
  GET /health
  GET /categories
  GET /movies?category=movie&page=1     -> listing metadata
  GET /movies/{slug}                    -> detail: synopsis, download links
  GET /search?q=...                     -> search listing pages

Auth: if FZ_API_KEY env var is set, all endpoints require header X-API-Key.
Cache: listings cached in-memory for FZ_CACHE_TTL seconds (default 900).
"""
import os, re, time, subprocess, json, html as htmllib
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Depends, Header
import uvicorn

BASE = "https://thefzmovies.com"
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
CATS = ["movie", "tv-series", "korean-series", "chinese", "thai", "sa-series", "nollywood"]
EXCLUDE = {"category", "feed", "wp-json", "comments", "page", "tag", "author"}
CACHE_TTL = int(os.environ.get("FZ_CACHE_TTL", "900"))
API_KEY = os.environ.get("FZ_API_KEY", "")

app = FastAPI(title="FZMovies API", version="0.1.0")

_cache: dict[str, tuple[float, object]] = {}

# ---------- scraper core ----------

def _fetch(url: str) -> str:
    for _ in range(3):
        r = subprocess.run(["curl", "-sk", "-m", "30", "-A", UA, url],
                           capture_output=True, text=True, timeout=45)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        time.sleep(1.5)
    return ""

def _get_cached(key: str, producer):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    val = producer()
    _cache[key] = (time.time(), val)
    return val

def _is_post(url: str) -> bool:
    m = re.match(rf"{re.escape(BASE)}/([a-z0-9-]+)/?$", url)
    return bool(m) and m.group(1) not in EXCLUDE

def _parse_listing(html: str) -> list[dict]:
    out = []
    for href, text in re.findall(r'<a href="(https://thefzmovies\.com/[^"]+)"[^>]*>(.*?)</a>', html, re.S):
        if not _is_post(href):
            continue
        title = htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))).strip()
        if len(title) >= 3:
            out.append({"slug": href.rstrip("/").split("/")[-1], "title": title, "url": href})
    seen, uniq = set(), []
    for i in out:
        if i["url"] not in seen:
            seen.add(i["url"]); uniq.append(i)
    return uniq

def scrape_category(category: str, page: int = 1) -> list[dict]:
    url = f"{BASE}/category/{category}/" + (f"page/{page}/" if page > 1 else "")
    html = _fetch(url)
    if not html:
        raise HTTPException(404, f"No page found for category={category} page={page}")
    return _parse_listing(html)

def scrape_search(query: str, page: int = 1) -> list[dict]:
    url = f"{BASE}/?s={query}&paged={page}"
    html = _fetch(url)
    return _parse_listing(html)

def scrape_detail(slug: str) -> dict:
    html = _fetch(f"{BASE}/{slug}/")
    if "<title>" not in html or "Page not found" in html:
        raise HTTPException(404, f"Movie not found: {slug}")
    title = re.search(r"<title>([^<]+)</title>", html)
    desc = re.search(r'<meta name="description" content="([^"]*)"', html)
    img = re.search(r'property="og:image" content="([^"]+)"', html)
    dl = []
    for href in re.findall(r'href="(https?://(?:downloadwella|fzdownload|download[^."]*\.[a-z]+)[^"]*\.html)"', html, re.I):
        if href not in dl:
            dl.append(href)
    sizes = re.findall(r"(\d+(?:\.\d+)?\s?(?:MB|GB))", html, re.I)[:10]
    return {
        "slug": slug,
        "title": htmllib.unescape(title.group(1).replace(" - Fzmovies", "").strip()) if title else slug,
        "synopsis": htmllib.unescape(desc.group(1).strip()) if desc else None,
        "image": img.group(1) if img else None,
        "download_links": dl,
        "file_sizes": sorted(set(sizes)),
        "url": f"{BASE}/{slug}/",
    }

# ---------- auth ----------

def require_key(x_api_key: Optional[str] = Header(None)):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(401, "Invalid or missing X-API-Key")

# ---------- routes ----------

@app.get("/health")
def health():
    return {"status": "ok", "cache_entries": len(_cache)}

@app.get("/categories", dependencies=[Depends(require_key)])
def categories():
    return {"categories": CATS}

@app.get("/movies", dependencies=[Depends(require_key)])
def movies(category: str = Query("movie"), page: int = Query(1, ge=1, le=50)):
    if category not in CATS:
        raise HTTPException(400, f"Unknown category. Use one of: {', '.join(CATS)}")
    items = _get_cached(f"cat:{category}:{page}", lambda: scrape_category(category, page))
    return {"category": category, "page": page, "count": len(items), "results": items}

@app.get("/search", dependencies=[Depends(require_key)])
def search(q: str = Query(..., min_length=2), page: int = Query(1, ge=1, le=50)):
    items = _get_cached(f"search:{q}:{page}", lambda: scrape_search(q, page))
    return {"query": q, "page": page, "count": len(items), "results": items}

@app.get("/movies/{slug}", dependencies=[Depends(require_key)])
def detail(slug: str):
    if not re.fullmatch(r"[a-z0-9-]+", slug):
        raise HTTPException(400, "Invalid slug")
    return _get_cached(f"detail:{slug}", lambda: scrape_detail(slug))

if __name__ == "__main__":
    port = int(os.environ.get("PORT") or os.environ.get("FZ_PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
