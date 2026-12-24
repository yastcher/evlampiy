Feature: A group's settings are changed by its admins, and anyone else is told so
  The rule lives in ADR-004.

  Scenario: A group admin opens the settings
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker sends "/settings"
    Then the bot shows the settings hub

  Scenario: An anonymous admin opens the settings
    Given a group chat in "ru"
    And the speaker writes as the group
    When the speaker sends "/settings"
    Then the bot shows the settings hub

  Scenario: A member is told that only the group's admins change its settings
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker sends "/settings"
    Then the bot replies "Настройки группы меняют только её админы."
    And the log says at INFO "Refused /settings"

  Scenario: The speaker is told when Telegram does not say who they are
    Given a group chat in "ru"
    And Telegram cannot tell the speaker's status
    When the speaker sends "/settings"
    Then the bot replies "Не удалось проверить права в группе, попробуйте ещё раз."

  Scenario: A member cannot press the admin's buttons
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker presses "set_prov_groq"
    Then the bot alerts "Настройки группы меняют только её админы."
    And the group's provider is not set

  Scenario: A member cannot set the group's GPT trigger
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker presses "hub_gpt_command"
    And the speaker sends "hey bot"
    Then the bot alerts "Настройки группы меняют только её админы."
    And the group's GPT trigger is unchanged

  Scenario: A voice note sent as the group is refused with a hint
    Given a group chat in "ru"
    And the speaker writes as the group
    When the speaker sends a voice note
    Then the bot replies "Голосовые от имени группы не расшифровываются: выключите «Оставаться анонимным» в правах админа."
