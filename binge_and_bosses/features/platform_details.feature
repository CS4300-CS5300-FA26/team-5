@fake_igdb
Feature: Platform details

  Scenario: Open a platform from a search result
    Given search results are on the screen
    When I click a game's platform
    Then I see that platform's details
