from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from games.models import Catalog, Game

from .models import Block, Friendship
from .views import FRIEND_REQUESTS_PER_MINUTE, SELF_REQUEST_MESSAGES

LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


class FriendRequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alice, cls.bob, cls.eve = [
            User.objects.create_user(username=name, email=f"{name}@example.com") for name in ("alice", "bob", "eve")
        ]

    def setUp(self):
        self.client.force_login(self.alice)

    def send(self, username="bob", client=None):
        return (client or self.client).post(reverse("friends:send"), {"username": username}, follow=True)

    def action(self, action, relationship, client=None):
        return (client or self.client).post(reverse(f"friends:{action}", args=[relationship.pk]), follow=True)

    def test_send_and_recipient_sees_pending(self):
        self.assertContains(self.send(), "Friend request sent.")
        relationship = Friendship.objects.get()
        self.assertFalse(relationship.accepted)
        self.client.force_login(self.bob)
        response = self.client.get(reverse("friends:index"))
        self.assertContains(response, "alice")
        self.assertContains(response, reverse("friends:accept", args=[relationship.pk]))

    def test_unknown_self_and_blank_requests_create_nothing(self):
        for username, message in [
            ("missing", "No player with that username"),
            ("", "This field is required."),
        ]:
            with self.subTest(username=username):
                self.assertContains(self.send(username), message)
                self.assertFalse(Friendship.objects.exists())

    def test_request_to_yourself_gets_a_random_joke(self):
        for pick in SELF_REQUEST_MESSAGES:
            with self.subTest(pick=pick), patch("friends.views.random.choice", return_value=pick) as choice:
                response = self.send("alice")
                choice.assert_called_once_with(SELF_REQUEST_MESSAGES)
                self.assertEqual(response.context["form"].errors["username"], [pick])
                self.assertFalse(Friendship.objects.exists())

    def test_duplicate_and_reverse_request_stay_pending(self):
        self.send()
        self.assertContains(self.send(), "A request is already pending.")
        self.client.force_login(self.bob)
        self.assertContains(self.send("alice"), "A request is already pending.")
        self.assertEqual(Friendship.objects.count(), 1)
        self.assertFalse(Friendship.objects.get().accepted)

    def test_accept_lists_both_users_and_prevents_new_request(self):
        self.send()
        relationship = Friendship.objects.get()
        self.client.force_login(self.bob)
        self.assertContains(self.action("accept", relationship), "alice")
        relationship.refresh_from_db()
        self.assertTrue(relationship.accepted)
        for user, other in [(self.alice, self.bob), (self.bob, self.alice)]:
            self.client.force_login(user)
            response = self.client.get(reverse("friends:index"))
            self.assertIn(other, response.context["friends"])
            self.assertContains(self.send(other.username), "You are already friends.")
        self.assertEqual(Friendship.objects.count(), 1)

    def test_decline_blocks_resending_until_seven_days_have_passed(self):
        declined_at = datetime(2026, 12, 8, 12, 30, tzinfo=UTC)
        with patch("django.utils.timezone.now", return_value=declined_at) as clock:
            self.client.force_login(self.alice)
            self.send()
            relationship = Friendship.objects.get()
            self.client.force_login(self.bob)
            self.assertContains(self.action("decline", relationship), "Friend request declined.")
            self.client.force_login(self.alice)

            can_resend_at = datetime(2026, 12, 15, 12, 30, tzinfo=UTC)
            clock.return_value = can_resend_at - timedelta(microseconds=1)
            response = self.send()
            self.assertContains(response, "You can send bob another request after Dec 15, 2026 at 12:30 UTC.")
            self.assertEqual(response.context["outgoing"], [])
            relationship.refresh_from_db()
            self.assertEqual(relationship.declined_at, declined_at)

            clock.return_value = can_resend_at
            response = self.send()
            self.assertContains(response, "Friend request sent.")
            self.assertEqual(response.context["outgoing"], [relationship])
            self.client.force_login(self.bob)
            response = self.client.get(reverse("friends:index"))
            self.assertEqual(response.context["incoming"], [relationship])

    def test_declined_request_is_hidden_and_cannot_be_acted_on(self):
        self.send()
        relationship = Friendship.objects.get()
        game = Game.objects.create(game_title="Adventure", game_description="Test game", game_rating=0)
        for user in (self.alice, self.bob):
            Catalog.objects.create(user=user, games=game, status=Catalog.Status.PLAYING)
        self.client.force_login(self.bob)
        self.assertContains(self.action("decline", relationship), "Friend request declined.")
        for action in ("accept", "decline"):
            self.assertEqual(self.action(action, relationship).status_code, 404)
        for user in (self.alice, self.bob):
            self.client.force_login(user)
            response = self.client.get(reverse("friends:index"))
            self.assertFalse(any(response.context[name] for name in ("incoming", "outgoing", "friends", "activity")))
        self.client.force_login(self.alice)
        self.assertEqual(self.action("cancel", relationship).status_code, 404)
        self.assertTrue(Friendship.objects.filter(pk=relationship.pk).exists())

    def test_recipient_who_declined_can_send_a_request_in_reverse(self):
        self.send()
        relationship = Friendship.objects.get()
        self.client.force_login(self.bob)
        self.action("decline", relationship)
        response = self.send("alice")
        self.assertContains(response, "Friend request sent.")
        self.assertEqual(response.context["outgoing"], [relationship])
        self.client.force_login(self.alice)
        response = self.client.get(reverse("friends:index"))
        self.assertEqual(response.context["incoming"], [relationship])
        self.assertContains(response, reverse("friends:accept", args=[relationship.pk]))

    def test_sender_can_cancel_then_send_again(self):
        response = self.send()
        relationship = Friendship.objects.get()
        cancel_url = reverse("friends:cancel", args=[relationship.pk])
        self.assertContains(response, f'<form method="post" action="{cancel_url}">')
        self.assertContains(self.action("cancel", relationship), "Friend request cancelled.")
        self.client.force_login(self.bob)
        response = self.client.get(reverse("friends:index"))
        self.assertEqual(response.context["incoming"], [])
        self.client.force_login(self.alice)
        self.assertContains(self.send(), "Friend request sent.")

    def test_recipient_stranger_and_friends_cannot_cancel(self):
        self.send()
        relationship = Friendship.objects.get()
        for user in (self.eve, self.bob):
            self.client.force_login(user)
            self.assertEqual(self.action("cancel", relationship).status_code, 404)
        self.action("accept", relationship)
        self.client.force_login(self.alice)
        self.assertEqual(self.action("cancel", relationship).status_code, 404)
        self.assertTrue(Friendship.objects.get().accepted)

    def test_either_friend_can_remove_and_both_lists_update(self):
        for remover in (self.alice, self.bob):
            with self.subTest(remover=remover.username):
                self.client.force_login(self.alice)
                self.send()
                relationship = Friendship.objects.get()
                self.client.force_login(self.bob)
                self.action("accept", relationship)
                self.client.force_login(remover)
                self.action("remove", relationship)
                self.assertFalse(Friendship.objects.exists())
                for user in (self.alice, self.bob):
                    self.client.force_login(user)
                    response = self.client.get(reverse("friends:index"))
                    self.assertEqual(list(response.context["friends"]), [])

    def test_only_recipient_can_respond_and_only_friends_can_remove(self):
        self.send()
        relationship = Friendship.objects.get()
        for user in (self.alice, self.eve):
            self.client.force_login(user)
            for action in ("accept", "decline", "remove"):
                self.assertEqual(self.action(action, relationship).status_code, 404)
        self.client.force_login(self.bob)
        self.assertEqual(self.action("remove", relationship).status_code, 404)
        self.action("accept", relationship)
        for action in ("accept", "decline"):
            self.assertEqual(self.action(action, relationship).status_code, 404)
        self.client.force_login(self.eve)
        self.assertEqual(self.action("remove", relationship).status_code, 404)
        self.assertTrue(Friendship.objects.get().accepted)

    def test_login_post_and_csrf_are_required(self):
        self.send()
        relationship = Friendship.objects.get()
        urls = [reverse("friends:send")] + [
            reverse(f"friends:{action}", args=[relationship.pk])
            for action in ("accept", "decline", "cancel", "remove")
        ]
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.bob)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(csrf_client.post(url).status_code, 403)
        self.client.logout()
        for url in urls + [reverse("friends:index")]:
            self.assertEqual(self.client.get(url).status_code, 302)
        for url in urls:
            self.assertEqual(self.client.post(url).status_code, 302)
        self.assertFalse(Friendship.objects.get().accepted)

    def test_missing_request_and_private_inbox(self):
        self.send()
        self.client.force_login(self.eve)
        response = self.client.get(reverse("friends:index"))
        self.assertEqual(list(response.context["incoming"]), [])
        self.assertEqual(list(response.context["outgoing"]), [])
        self.assertContains(response, "No friends yet")
        for action in ("accept", "decline", "remove"):
            self.assertEqual(self.client.post(reverse(f"friends:{action}", args=[999])).status_code, 404)

    def test_database_rejects_duplicate_reverse_and_self_relationships(self):
        self.send()
        for sender, recipient in [(self.alice, self.bob), (self.bob, self.alice), (self.alice, self.alice)]:
            with self.subTest(sender=sender.username, recipient=recipient.username):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Friendship.objects.create(sender=sender, recipient=recipient)

    def test_block_deletes_pending_accepted_or_declined_relationship_in_either_direction(self):
        other_pair = Friendship.objects.create(sender=self.alice, recipient=self.eve)
        states = [{"accepted": False}, {"accepted": True}, {"accepted": False, "declined_at": timezone.now()}]
        for sender, recipient in ((self.alice, self.bob), (self.bob, self.alice)):
            for state in states:
                with self.subTest(sender=sender.username, **state):
                    relationship = Friendship.objects.create(sender=sender, recipient=recipient, **state)
                    self.assertContains(self.action("block", self.bob), "Blocked bob.")
                    self.assertFalse(Friendship.objects.filter(pk=relationship.pk).exists())
                    self.assertTrue(Friendship.objects.filter(pk=other_pair.pk).exists())
                    self.action("unblock", self.bob)

    def test_block_is_idempotent_and_rejects_requests_in_both_directions(self):
        self.action("block", self.bob)
        self.action("block", self.bob)
        self.assertEqual(Block.objects.count(), 1)
        for sender, recipient in ((self.alice, self.bob), (self.bob, self.alice)):
            self.client.force_login(sender)
            form = self.send(recipient.username).context["form"]
            self.assertEqual(form.errors["username"], ["You can't send a friend request to this player."])
        self.assertFalse(Friendship.objects.exists())
        self.assertContains(self.client.get(reverse("friends:index")), "No blocked players.")

    def test_unblock_only_removes_the_signed_in_players_block(self):
        self.action("block", self.bob)
        self.client.force_login(self.bob)
        self.action("block", self.alice)
        self.assertContains(self.action("unblock", self.alice), "Unblocked alice.")
        form = self.send("alice").context["form"]
        self.assertIn("username", form.errors)
        self.client.force_login(self.alice)
        self.action("unblock", self.bob)
        self.client.force_login(self.bob)
        self.assertContains(self.send("alice"), "Friend request sent.")

    def test_accept_rejects_a_pending_request_if_a_block_exists(self):
        request = Friendship.objects.create(sender=self.bob, recipient=self.alice)
        for blocker, blocked in ((self.alice, self.bob), (self.bob, self.alice)):
            block = Block.objects.create(blocker=blocker, blocked=blocked)
            self.assertEqual(self.action("accept", request).status_code, 404)
            request.refresh_from_db()
            self.assertFalse(request.accepted)
            block.delete()

    def test_block_actions_require_login_post_and_csrf_and_reject_invalid_targets(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        for action in ("block", "unblock"):
            url = reverse(f"friends:{action}", args=[self.bob.pk])
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(csrf_client.post(url).status_code, 403)
            for invalid_id in (self.alice.pk, 999):
                self.assertEqual(self.client.post(reverse(f"friends:{action}", args=[invalid_id])).status_code, 404)
            self.assertEqual(Client().post(url).status_code, 302)

    def test_database_rejects_duplicate_and_self_blocks(self):
        Block.objects.create(blocker=self.alice, blocked=self.bob)
        for blocked in (self.bob, self.alice):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Block.objects.create(blocker=self.alice, blocked=blocked)


class FriendActivityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.viewer, cls.bob, cls.carol, cls.stranger = [
            User.objects.create_user(username=name, email=f"{name}@example.com")
            for name in ("viewer", "bob", "carol", "stranger")
        ]

    def setUp(self):
        self.client.force_login(self.viewer)

    def entry(self, user, title, status=Catalog.Status.PLAYING, igdb_id=None):
        game = Game.objects.create(game_title=title, game_description="Test game", game_rating=0, igdb_id=igdb_id)
        return Catalog.objects.create(user=user, games=game, status=status)

    def test_shows_multiple_games_and_friends_in_both_directions(self):
        Friendship.objects.create(sender=self.viewer, recipient=self.bob, accepted=True)
        Friendship.objects.create(sender=self.carol, recipient=self.viewer, accepted=True)
        entries = [
            self.entry(self.bob, "First adventure", igdb_id=101),
            self.entry(self.bob, "Second adventure", igdb_id=102),
            self.entry(self.carol, "Third adventure", igdb_id=103),
        ]
        response = self.client.get(reverse("friends:index"))
        self.assertContains(response, "Friends are playing")
        self.assertEqual(list(response.context["activity"]), entries)
        for entry in entries:
            self.assertContains(response, entry.games.game_title)
            self.assertContains(response, reverse("game_details", args=[entry.games.igdb_id]))
        self.assertNotContains(response, "No friend activity yet.")

    def test_excludes_pending_requests_strangers_self_and_other_statuses(self):
        Friendship.objects.create(sender=self.viewer, recipient=self.bob, accepted=True)
        for sender, recipient in [(self.viewer, self.carol), (self.stranger, self.viewer)]:
            relationship = Friendship.objects.create(sender=sender, recipient=recipient)
            self.entry(relationship.sender if recipient == self.viewer else recipient, "Pending game")
        outsider = get_user_model().objects.create_user(username="outsider", email="outsider@example.com")
        self.entry(outsider, "Stranger game")
        self.entry(self.viewer, "Own game")
        for status in Catalog.Status:
            if status != Catalog.Status.PLAYING:
                self.entry(self.bob, f"Hidden {status}", status=status)
        response = self.client.get(reverse("friends:index"))
        self.assertEqual(list(response.context["activity"]), [])
        for title in ("Pending game", "Stranger game", "Own game", "Hidden"):
            self.assertNotContains(response, title)
        self.assertContains(response, "No friend activity yet.")
        self.assertContains(response, 'href="#add-friend-heading"')

    def test_no_friends_shows_add_friends_prompt(self):
        response = self.client.get(reverse("friends:index"))
        self.assertContains(response, "No friend activity yet.")
        self.assertContains(response, 'href="#add-friend-heading"')

    def test_activity_disappears_after_either_friend_removes_relationship(self):
        self.entry(self.bob, "Removed activity")
        for remover in (self.viewer, self.bob):
            with self.subTest(remover=remover.username):
                relationship = Friendship.objects.create(sender=self.viewer, recipient=self.bob, accepted=True)
                self.client.force_login(self.viewer)
                self.assertContains(self.client.get(reverse("friends:index")), "Removed activity")
                self.client.force_login(remover)
                self.client.post(reverse("friends:remove", args=[relationship.pk]))
                self.client.force_login(self.viewer)
                self.assertNotContains(self.client.get(reverse("friends:index")), "Removed activity")

    def test_status_change_removes_game_from_activity(self):
        Friendship.objects.create(sender=self.viewer, recipient=self.bob, accepted=True)
        entry = self.entry(self.bob, "Finished adventure")
        self.assertContains(self.client.get(reverse("friends:index")), "Finished adventure")
        entry.status = Catalog.Status.COMPLETED
        entry.save(update_fields=["status"])
        response = self.client.get(reverse("friends:index"))
        self.assertNotContains(response, "Finished adventure")
        self.assertContains(response, "No friend activity yet.")

    def test_game_without_igdb_id_shows_title_without_broken_link(self):
        Friendship.objects.create(sender=self.viewer, recipient=self.bob, accepted=True)
        self.entry(self.bob, "Local game")
        self.assertContains(self.client.get(reverse("friends:index")), "Local game")


@override_settings(CACHES=LOCAL_CACHE, RATE_LIMIT_ENABLED=True)
@patch("games.limits.time.time", return_value=1_000_000.0)  # one rate-limit window for the whole test
class FriendRequestLimitTests(TestCase):
    """
    The friend form says whether a username exists, so a player can only send so many requests a minute
    """

    def test_friend_requests_are_rate_limited(self, _time):
        alice = get_user_model().objects.create_user(username="alice", email="alice@example.com")
        get_user_model().objects.create_user(username="bob", email="bob@example.com")
        self.client.force_login(alice)
        for n in range(FRIEND_REQUESTS_PER_MINUTE):
            self.client.post(reverse("friends:send"), {"username": f"nobody{n}"})
        response = self.client.post(reverse("friends:send"), {"username": "bob"})
        self.assertEqual(response.status_code, 429)
        self.assertFalse(Friendship.objects.exists())

    def test_block_and_unblock_share_the_limit(self, _time):
        """Both name the player behind an id, so walking ids is limited the same way"""
        alice = get_user_model().objects.create_user(username="alice", email="alice@example.com")
        bob = get_user_model().objects.create_user(username="bob", email="bob@example.com")
        self.client.force_login(alice)
        for _ in range(FRIEND_REQUESTS_PER_MINUTE):
            self.client.post(reverse("friends:unblock", args=[bob.pk]))
        self.assertEqual(self.client.post(reverse("friends:block", args=[bob.pk])).status_code, 429)
        self.assertFalse(Block.objects.exists())
