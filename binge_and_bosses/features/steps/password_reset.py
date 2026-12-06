"""
Steps for resetting a forgotten password by email (#123).
Reset emails send right away in scenarios (see environment.py), so steps read them from mail.outbox.
"""

import re
from datetime import datetime, timedelta
from unittest.mock import patch

from behave import given, when, then
from bs4 import BeautifulSoup
from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.urls import reverse

from accounts import log_in, is_logged_in
from common import PASSWORD

NEW_PASSWORD = "N3wBacklog!77"
UNKNOWN_EMAIL = "nobody@example.com"


def request_reset(context, email):
    return context.test.client.post(reverse("password_reset"), {"email": email}, follow=True)


def emailed_link_path(context):
    """
    The path of the reset link in the only email sent
    """
    context.test.assertEqual(len(mail.outbox), 1)
    match = re.search(r"https?://[^/\s]+(/\S+)", mail.outbox[0].body)
    context.test.assertIsNotNone(match, "No reset link in the email")
    return match.group(1)


def set_new_password(context, link_path):
    # The emailed link redirects to the set-password page, which posts back to itself
    form_page = context.test.client.get(link_path, follow=True)
    context.test.assertTrue(form_page.context["validlink"], "The emailed link isn't valid")
    response = context.test.client.post(
        form_page.request["PATH_INFO"],
        {
            "new_password1": NEW_PASSWORD,
            "new_password2": NEW_PASSWORD,
        },
    )
    context.test.assertRedirects(response, reverse("password_reset_complete"), fetch_redirect_response=False)


@when('I follow the "Forgot password?" link on the login page')
def follow_forgot_password_link(context):
    login_page = context.test.client.get(reverse("login"))
    link = BeautifulSoup(login_page.content, "html.parser").find("a", string="Forgot password?")
    context.test.assertIsNotNone(link, 'No "Forgot password?" link on the login page')
    context.response = context.test.client.get(link["href"])
    context.test.assertTemplateUsed(context.response, "registration/password_reset_form.html")


@when("I ask for a reset link for my email")
def ask_for_reset_link(context):
    context.response = request_reset(context, context.user.email)


@when("I ask for a reset link for an email that isn't registered")
def ask_for_reset_link_unknown_email(context):
    context.response = request_reset(context, UNKNOWN_EMAIL)


@then("I get one email with a reset link")
def one_email_with_link(context):
    context.test.assertEqual(mail.outbox[0].to, [context.user.email])
    context.link_path = emailed_link_path(context)


@when("I open the emailed link and set a new password")
def open_link_and_set_password(context):
    set_new_password(context, context.link_path)


@given("I have reset my password with the emailed link")
def reset_password_with_link(context):
    request_reset(context, context.user.email)
    context.link_path = emailed_link_path(context)
    set_new_password(context, context.link_path)


@given("I asked for a reset link more than an hour ago")
def asked_for_link_over_an_hour_ago(context):
    # The token in the link records when it was made, so make it in the past
    past = datetime.now() - timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
    with patch.object(PasswordResetTokenGenerator, "_now", return_value=past):
        request_reset(context, context.user.email)
    context.link_path = emailed_link_path(context)


@when("I open the emailed link")
@when("I open the emailed link again")
def open_emailed_link(context):
    context.response = context.test.client.get(context.link_path, follow=True)


@then("I can log in with the new password")
def log_in_with_new_password(context):
    response = log_in(context, context.user.username, NEW_PASSWORD)
    context.test.assertRedirects(response, reverse("library"), fetch_redirect_response=False)
    context.test.assertEqual(int(context.test.client.session["_auth_user_id"]), context.user.pk)


@then("I can't log in with the old password")
def cannot_log_in_with_old_password(context):
    context.test.client.logout()
    log_in(context, context.user.username, PASSWORD)
    context.test.assertFalse(is_logged_in(context))


@then("no email is sent")
def no_email_sent(context):
    context.test.assertEqual(len(mail.outbox), 0)


@then("I see the same page as for a registered email")
def same_page_as_registered_email(context):
    registered = request_reset(context, context.user.email)
    context.test.assertEqual(registered.redirect_chain, context.response.redirect_chain)
    context.test.assertEqual(registered.content, context.response.content)
