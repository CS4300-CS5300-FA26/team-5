"""
Game and platform data from IGDB (igdb.com). Twitch issues the access token: we cache it until
shortly before it expires, and get a new one if IGDB rejects it. If Redis is down, we skip the
cache and call IGDB directly.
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
PLATFORMS_URL = "https://api.igdb.com/v4/platforms"
COVER_URL = "https://images.igdb.com/igdb/image/upload/t_cover_big/{}.jpg"
LOGO_URL = "https://images.igdb.com/igdb/image/upload/t_logo_med/{}.jpg"
TOKEN_CACHE_KEY = "igdb_access_token"
SEARCH_LIMIT = 500  # the most IGDB returns for one query
PLATFORM_CACHE_SECONDS = 86400
NOT_CACHED = object()  # tells a cache miss apart from a cached None
# Game cache keys use v2 because older entries store platform names without ids.
FIELDS = (
    "name,summary,first_release_date,total_rating,cover.image_id,genres.name,platforms.id,platforms.name,game_type"
)
PLATFORM_FIELDS = (
    "name,abbreviation,alternative_name,generation,platform_type.name,platform_family.name,summary,"
    "platform_logo.image_id,versions.name,versions.cpu,versions.memory,versions.storage,versions.media,"
    "versions.resolutions,versions.connectivity,versions.companies.manufacturer,versions.companies.company.name,"
    "versions.platform_version_release_dates.date,versions.platform_version_release_dates.release_region.region,"
    "websites.url,websites.type.type,websites.category"
)
HARDWARE_FIELDS = {
    "cpu": "CPU",
    "memory": "Memory",
    "storage": "Storage",
    "media": "Media",
    "resolutions": "Resolutions",
    "connectivity": "Connectivity",
}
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
    return f"SearchGameAll_v2_{hashlib.sha256(normalized.encode()).hexdigest()}"


def get_game_details(game_id):
    """One game by its IGDB id, or None if there's no such game or IGDB can't be reached.
    A game IGDB doesn't know is cached as None too, so a bad id calls IGDB once an hour at most."""
    cache_key = f"GameDetails_v2_{int(game_id)}"
    game = _cache_get(cache_key, NOT_CACHED)
    if game is NOT_CACHED:
        games = _query(f"fields {FIELDS}; where id = {int(game_id)};")
        if games is None:  # IGDB failed: don't cache that as "no such game"
            return None
        game = _game(games[0]) if games else None
        _cache_set(cache_key, game, 3600)
    return game


class IgdbUnavailable(Exception):
    pass


def get_platform_details(platform_id):
    """One platform by IGDB id, or None if unknown. Raise IgdbUnavailable if the lookup fails."""
    cache_key = f"PlatformDetails_v2_{int(platform_id)}"
    platform = _cache_get(cache_key, NOT_CACHED)
    if platform is NOT_CACHED:
        rows = _query(f"fields {PLATFORM_FIELDS}; where id = {int(platform_id)};", url=PLATFORMS_URL)
        if rows is None:
            raise IgdbUnavailable
        platform = _platform(rows[0]) if rows else None
        _cache_set(cache_key, platform, PLATFORM_CACHE_SECONDS)
    return platform


def get_popular_platform_games(platform_id):
    """The platform's most-rated games, or None if IGDB fails."""
    platform_id = int(platform_id)
    cache_key = f"PopularPlatformGames_{platform_id}"
    games = _cache_get(cache_key)
    if games is None:
        rows = _query(
            f"fields {FIELDS}; where platforms = ({platform_id}) & {RELEASES}; sort total_rating_count desc; limit 12;"
        )
        if rows is None:
            return None
        games = [_game(row) for row in rows]
        _cache_set(cache_key, games, PLATFORM_CACHE_SECONDS)
    return games


def _platform_version(data):
    earliest = min(
        (release for release in data.get("platform_version_release_dates") or [] if release.get("date") is not None),
        key=lambda release: release["date"],
        default={},
    )
    timestamp = earliest.get("date")
    return {
        "name": data.get("name"),
        "released": datetime.fromtimestamp(timestamp, timezone.utc).date() if timestamp is not None else None,
        "region": (earliest.get("release_region") or {}).get("region"),
        "hardware": {label: data[field] for field, label in HARDWARE_FIELDS.items() if data.get(field)},
    }


def _official_website(site):
    kind = (site.get("type") or {}).get("type")
    return (site.get("url") or "").startswith(("https://", "http://")) and (
        kind.casefold() == "official" if kind else site.get("category") == 1
    )


def _platform(data):
    raw_versions = data.get("versions") or []
    versions = [_platform_version(version) for version in raw_versions]
    makers = dict.fromkeys(
        company["company"]["name"]
        for version in raw_versions
        for company in version.get("companies") or []
        if company.get("manufacturer") and (company.get("company") or {}).get("name")
    )
    image_id = (data.get("platform_logo") or {}).get("image_id")
    return {
        "name": data.get("name"),
        "abbreviation": data.get("abbreviation"),
        "alternative_name": data.get("alternative_name"),
        "generation": data.get("generation"),
        "type": (data.get("platform_type") or {}).get("name"),
        "family": (data.get("platform_family") or {}).get("name"),
        "summary": data.get("summary"),
        "logo": LOGO_URL.format(image_id) if image_id else "",
        "released": min(
            (version["released"] for version in versions if version["released"] is not None), default=None
        ),
        "makers": list(makers)[:4],
        "versions": versions,
        "websites": list(dict.fromkeys(site["url"] for site in data.get("websites") or [] if _official_website(site))),
    }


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


def _query(body, *, url=API_URL):
    try:
        response = _post(url, body, _token())
        if response.status_code == HTTPStatus.UNAUTHORIZED:  # the token was revoked or expired early
            response = _post(url, body, _token(refresh=True))
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException:
        return None


def _post(url, body, token):
    return requests.post(
        url,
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
        "platforms": [{"id": p["id"], "name": p["name"]} for p in data.get("platforms", [])],
        "kind": KINDS.get(data.get("game_type")),
    }
