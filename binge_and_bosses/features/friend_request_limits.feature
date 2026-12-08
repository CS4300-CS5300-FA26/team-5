Feature: Friend request limits
  Background:
    Given I am logged in

  Scenario: Cancel a sent request
    Given I sent a friend request to "bob"
    When I cancel it
    Then "bob" no longer has a request from me

  Scenario: Wait after a decline
    Given "bob" declined my friend request
    When I send "bob" another request
    Then I am told when I can send one again
    And "bob" has no new request

  Scenario: The player who declined can still add the sender
    Given I declined a friend request from "bob"
    When I send "bob" a friend request
    Then "bob" sees my request
