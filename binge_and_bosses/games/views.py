from urllib.parse import urlencode

from django.contrib import messages
from django.shortcuts import redirect, render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Max, Q
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils.text import Truncator
from django.views.decorators.http import require_POST
from .models import Catalog, Game
from .igdb_client import IgdbUnavailable, get_platform_details, get_popular_platform_games, search_game
from .describe import search_by_description
from .catalog import find_game, get_or_import
from .limits import over_limit, too_many_requests
from .forms import ReviewForm
from .recommend import PAGE_SIZE, recommend_games, recommendation_count
# Create your views here.


def index(request):
    if not request.user.is_authenticated:
        return render(request, "games/index.html")

    # Logged-in players get a working home page built from their own library
    entries = Catalog.objects.filter(user=request.user).select_related("games").order_by("-id")
    counts = dict(entries.values_list("status").annotate(Count("id")).order_by())
    statuses = [
        {"value": value, "label": label, "count": counts.get(value, 0)} for value, label in Catalog.Status.choices
    ]
    # Games in other players' libraries that this player doesn't have yet. Most players first;
    # a tie goes to the game someone added most recently. A game needs an id to link to.
    popular = (
        Game.objects.exclude(catalog__user=request.user)
        .exclude(igdb_id=None)
        .annotate(players=Count("catalog"), last_added=Max("catalog__id"))
        .filter(players__gt=0)
        .order_by("-players", "-last_added")[:3]
    )
    return render(
        request,
        "games/home.html",
        {
            "statuses": statuses,
            "total": sum(counts.values()),
            **entries.aggregate(
                rated=Count("id", filter=Q(rating__isnull=False)),
                reviewed=Count("id", filter=~Q(review="")),
            ),
            "popular": popular,
            "recent": entries[:6],
        },
    )


# Library sort options: URL value -> (link label, ordering). The first one is the default.
LIBRARY_SORTS = {
    "recent": ("Recent", ["-id"]),
    "title": ("Title", [Lower("games__game_title")]),
    "rating": ("Rating", [F("rating").desc(nulls_last=True), Lower("games__game_title")]),
}


@login_required
def library(request):
    sort = request.GET.get("sort")
    if sort not in LIBRARY_SORTS:
        sort = next(iter(LIBRARY_SORTS))
    library_entries = (
        Catalog.objects.filter(user=request.user).select_related("games").order_by(*LIBRARY_SORTS[sort][1])
    )
    return render(
        request,
        "games/library.html",
        {
            "library_entries": library_entries,
            "sort": sort,
            "sorts": {value: label for value, (label, _) in LIBRARY_SORTS.items()},
        },
    )


# Get the game details from IGDB and add it to the user's library if it doesn't exist already
@login_required
@require_POST
def add_to_library(request, game_id):
    game = get_or_import(game_id)
    if game is not None:
        Catalog.objects.get_or_create(user=request.user, games=game)
    return redirect("game_details", game_id=game_id)


# Get the existing catalog entry for the user and game and delete it, then redirect to the game details page
@login_required
@require_POST
def remove_from_library(request, game_id):
    game = get_object_or_404(Catalog, user=request.user, games__igdb_id=game_id)
    game.delete()
    return redirect("game_details", game_id=game_id)


@login_required
@require_POST
def save_review(request, game_id):
    entry = get_object_or_404(Catalog, user=request.user, games__igdb_id=game_id)
    old_review = entry.review
    form = ReviewForm(request.POST, instance=entry)
    if form.is_valid():
        entry = form.save(commit=False)
        if not entry.review:
            entry.review_edited = False
        elif old_review and entry.review != old_review:
            entry.review_edited = True
        entry.save()
    if "rating" in form.errors:
        messages.error(request, "Pick a rating from 1 to 5.")
    if "review" in form.errors:
        messages.error(request, "Keep your review to 1,000 characters or fewer.")
    if "status" in form.errors:
        messages.error(request, "Pick a valid play status.")
    return redirect("game_details", game_id=game_id)


# What search.html shows of each result. The summary is cut short: it shows 3 lines at most.
SAVED_RESULT_FIELDS = ["id", "name", "cover", "released", "rating", "kind", "genres", "platforms"]

# Search page sizes for the "Show" menu. The first one is the default.
SEARCH_PAGE_SIZES = [10, 25, 50, 100]

# Requests a visitor can make a minute (games/limits.py). Searches and game pages can call IGDB, which
# allows the whole site about 4 calls a second. Description search and recommendations also call OpenAI.
RATE_LIMITS = {"search": 30, "describe": 10, "details": 60, "recommend": 10}


