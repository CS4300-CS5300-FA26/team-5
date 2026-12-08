@fake_igdb
Feature: AI recommendations

  Background:
    Given I am logged in

  Scenario: Enough ratings
    Given I have rated at least 3 games
    When I open Recommendations
    Then I see up to 10 picks, each with a written reason

  Scenario: Hallucinated title
    Given the AI suggests a title that is not in IGDB
    When results are prepared
    Then that title is dropped before I see it

  Scenario: Open a pick
    Given a recommendation is shown
    When I click it
    Then it opens a real game detail page

  Scenario: Too few ratings
    Given I have rated fewer than 3 games
    When I open Recommendations
    Then I am prompted to rate more games first
