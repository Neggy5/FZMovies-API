# FZMovies API

FastAPI wrapper that scrapes movie/series listings and details from thefzmovies.net (successor of fzmovies.net).

## Endpoints

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness + cache stats |
| `GET /categories` | Available categories |
| `GET /movies?category=movie&page=1` | Listing (slug, title, url) |
| `GET /movies/{slug}` | Detail: synopsis, poster, download links, file sizes |
| `GET /search?q=...` | Search |

Categories: `movie`, `tv-series`, `korean-series`, `chinese`, `thai`, `sa-series`, `nollywood`.

## Auth
Set `FZ_API_KEY` to require an `X-API-Key` header on all endpoints. Unset = open API.

## Env vars
- `FZ_PORT` — listen port (default 8000; Railway Dockerfile sets 8080, Railway injects `PORT` — override CMD if needed)
- `FZ_CACHE_TTL` — listing cache seconds (default 900)

## Run locally
```bash
pip install -r requirements.txt
python main.py
```

## Notes
- Metadata only — does not proxy copyrighted files.
- Responses are cached in-memory for 15 minutes by default.