@login_required
def recommendations(request):
    if over_limit(request, "recommend", RATE_LIMITS["recommend"]):
        return too_many_requests(request)
    count = recommendation_count(request.GET.get("count", ""))
    needed, picks, more = recommend_games(request.user, count)
    return render(
        request,
        "games/recommendations.html",
        {"needed": needed, "picks": picks, "error": picks is None, "next_count": count + PAGE_SIZE if more else None},
    )


# The search box's maxlength
MAX_QUERY_LENGTH = 300


# return search results from IGDB based on user input, return error on empty
def _search_mode(request):
    """'describe' for search by description, '' for search by title."""
    return "describe" if request.GET.get("mode") == "describe" else ""


def game_search(request):
    query = request.GET.get("q", "").strip()[:MAX_QUERY_LENGTH]
    mode = _search_mode(request)
    scope = mode or "search"
    if query and over_limit(request, scope, RATE_LIMITS[scope]):
        return too_many_requests(request)
    wanted = []
    if not query:
        games = []
    elif mode:
        games, wanted = search_by_description(query) or (None, [])
    else:
        games = search_game(query)
    last_search = request.session.get("last_search", {})
    if games and request.user.is_authenticated:
        # Keep what search.html shows, so the results survive an IGDB outage. Not for visitors:
        # that would save a session for every search a script makes.
        request.session["last_search"] = {
            "q": query,
            "mode": mode,
            "wanted": wanted,
            "games": [
                {
                    **{key: g.get(key) for key in SAVED_RESULT_FIELDS},
                    "summary": Truncator(g.get("summary", "")).chars(200),
                }
                for g in games
            ],
        }
    elif games is None and (last_search.get("q"), last_search.get("mode", "")) == (query, mode):
        games, wanted = last_search["games"], last_search.get("wanted", [])
    error = games is None

    sizes = {str(size): size for size in SEARCH_PAGE_SIZES}
    per_page = sizes.get(request.GET.get("per_page"), SEARCH_PAGE_SIZES[0])
    page = Paginator(games or [], per_page).get_page(request.GET.get("page"))

    # Mark the results on this page that this player already owns
    owned = set()
    if page.object_list and request.user.is_authenticated:
        owned = set(
            Catalog.objects.filter(
                user=request.user,
                games__igdb_id__in=[g["id"] for g in page.object_list],
            ).values_list("games__igdb_id", flat=True)
        )

    return render(
        request,
        "games/search.html",
        {
            "page": page,
            "per_page": per_page,
            "page_sizes": SEARCH_PAGE_SIZES,
            # for the page links
            "page_query": urlencode({"q": query, **({"mode": mode} if mode else {}), "per_page": per_page}),
            "query": query,
            "mode": mode,
            "wanted": wanted,
            "error": error,
            "owned": owned,
        },
    )


def platform_details(request, platform_id):
    if over_limit(request, "details", RATE_LIMITS["details"]):
        return too_many_requests(request)
    try:
        platform = get_platform_details(platform_id)
    except IgdbUnavailable:
        return render(
            request,
            "games/platform_details.html",
            {"error": "Could not load platform details. Try again."},
            status=503,
        )
    if platform is None:
        return render(request, "games/platform_details.html", {"error": "Platform not found"}, status=404)
    return render(
        request,
        "games/platform_details.html",
        {"platform": platform, "popular_games": get_popular_platform_games(platform_id)},
    )


def game_details(request, game_id):
    if over_limit(request, "details", RATE_LIMITS["details"]):
        return too_many_requests(request)
    game = find_game(game_id)
    entry = (
        Catalog.objects.filter(user=request.user, games__igdb_id=game_id).first()
        if request.user.is_authenticated
        else None
    )

    # The search and results page the player came from, for the way back
    search = {key: request.GET[key] for key in ("q", "mode", "per_page", "page") if key in request.GET}
    if game is None and "q" in search:
        messages.error(request, "Could not load game details. Try again.")
        return redirect(reverse("game_search", query=search))

    players = Catalog.objects.filter(games__igdb_id=game_id)
    return render(
        request,
        "games/details.html",
        {
            "game": game,
            "error": game is None,
            "query": request.GET.get("q", ""),
            "mode": _search_mode(request),  # with query, keeps the top bar's search as the player left it
            "search_query": urlencode(search),
            "entry": entry,
            "in_library": entry is not None,
            "statuses": Catalog.Status.choices,
            "review_form": ReviewForm(instance=entry) if entry else None,
            "players": players.aggregate(average=Avg("rating"), ratings=Count("rating")),
            "reviews": players.filter(
                Q(rating__isnull=False) | ~Q(review=""),
            )
            .select_related("user")
            .order_by("user__username"),
        },
    )
