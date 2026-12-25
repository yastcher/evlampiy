Feature: No refusal, dropped update or failed update goes unrecorded
  The rule lives in the spec "Groq without a language hint, Wit when Groq fails, and group
  settings that answer", decision D7.

  Scenario: A voice note from another bot is dropped and recorded
    Given a group chat in "ru"
    And the sender is another bot
    When the speaker sends a voice note
    Then the bot does not reply
    And the log says at INFO "Dropped an update from a bot sender"

  Scenario: A refused voice note is recorded
    Given a private chat in "ru"
    And the speaker is blocked
    When the speaker sends a voice note
    Then the bot replies "Вы заблокированы и не можете использовать бота."
    And the log says at INFO "Refused a voice note in chat 555: BLOCKED"

  Scenario: A failed update is recorded and the speaker hears about it
    Given a private chat in "ru"
    And Telegram fails to hand over the voice file
    When the speaker sends a voice note
    Then the bot replies "Что-то пошло не так, попробуйте ещё раз."
    And the log says at ERROR "Update failed"

  Scenario: A failed update in a group's reply thread is answered in the chat, not in a topic
    Given a group chat in "ru"
    And the speaker writes in a reply thread
    And Telegram fails to hand over the voice file
    When the speaker sends a voice note
    Then the bot replies "Что-то пошло не так, попробуйте ещё раз." outside any topic
