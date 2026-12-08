@fake_igdb
Feature: Platform details

  Scenario: Open a platform from a search result
    Given search results are on the screen
    When I click a game's platform
    Then I see that platform's details

  Scenario: Open a platform from the extra tags
    Given the search finds a game with four platforms
    And search results are on the screen
    When I expand the extra platform tags
    And I open the revealed platform
    Then I see the Nintendo Switch platform page

  Scenario: See popular games on a platform page
    Given search results are on the screen
    When I click a game's platform
    Then I see popular games on that platform
