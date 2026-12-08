"""
Game data from IGDB (igdb.com). Twitch issues the access token: we cache it until shortly
before it expires, and get a new one if IGDB rejects it. Both functions return games in our
own shape (see _game), or None when IGDB or Twitch can't be reached. If Redis is down, they
skip the cache and call IGDB directly.
"""

import hashlib
import logging
from datetime import datetime, timezone
from http import HTTPStatus

import requests
from django.conf import settings
from django.core.cache import cache
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
API_URL = "https://api.igdb.com/v4/games"
COVER_URL = "https://images.igdb.com/igdb/image/upload/t_cover_big/{}.jpg"
TOKEN_CACHE_KEY = "igdb_access_token"
SEARCH_LIMIT = 500  # the most IGDB returns for one query
NOT_CACHED = object()  # tells a cache miss apart from a cached None
FIELDS = "name,summary,first_release_date,total_rating,cover.image_id,genres.name,platforms.name,game_type"
# Main games, standalone expansions, remakes, remasters, expanded games and ports.
# Leaves out mods, DLC, bundles and alternate editions (version_parent), which crowd out the real game.
RELEASES = "game_type = (0,4,8,9,10,11) & version_parent = null"
RELEASES_ONLY = f"where {RELEASES}"
# What each kind of release is called (IGDB game_type ids, the ones RELEASES_ONLY keeps)
KINDS = {0: "Main game", 4: "Standalone expansion", 8: "Remake", 9: "Remaster", 10: "Expanded game", 11: "Port"}


def search_game(game_name):
    """Every game matching the title (up to SEARCH_LIMIT), best-known first. IGDB ranks matches by
    text alone, which can put a fan game or an obscure namesake first, so we sort them by how many
    ratings they have."""
    title = _escape(game_name)
    cache_key = search_cache_key(game_name)

    games_search = _cache_get(cache_key)

    if games_search is None:
        games = _query(f'search "{title}"; fields {FIELDS},total_rating_count; {RELEASES_ONLY}; limit {SEARCH_LIMIT};')
        if games is None:
            return None
        games.sort(key=lambda game: game.get("total_rating_count", 0), reverse=True)
        game_search_result = [_game(game) for game in games]
        _cache_set(cache_key, game_search_result, 3600)
        return game_search_result

    return games_search


def search_cache_key(game_name):
    """IGDB matches titles regardless of case, so "Hollow Knight" and "hollow knight " share one entry.
    The hash keeps the key short and free of spaces, whatever the user typed. "All": older entries
    under SearchGame_ held only the top 5."""
    normalized = game_name.strip().lower()
    return f"SearchGameAll_{hashlib.sha256(normalized.encode()).hexdigest()}"


def get_game_details(game_id):
    """One game by its IGDB id, or None if there's no such game or IGDB can't be reached.
    A game IGDB doesn't know is cached as None too, so a bad id calls IGDB once an hour at most."""
    cache_key = f"GameDetails_{int(game_id)}"
    game = _cache_get(cache_key, NOT_CACHED)
    if game is NOT_CACHED:
        games = _query(f"fields {FIELDS}; where id = {int(game_id)};")
        if games is None:  # IGDB failed: don't cache that as "no such game"
            return None
        game = _game(games[0]) if games else None
        _cache_set(cache_key, game, 3600)
    return game


def find_titles(picks):
    """The IGDB game for each (title, year) pick, in the picks' order, at most 10, in one query. Titles IGDB
    doesn't have are left out. When games share a title, the one from that year wins, else the best known.
    None if IGDB fails."""
    matches = find_title_matches(picks)
    return None if matches is None else [game for _, game in matches]


def find_title_matches(picks, *, limit=10):
    """The same lookup as find_titles, with the original pick index beside each match."""
    if not picks:
        return []
    titles = [plain_title(title) for title, _ in picks]
    names = " | ".join(f'name ~ "{_escape(title)}"' for title in titles)
    rows = _query(f"fields {FIELDS}; where ({names}) & {RELEASES}; sort total_rating_count desc; limit {limit * 10};")
    if rows is None:
        return None
    matches = []
    for index, (title, (_, year)) in enumerate(zip(titles, picks)):
        same = [_game(row) for row in rows if plain_title(row.get("name", "")).casefold() == title.casefold()]
        game = next((g for g in same if g["released"] and g["released"][:4] == str(year)), same[0] if same else None)
        if game and game["id"] not in {g["id"] for _, g in matches}:
            matches.append((index, game))
    return matches[:limit]


def plain_title(title):
    """Straight quotes for curly ones: models write "Majora’s Mask", IGDB has "Majora's Mask"."""
    return title.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').strip()


def _escape(text):
    """Text safe inside an IGDB string in double quotes."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _query(body):
    try:
        response = _post(body, _token())
        if response.status_code == HTTPStatus.UNAUTHORIZED:  # the token was revoked or expired early
            response = _post(body, _token(refresh=True))
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException:
        return None


def _post(body, token):
    return requests.post(
        API_URL,
        data=body,
        timeout=10,
        headers={
            "Client-ID": settings.IGDB_CLIENT_ID,
            "Authorization": f"Bearer {token}",
        },
    )


def _token(refresh=False):
    token = None if refresh else _cache_get(TOKEN_CACHE_KEY)
    if token is None:
        response = requests.post(
            TOKEN_URL,
            timeout=10,
            params={
                "client_id": settings.IGDB_CLIENT_ID,
                "client_secret": settings.IGDB_CLIENT_SECRET,
                "grant_type": "client_credentials",
            },
        )
        response.raise_for_status()
        data = response.json()
        token = data["access_token"]
        _cache_set(TOKEN_CACHE_KEY, token, data["expires_in"] - 60)
    return token


def _cache_get(key, default=None):
    """The cached value, or default if it isn't cached or Redis can't be reached."""
    try:
        return cache.get(key, default)
    except RedisError:
        logger.warning("Redis read failed for %s; calling IGDB without the cache", key, exc_info=True)
        return default


def _cache_set(key, value, timeout):
    try:
        cache.set(key, value, timeout)
    except RedisError:
        logger.warning("Redis write failed for %s; the result isn't cached", key, exc_info=True)


def _cache_add(key, value, timeout):
    """Publish a value once and return the winner if another request published first."""
    try:
        if not cache.add(key, value, timeout):
            return cache.get(key, value)
    except RedisError:
        logger.warning("Redis write failed for %s; the result isn't cached", key, exc_info=True)
    return value


def _game(data):
    released = data.get("first_release_date")
    rating = data.get("total_rating")
    cover = data.get("cover")
    return {
        "id": data["id"],
        "name": data.get("name", ""),
        "summary": data.get("summary", ""),
        "released": datetime.fromtimestamp(released, timezone.utc).date().isoformat() if released else None,
        "rating": round(rating / 20, 2) if rating is not None else None,  # IGDB rates 0-100; we use 0-5
        "cover": COVER_URL.format(cover["image_id"]) if cover else "",
        "genres": [genre["name"] for genre in data.get("genres", [])],
        "platforms": [platform["name"] for platform in data.get("platforms", [])],
        "kind": KINDS.get(data.get("game_type")),
    }
