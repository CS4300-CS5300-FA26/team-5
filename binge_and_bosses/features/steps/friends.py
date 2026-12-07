from behave import given, when, then
from django.contrib.auth import get_user_model
from django.urls import reverse

from friends.models import Friendship
from games.models import Catalog, Game


def other_player(context):
    context.other = get_user_model().objects.create_user(username="friend_player", email="friend@example.com")
    context.friend_username = context.other.username


@given("a valid username")
def valid_username(context):
    other_player(context)


@given("a username that does not exist")
def unknown_username(context):
    context.friend_username = "nonexistent_player"


@when("I send a friend request")
def send_request(context):
    context.response = context.test.client.post(
        reverse("friends:send"), {"username": context.friend_username}, follow=True
    )


@then("the other player sees it as pending")
def pending_for_recipient(context):
    context.test.client.force_login(context.other)
    response = context.test.client.get(reverse("friends:index"))
    context.test.assertContains(response, context.user.username)
    incoming = response.context["incoming"]
    context.test.assertEqual(len(incoming), 1)
    context.test.assertFalse(incoming[0].accepted)
    context.test.assertContains(response, reverse("friends:accept", args=[incoming[0].pk]))


@then("no friend request is sent")
def no_request(context):
    context.test.assertFalse(Friendship.objects.exists())


@given("a pending request")
def pending_request(context):
    other_player(context)
    context.test.client.force_login(context.other)
    context.test.client.post(reverse("friends:send"), {"username": context.user.username})
    context.relationship = Friendship.objects.get()
    context.test.client.force_login(context.user)


@when("I accept it")
def accept_request(context):
    context.response = context.test.client.post(reverse("friends:accept", args=[context.relationship.pk]), follow=True)


@when("I decline it")
def decline_request(context):
    context.response = context.test.client.post(
        reverse("friends:decline", args=[context.relationship.pk]), follow=True
    )


@then("we both appear in each other's friends list")
def both_friends(context):
    for user, friend in [(context.user, context.other), (context.other, context.user)]:
        context.test.client.force_login(user)
        response = context.test.client.get(reverse("friends:index"))
        context.test.assertIn(friend, response.context["friends"])
        context.test.assertContains(response, friend.username)


@then("that player does not appear in my friends list")
@then("we disappear from each other's friends list")
def not_friends(context):
    for user in (context.user, context.other):
        context.test.client.force_login(user)
        response = context.test.client.get(reverse("friends:index"))
        context.test.assertEqual(response.context["friends"], [])
    context.test.assertFalse(Friendship.objects.exists())


@given("a friend")
def accepted_friend(context):
    pending_request(context)
    accept_request(context)


@when("I remove them")
def remove_friend(context):
    context.response = context.test.client.post(reverse("friends:remove", args=[context.relationship.pk]), follow=True)


@given('I have friends with games marked "Playing"')
def friends_playing_games(context):
    friends_with_games(context, Catalog.Status.PLAYING)


@given('I have friends with no games marked "Playing"')
def friends_not_playing_games(context):
    friends_with_games(context, Catalog.Status.COMPLETED)


def friends_with_games(context, status):
    context.activity_games = []
    for index in range(2):
        friend = get_user_model().objects.create_user(
            username=f"activity_friend_{index}", email=f"activity{index}@example.com"
        )
        sender, recipient = (context.user, friend) if index == 0 else (friend, context.user)
        Friendship.objects.create(sender=sender, recipient=recipient, accepted=True)
        for number in range(2):
            game = Game.objects.create(
                game_title=f"Adventure {index}-{number}", game_description="Test game", game_rating=0
            )
            Catalog.objects.create(user=friend, games=game, status=status)
            context.activity_games.append((friend, game))


@given("I have no friends")
def no_friends_for_activity(context):
    context.test.assertFalse(Friendship.objects.exists())


@when('I open the "Friends" page')
def open_friends_page(context):
    context.response = context.test.client.get(reverse("friends:index"))
    context.test.assertEqual(context.response.status_code, 200)


@then("I see each friend's current games")
def see_current_games(context):
    for friend, game in context.activity_games:
        context.test.assertContains(context.response, friend.username)
        context.test.assertContains(context.response, game.game_title)


@then("I see a prompt to add friends instead of an empty list")
def see_add_friends_prompt(context):
    context.test.assertContains(context.response, "No friend activity yet.")
    context.test.assertContains(context.response, 'href="#add-friend-heading"')
    for _, game in getattr(context, "activity_games", []):
        context.test.assertNotContains(context.response, game.game_title)
