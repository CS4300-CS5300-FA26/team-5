from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from games.limits import over_limit, too_many_requests
from games.models import Catalog

from .forms import FriendRequestForm
from .models import Block, Friendship

# Friend requests a player can send a minute. The form says whether a username exists, and the
# sent list would show it anyway, so a limit is what stops a script from listing every player.
FRIEND_REQUESTS_PER_MINUTE = 20


def _block_exists(first_id, second_id):
    return Block.objects.filter(
        Q(blocker_id=first_id, blocked_id=second_id) | Q(blocker_id=second_id, blocked_id=first_id)
    ).exists()


def _lock_pair(first_id, second_id):
    # Send and block take the same lock even when no friendship row exists yet.
    users = get_user_model().objects.select_for_update().only("pk")
    get_object_or_404(users, pk=min(first_id, second_id))


def friends_page(request, form=None):
    relationships = (
        Friendship.objects.filter(Q(sender=request.user) | Q(recipient=request.user))
        .select_related("sender__profile", "recipient__profile")
        .order_by("pk")
    )

    accepted, incoming, outgoing = [], [], []
    for relationship in relationships:
        is_sender = relationship.sender_id == request.user.pk
        relationship.other = relationship.recipient if is_sender else relationship.sender
        if relationship.accepted:
            accepted.append(relationship)
        elif relationship.recipient_id == request.user.pk:
            incoming.append(relationship)
        else:
            outgoing.append(relationship)
    activity = (
        Catalog.objects.filter(
            user_id__in=[row.other.pk for row in accepted],
            status=Catalog.Status.PLAYING,
        )
        .select_related("user__profile", "games")
        .order_by("user__username", "games__game_title", "pk")
    )
    return render(
        request,
        "friends/index.html",
        {
            "form": form if form is not None else FriendRequestForm(),
            "relationships": accepted,
            "friends": [row.other for row in accepted],
            "incoming": incoming,
            "outgoing": outgoing,
            "activity": activity,
            "blocks": Block.objects.filter(blocker=request.user)
            .select_related("blocked__profile")
            .order_by("blocked__username"),
        },
    )


@login_required
def index(request):
    return friends_page(request)


@login_required
@require_POST
@transaction.atomic
def send(request):
    if over_limit(request, "friend_request", FRIEND_REQUESTS_PER_MINUTE):
        return too_many_requests(request)
    form = FriendRequestForm(request.POST)
    if not form.is_valid():
        return friends_page(request, form)
    recipient = get_user_model().objects.filter(username=form.cleaned_data["username"]).first()
    if recipient is None:
        form.add_error("username", "No player with that username")
    elif recipient == request.user:
        form.add_error("username", "You cannot add yourself.")
    else:
        _lock_pair(request.user.pk, recipient.pk)
        if _block_exists(request.user.pk, recipient.pk):
            form.add_error("username", "You can't send a friend request to this player.")
            return friends_page(request, form)
        pair = Q(sender=request.user, recipient=recipient) | Q(sender=recipient, recipient=request.user)
        relationship = Friendship.objects.filter(pair).first()
        if relationship is None:
            try:
                with transaction.atomic():
                    Friendship.objects.create(sender=request.user, recipient=recipient)
            except IntegrityError:
                # Another request for this pair may have won the race.
                relationship = Friendship.objects.filter(pair).first()
                if relationship is None:
                    raise
            else:
                messages.success(request, "Friend request sent.")
                return redirect("friends:index")
        messages.info(
            request, "You are already friends." if relationship.accepted else "A request is already pending."
        )
        return redirect("friends:index")
    return friends_page(request, form)


@login_required
@require_POST
def accept(request, pk):
    with transaction.atomic():
        relationship = get_object_or_404(
            Friendship.objects.select_for_update(), pk=pk, recipient=request.user, accepted=False
        )
        if _block_exists(request.user.pk, relationship.sender_id):
            raise Http404
        relationship.accepted = True
        relationship.save(update_fields=["accepted"])
    messages.success(request, "Friend request accepted.")
    return redirect("friends:index")


@login_required
@require_POST
def decline(request, pk):
    with transaction.atomic():
        relationship = get_object_or_404(
            Friendship.objects.select_for_update(), pk=pk, recipient=request.user, accepted=False
        )
        relationship.delete()
    messages.success(request, "Friend request declined.")
    return redirect("friends:index")


@login_required
@require_POST
def remove(request, pk):
    with transaction.atomic():
        relationship = get_object_or_404(
            Friendship.objects.select_for_update().filter(Q(sender=request.user) | Q(recipient=request.user)),
            pk=pk,
            accepted=True,
        )
        relationship.delete()
    messages.success(request, "Friend removed.")
    return redirect("friends:index")


@login_required
@require_POST
def block(request, user_id):
    player = get_object_or_404(get_user_model().objects.exclude(pk=request.user.pk), pk=user_id)
    with transaction.atomic():
        _lock_pair(request.user.pk, player.pk)
        Block.objects.get_or_create(blocker=request.user, blocked=player)
        Friendship.objects.filter(
            Q(sender=request.user, recipient=player) | Q(sender=player, recipient=request.user)
        ).delete()
    messages.success(request, f"Blocked {player.username}.")
    return redirect("friends:index")


@login_required
@require_POST
def unblock(request, user_id):
    player = get_object_or_404(get_user_model().objects.exclude(pk=request.user.pk), pk=user_id)
    Block.objects.filter(blocker=request.user, blocked=player).delete()
    messages.success(request, f"Unblocked {player.username}.")
    return redirect("friends:index")
