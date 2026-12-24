Feature: A voice note is transcribed by the provider its chat chose

  Scenario: Wit transcribes a free speaker's voice note
    Given a private chat in "ru"
    And Wit hears "привет из сценария"
    When the speaker sends a voice note
    Then the bot replies "привет из сценария"
    And Wit is counted once for "ru"
