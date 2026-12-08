from behave import given, then, when
from django.contrib.auth import get_user_model
from django.urls import reverse

from friends.models import Friendship


def relationship_with_player(context, username, accepted=False):
    player = get_user_model().objects.create_user(username=username, email=f"{username}@example.com")
    Friendship.objects.create(sender=player, recipient=context.user, accepted=accepted)


@given('"{username}" sent me a friend request')
def player_sent_request(context, username):
    relationship_with_player(context, username)


@given('"{username}" is my friend')
def player_is_friend(context, username):
    relationship_with_player(context, username, accepted=True)


def block_action(context, action, username):
    player = get_user_model().objects.get(username=username)
    url = reverse(f"friends:{action}", args=[player.pk])
    page = context.test.client.get(reverse("friends:index"))
    context.test.assertContains(page, f'method="post" action="{url}"')
    context.test.assertContains(page, f'aria-label="{action.capitalize()} {username}"')
    context.response = context.test.client.post(url, follow=True)
    context.test.assertRedirects(context.response, reverse("friends:index"))


@when('I block "{username}"')
def block_player(context, username):
    block_action(context, "block", username)


@given('I blocked "{username}"')
def blocked_player(context, username):
    player_sent_request(context, username)
    block_player(context, username)


@when('I unblock "{username}"')
def unblock_player(context, username):
    block_action(context, "unblock", username)


@then('"{username}" is listed under my blocked players')
def player_is_listed(context, username):
    context.test.assertContains(context.response, "Blocked players")
    context.test.assertContains(context.response, f'aria-label="Unblock {username}"')


@then("the request is gone")
@then('I have no request from "{username}"')
def no_incoming_request(context, username=None):
    context.test.client.force_login(context.user)
    response = context.test.client.get(reverse("friends:index"))
    context.test.assertContains(response, "No pending incoming requests.")


@when('"{username}" sends me a friend request')
def send_to_viewer(context, username):
    context.test.client.force_login(get_user_model().objects.get(username=username))
    context.response = context.test.client.post(
        reverse("friends:send"), {"username": context.user.username}, follow=True
    )


@then('"{username}" is told the request can\'t be sent')
def see_block_error(context, username):
    context.test.assertContains(context.response, "You can&#x27;t send a friend request to this player.")


@then('"{username}" can send me a friend request again')
def can_send_again(context, username):
    send_to_viewer(context, username)
    context.test.assertContains(context.response, "Friend request sent.")


@then('"{username}" is not on my friends list')
def player_is_not_my_friend(context, username):
    context.test.assertNotIn(username, [user.username for user in context.response.context["friends"]])


@then('I am not on "{username}"\'s friends list')
def i_am_not_their_friend(context, username):
    context.test.client.force_login(get_user_model().objects.get(username=username))
    response = context.test.client.get(reverse("friends:index"))
    context.test.assertNotIn(context.user, response.context["friends"])
