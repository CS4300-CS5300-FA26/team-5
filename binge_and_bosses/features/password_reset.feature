# Issue #123: Password reset (added in #119)
# As a returning player who forgot my password, I want to reset it by email,
# so that I can get back into my library.

Feature: Reset a forgotten password

  Scenario: Reset the password from the emailed link
    Given I have a registered account
    When I follow the "Forgot password?" link on the login page
    And I ask for a reset link for my email
    Then I get one email with a reset link
    When I open the emailed link and set a new password
    Then I can log in with the new password
    And I can't log in with the old password

  Scenario: Email that isn't registered
    Given I have a registered account
    When I ask for a reset link for an email that isn't registered
    Then no email is sent
    And I see the same page as for a registered email

  Scenario: Link that was already used
    Given I have a registered account
    And I have reset my password with the emailed link
    When I open the emailed link again
    Then I see "Link Expired"

  Scenario: Link older than an hour
    Given I have a registered account
    And I asked for a reset link more than an hour ago
    When I open the emailed link
    Then I see "Link Expired"
