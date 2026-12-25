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
    And the log says at INFO "Refused '/settings'"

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

  Scenario: A trigger typed after the admin rights are gone is refused, and the log keeps no word of it
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses "hub_gpt_command"
    And the speaker stops being an admin of the group
    And the speaker sends "Евлампий"
    Then the bot replies "Please enter your command for GPT:" and then "Настройки группы меняют только её админы."
    And the group's GPT trigger is unchanged
    And the log says at INFO "Refused a text message"
    And the log never mentions "Евлампий"

  Scenario: A forged button refused to a member cannot add a line of its own to the log
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker presses a forged "set_prov_groq" button that breaks the log line
    Then the bot alerts "Настройки группы меняют только её админы."
    And every log record stays on one line

  Scenario: A forged language button cannot add a line of its own to the log
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses a forged "set_lang_en" button that breaks the log line
    Then every log record stays on one line

  Scenario: A voice note sent as the group is refused with a hint
    Given a group chat in "ru"
    And the speaker writes as the group
    When the speaker sends a voice note
    Then the bot replies "Голосовые от имени группы не расшифровываются: выключите «Оставаться анонимным» в правах админа."
    And the log says at INFO "Refused a voice note in chat -1001234567890: sent as the group"

  Scenario: A question to GPT sent as the group is refused with a hint
    Given a group chat in "ru"
    And the speaker writes as the group
    When the speaker sends "/evlampiy hello"
    Then the bot replies "Вопросы к GPT от имени группы не принимаются: выключите «Оставаться анонимным» в правах админа."

  Scenario: A message sent as a channel is dropped and recorded
    Given a group chat in "ru"
    And the speaker writes as a channel
    When the speaker sends "/settings"
    Then the bot does not reply
    And the log says at INFO "Dropped an update from a bot sender"

  Scenario Outline: An old button of the speaker's own settings in a group points to the private chat
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses "<button>"
    Then the bot alerts "Очистка текста и заметки Obsidian настраиваются в личном чате с ботом."
    And no update failed

    Examples:
      | button                 |
      | hub_toggle_cleanup     |
      | hub_toggle_obsidian    |
      | hub_setup_obsidian_git |

  Scenario Outline: The speaker's account in a group points to the private chat
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker sends "<command>"
    Then the bot replies "Эта команда работает только в личном чате с ботом."

    Examples:
      | command          |
      | /account         |
      | /link_whatsapp   |
      | /unlink_whatsapp |
      | /balance         |
      | /mystats         |
      | /buy             |

  Scenario Outline: An old button of the speaker's account in a group points to the private chat
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker presses "<button>"
    Then the bot alerts "Эта команда работает только в личном чате с ботом."
    And the bot sends no invoice
    And no update failed

    Examples:
      | button      |
      | hub_balance |
      | hub_mystats |
      | hub_buy     |
      | buy_pkg_0   |

  Scenario: A payment in the private chat confirms the tokens and the balance
    Given a private chat in "ru"
    When the speaker pays the "buy_tokens_1" invoice
    Then the bot confirms 30 tokens and a balance of 40

  Scenario: A payment for an invoice sent to a group before confirms the tokens without the balance
    Given a group chat in "ru"
    When the speaker pays the "buy_tokens_1" invoice
    Then the bot confirms 30 tokens without the balance

  Scenario: The group's hub leaves cleanup and notes to the private chat
    Given a group chat in "ru"
    And the speaker is an admin of the group
    And the speaker is a tester
    When the speaker sends "/settings"
    Then the bot shows the settings hub without "hub_toggle_cleanup"
    And the hub says "Очистка текста и заметки Obsidian настраиваются в личном чате с ботом."

  Scenario: A free admin finds the provider in the group's hub
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker sends "/settings"
    Then the bot shows the settings hub with "hub_provider"

  Scenario: A group's provider menu says whom Groq reaches
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses "hub_provider"
    Then the menu says "Groq действует на всех, кто не на бесплатном тарифе; на бесплатном — Wit."

  Scenario: A free admin cannot choose Groq for the group
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses "set_prov_groq"
    Then the bot alerts "Выбрать Groq может админ с платным тарифом."
    And the group's provider is not set

  Scenario: A tester admin chooses Groq for the group
    Given a group chat in "ru"
    And the speaker is an admin of the group
    And the speaker is a tester
    When the speaker presses "set_prov_groq"
    Then the group's provider is "groq"

  Scenario: Obsidian is set up in the private chat
    Given a group chat in "ru"
    And the speaker is an admin of the group
    When the speaker sends "/obsidian"
    Then the bot replies "Очистка текста и заметки Obsidian настраиваются в личном чате с ботом."

  Scenario: The bot's admin commands stay out of groups
    Given a group chat in "ru"
    And the speaker is the bot's admin
    When the speaker sends "/stats"
    Then the bot replies "Эта команда работает только в личном чате с ботом."

  Scenario: Anyone else's admin command in a group gets nothing
    Given a group chat in "ru"
    And the speaker is a member of the group
    When the speaker sends "/stats"
    Then the bot does not reply

  Scenario: A reply stays in the forum topic of the voice note
    Given a forum group chat in "ru"
    And Wit hears "привет"
    When the speaker sends a voice note
    Then the bot replies "привет" in the topic

  Scenario: A GPT trigger asked for in a forum topic is taken in that topic
    Given a forum group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses "hub_gpt_command"
    And the speaker sends "hey bot"
    Then the group's GPT trigger is "hey bot"

  Scenario: A message in another forum topic does not become the GPT trigger
    Given a forum group chat in "ru"
    And the speaker is an admin of the group
    When the speaker presses "hub_gpt_command"
    And the speaker goes to another topic
    And the speaker sends "hey bot"
    Then the group's GPT trigger is unchanged
