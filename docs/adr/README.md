# Architecture decisions

A decision that is still in force and has a reason is written here, one file per
decision: `ADR-NNN-<the-decision-as-a-phrase>.md`. Specs in `docs/spec/` describe their own
day; this folder describes what holds now.

Sections: Status (the date and the files that implement it), Context, Decision, Why,
Consequences. A decision that changes keeps its text and gains a dated line,
"Now (date): …", or a new ADR that names the old one.

- [ADR-001](ADR-001-whatsapp-is-the-linked-telegram-account.md) — WhatsApp is the linked Telegram account.
- [ADR-002](ADR-002-pii-is-masked-where-each-llm-client-hands-a-request-to-providers.md) — PII is masked where each LLM client hands a request to its providers.
- [ADR-003](ADR-003-groq-transcribes-without-a-language-hint-and-wit-takes-over-when-it-fails.md) — Groq transcribes without a language hint, and Wit takes over when it fails.
- [ADR-004](ADR-004-a-groups-settings-are-changed-by-its-admins-and-anyone-else-is-told-so.md) — A group's settings are changed by its admins, and anyone else is told so.
- [ADR-005](ADR-005-every-request-sent-to-wit-counts-against-its-monthly-limit.md) — Every request sent to Wit counts against its monthly limit.
- [ADR-006](ADR-006-a-private-chat-starts-in-its-persons-telegram-language.md) — A private chat starts in its person's Telegram language.
