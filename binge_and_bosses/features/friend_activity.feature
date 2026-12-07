# Story 11 / issue #18.
Feature: Friend activity
  Background:
    Given I am logged in

  Scenario: Friends are playing games
    Given I have friends with games marked "Playing"
    When I open the "Friends" page
    Then I see each friend's current games

  Scenario: No friends yet
    Given I have no friends
    When I open the "Friends" page
    Then I see a prompt to add friends instead of an empty list

  Scenario: No friends are playing anything
    Given I have friends with no games marked "Playing"
    When I open the "Friends" page
    Then I see a prompt to add friends instead of an empty list
