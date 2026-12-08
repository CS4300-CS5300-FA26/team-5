Feature: Block players
  Background:
    Given I am logged in

  Scenario: Block a player who sent me a request
    Given "bob" sent me a friend request
    When I block "bob"
    Then the request is gone
    And "bob" is listed under my blocked players

  Scenario: A blocked player can't send requests
    Given I blocked "bob"
    When "bob" sends me a friend request
    Then "bob" is told the request can't be sent
    And I have no request from "bob"

  Scenario: Blocking a friend removes the friendship
    Given "bob" is my friend
    When I block "bob"
    Then "bob" is not on my friends list
    And I am not on "bob"'s friends list

  Scenario: Unblock a player
    Given I blocked "bob"
    When I unblock "bob"
    Then "bob" can send me a friend request again
