Feature: Every request sent to Wit counts against its monthly limit
  The rule lives in ADR-005.

  Scenario: Every request Wit is sent is counted, an empty answer too
    Given a private chat in "ru"
    And the speaker is a tester
    And the chat chose Groq
    And Groq fails with a server error
    And the voice note lasts 39 seconds
    When the speaker sends a voice note
    Then the bot does not reply
    And Wit is counted 2 times for "ru"

  Scenario: Silence costs the speaker nothing, while Wit's request is counted
    Given a private chat in "ru"
    When the speaker sends a voice note
    Then the bot does not reply
    And the speaker is not charged
    And Wit is counted once for "ru"

  Scenario Outline: The request Wit fails on is counted, and the ones after it go back, with <failure>
    Given a private chat in "ru"
    And the voice note lasts 50 seconds
    And Wit answers once, then fails with <failure>
    When the speaker sends a voice note
    Then the bot replies "Сервис транскрипции временно недоступен. Попробуйте позже."
    And Wit is counted 2 times for "ru"
    And the speaker is not charged

    Examples:
      | failure         |
      | a server error  |
      | a network error |

  Scenario: A voice note goes to Wit only when all its requests fit under the monthly limit
    Given a private chat in "ru"
    And Wit has room for one more request in "ru"
    And the voice note lasts 39 seconds
    When the speaker sends a voice note
    Then the bot replies "Сервис транскрипции временно недоступен. Попробуйте позже."
    And Wit is not asked

  Scenario: A voice note that does not fit under Wit's limit goes to Groq off the free plan
    Given a private chat in "ru"
    And the speaker is a tester
    And Wit has room for one more request in "ru"
    And the voice note lasts 39 seconds
    And Groq hears "привет"
    When the speaker sends a voice note
    Then the bot replies "привет"
    And Wit is not asked
    And Groq is counted for 39 seconds

  Scenario: The bot's admin is warned that Wit is spent, when silence took its last request too
    Given a private chat in "ru"
    And the speaker is the bot's admin
    And Wit has room for one more request in "ru"
    When the speaker sends a voice note
    Then the bot's admin is warned that Wit's requests in "ru" are spent
