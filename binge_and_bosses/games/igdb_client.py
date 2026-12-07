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
BASE_URL = "https://api.igdb.com/v4/"
API_URL = BASE_URL + "games"
COVER_URL = "https://images.igdb.com/igdb/image/upload/t_cover_big/{}.jpg"
TOKEN_CACHE_KEY = "igdb_access_token"
SEARCH_LIMIT = 500  # the most IGDB returns for one query
NOT_CACHED = object()  # tells a cache miss apart from a cached None
FIELDS = "name,summary,first_release_date,total_rating,cover.image_id,genres.name,platforms.name,game_type"
# Main games, standalone expansions, remakes, remasters, expanded games and ports.
# Leaves out mods, DLC, bundles and alternate editions (version_parent), which crowd out the real game.
RELEASES = "game_type = (0,4,8,9,10,11) & version_parent = null"
RELEASES_ONLY = f"where {RELEASES}"
# The kinds of names search by description can filter on, each an IGDB endpoint and a /games field
VOCABULARY = ("genres", "themes", "game_modes", "platforms")
# A game must have all of these it is asked for (any one of them if none has all); platforms only need one
ALL_OF = ("genres", "themes", "game_modes")
# What each kind of release is called (IGDB game_type ids, the ones RELEASES_ONLY keeps)
KINDS = {0: "Main game", 4: "Standalone expansion", 8: "Remake", 9: "Remaster", 10: "Expanded game", 11: "Port"}


def search_game(game_name):
    """Every game matching the title (up to SEARCH_LIMIT), best-known first. IGDB ranks matches by
    text alone, which can put a fan game or an obscure namesake first, so we sort them by how many
    ratings they have."""
    title = game_name.replace("\\", "\\\\").replace('"', '\\"')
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


def vocabulary():
    """IGDB's genre, theme, game mode and platform names, as {kind: {name: id}}, or None if IGDB fails."""
    names = _cache_get("igdb_vocabulary")
    if names is None:
        names = {}
        for kind in VOCABULARY:
            rows = _query("fields name; limit 500;", kind)
            if rows is None:
                return None
            names[kind] = {row["name"]: row["id"] for row in rows}
        _cache_set("igdb_vocabulary", names, 24 * 3600)
    return names


def similar_games(title):
    """IDs IGDB lists as similar to the best-known game with this title: [] if there's none, None if IGDB fails."""
    matches = search_game(title)
    if not matches:
        return matches
    rows = _query(f"fields similar_games; where id = {int(matches[0]['id'])};")
    if rows is None:
        return None
    return rows[0].get("similar_games", []) if rows else []


def find_games(filters):
    """Up to 10 of the best-known games that match filters: lists of IGDB ids for each VOCABULARY kind,
    'ids' (only these games, or None for any) and 'released_after'/'released_before' years (or None)."""
    games = _find(filters, all_of=True)
    if games == [] and any(len(filters[kind]) > 1 for kind in ALL_OF):
        games = _find(filters, all_of=False)
    return games


def _find(filters, all_of):
    conditions = [RELEASES]
    for kind in VOCABULARY:
        if filters[kind]:
            ids = ",".join(str(int(i)) for i in filters[kind])
            conditions.append(f"{kind} = [{ids}]" if all_of and kind in ALL_OF else f"{kind} = ({ids})")
    if filters["ids"] is not None:
        conditions.append(f"id = ({','.join(str(int(i)) for i in filters['ids'])})")
    if filters["released_after"]:
        conditions.append(f"first_release_date >= {_new_year(filters['released_after'])}")
    if filters["released_before"]:
        conditions.append(f"first_release_date < {_new_year(filters['released_before'] + 1)}")
    games = _query(f"fields {FIELDS}; where {' & '.join(conditions)}; sort total_rating_count desc; limit 10;")
    return None if games is None else [_game(game) for game in games]


def _new_year(year):
    return int(datetime(int(year), 1, 1, tzinfo=timezone.utc).timestamp())


def _query(body, endpoint="games"):
    try:
        response = _post(body, _token(), endpoint)
        if response.status_code == HTTPStatus.UNAUTHORIZED:  # the token was revoked or expired early
            response = _post(body, _token(refresh=True), endpoint)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException:
        return None


def _post(body, token, endpoint="games"):
    return requests.post(
        BASE_URL + endpoint,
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
