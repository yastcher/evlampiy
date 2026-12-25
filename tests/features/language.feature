Feature: A private chat starts in its person's Telegram language
  The rule lives in ADR-006.

  Scenario Outline: A newcomer with Telegram in "<telegram>" gets the bot in "<language>"
    Given a private chat with no language chosen
    And the speaker's Telegram is in "<telegram>"
    When the speaker sends "/start"
    Then the chat's language is "<language>"
    And the bot greets the speaker in "<language>"

    Examples:
      | telegram | language |
      | en       | en       |
      | ru       | ru       |
      | es-419   | es       |
      | de       | de       |
      | DE-AT    | de       |
      | pt-br    | en       |
      | uk       | en       |

  Scenario: A newcomer's first voice note goes to Wit in their Telegram language
    Given a private chat with no language chosen
    And the speaker's Telegram is in "de"
    And Wit hears "hallo aus dem Szenario"
    When the speaker sends a voice note
    Then the bot replies "hallo aus dem Szenario"
    And Wit listens in "de"
    And the chat's language is "de"

  Scenario: A newcomer whose first move is a button press gets their Telegram language
    Given a private chat with no language chosen
    And the speaker's Telegram is in "es"
    When the speaker presses "hub_language"
    Then the chat's language is "es"

  Scenario: A person who used the bot before without choosing a language gets their Telegram language
    Given a private chat with no language chosen
    And the speaker used the bot before and set the GPT trigger "hey bot"
    And the speaker's Telegram is in "en"
    When the speaker sends "/start"
    Then the chat's language is "en"
    And the bot greets the speaker in "en"
    And the chat's GPT trigger is still "hey bot"

  Scenario: A chosen language stays whatever the speaker's Telegram is in
    Given a private chat in "ru"
    And the speaker's Telegram is in "en"
    When the speaker sends "/start"
    Then the chat's language is "ru"
    And the bot greets the speaker in "ru"

  Scenario: Telegram sending no language leaves the chat on the bot's default
    Given a private chat with no language chosen
    When the speaker sends "/start"
    Then the chat has no language chosen
    And the speaker has no settings of their own
    And the bot greets the speaker in "ru"

  Scenario: A voice note in a group writes no language, neither the group's nor its speaker's
    Given a group chat with no language chosen
    And the speaker's Telegram is in "es"
    And Wit hears "привет из группы"
    When the speaker sends a voice note
    Then the bot replies "привет из группы"
    And Wit listens in "ru"
    And the chat has no language chosen
    And the speaker has no settings of their own
