Feature: A voice note is transcribed by the provider its chat chose, and Wit takes over when Groq fails
  The rule lives in ADR-003.

  Scenario: Wit transcribes a free speaker's voice note
    Given a private chat in "ru"
    And Wit hears "привет из сценария"
    When the speaker sends a voice note
    Then the bot replies "привет из сценария"
    And Wit is counted once for "ru"
    And the speaker is charged 1 token

  Scenario: Groq transcribes without a language hint
    Given a private chat in "ru"
    And the speaker is a tester
    And the chat chose Groq
    And Groq hears "hola, привет"
    When the speaker sends a voice note
    Then the bot replies "hola, привет"
    And Groq was asked without a language
    And Groq is counted for 5 seconds
    And Wit is not asked

  Scenario Outline: Wit takes over when Groq fails with <failure>
    Given a private chat in "ru"
    And the speaker is a tester
    And the chat chose Groq
    And Groq fails with <failure>
    And Wit hears "привет"
    When the speaker sends a voice note
    Then the bot replies "привет" and notes "whisper-large-v3-turbo недоступен, использовался резервный"
    And Wit is counted once for "ru"
    And Groq is not counted
    And the log says at WARNING "Groq unavailable"

    Examples:
      | failure         |
      | a rate limit    |
      | a server error  |
      | a timeout       |
      | a network error |

  Scenario: An empty answer from Groq is not a failure
    Given a private chat in "ru"
    And the speaker is a tester
    And the chat chose Groq
    And Groq hears nothing
    When the speaker sends a voice note
    Then the bot does not reply
    And Wit is not asked

  Scenario: The speaker is told when Wit cannot take over either
    Given a private chat in "ru"
    And the speaker is a tester
    And the chat chose Groq
    And Groq fails with a rate limit
    And Wit has used its monthly limit for "ru"
    When the speaker sends a voice note
    Then the bot replies "Сервис транскрипции временно недоступен. Попробуйте позже."
    And Wit is not asked
    And the log says at INFO "Refused a voice note in chat 555: NO_PROVIDER"

  Scenario Outline: The speaker is told when Wit fails after Groq, with <failure>
    Given a private chat in "ru"
    And the speaker is a tester
    And the chat chose Groq
    And Groq fails with a rate limit
    And Wit fails with <failure>
    When the speaker sends a voice note
    Then the bot replies "Сервис транскрипции временно недоступен. Попробуйте позже."
    And the log says at WARNING "Wit unavailable"
    And no update failed

    Examples:
      | failure         |
      | a server error  |
      | a network error |

  Scenario: A free speaker is told when Wit fails
    Given a private chat in "ru"
    And Wit fails with a server error
    When the speaker sends a voice note
    Then the bot replies "Сервис транскрипции временно недоступен. Попробуйте позже."
    And Groq is not asked
    And no update failed

  Scenario: Groq takes over when Wit fails for a speaker off the free plan
    Given a private chat in "ru"
    And the speaker is a tester
    And Wit fails with a network error
    And Groq hears "привет"
    When the speaker sends a voice note
    Then the bot replies "привет"
    And Groq is counted for 5 seconds

  Scenario: A free speaker in a chat that chose Groq is transcribed by Wit
    Given a private chat in "ru"
    And the chat chose Groq
    And Wit hears "привет"
    When the speaker sends a voice note
    Then the bot replies "привет"
    And Groq is not asked
