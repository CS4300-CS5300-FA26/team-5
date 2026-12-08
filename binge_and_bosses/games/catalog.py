from datetime import date

from django.forms.models import model_to_dict

from .igdb_client import get_game_details
from .models import Game


def find_game(igdb_id):
    """Our Game for this IGDB id. A game nobody has added yet comes from IGDB and isn't saved, so opening
    game pages can't fill our database. None if IGDB has no such game or can't be reached."""
    game = Game.objects.filter(igdb_id=igdb_id).first()
    if game:
        return game

    data = get_game_details(igdb_id)
    if data is None:
        return None

    return Game(
        igdb_id=igdb_id,
        game_title=data["name"],
        game_description=data["summary"],
        game_rating=data["rating"] or 0,
        game_release=date.fromisoformat(data["released"]) if data["released"] else None,
        game_image=data["cover"],
        game_genre=", ".join(data["genres"]),
        game_platforms=", ".join(platform["name"] for platform in data["platforms"]),
    )


def get_or_import(igdb_id):
    """Our Game for this IGDB id, saving it from IGDB the first time."""
    game = find_game(igdb_id)
    if game is not None and game.pk is None:
        game, _ = Game.objects.get_or_create(igdb_id=igdb_id, defaults=model_to_dict(game, exclude=["id", "igdb_id"]))
    return game
