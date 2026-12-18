# Architecture to be followed

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
Discord ──┐                                   ┌── Discord (channels, members, permissions)
          ├─> Driving adapters -> Core -> Driven adapters ─┤
REST API ─┘                                   ├── Write side: SQLAlchemy ─┐
                                              └── Read side: plain SQL ───┴─ one SQLite database
```

The core never imports `discord`, `fastapi`, `httpx`, `sqlalchemy`, `aiosqlite` or `sqlite3`. `tests/test_architecture.py` checks this.

## Driving Adapters

There are two, and both call the core only through driving ports. They never import use case classes or driven adapters; only `main.py` does.

### Discord (`adapters/driving/discord/`)

- Event handlers (`client.py`):
  - A member joins the server (`on_member_join`), or passes its rules screening (`on_member_update`): send the welcome card.
  - The bot connects (`on_ready`): log which knowledge channels it can see, make the card with a Learn button the newest message of each, and log what keeps a moderator channel from working.
  - A message is posted in a knowledge channel (`on_message`): move the card below it once the channel is quiet, and reply to its author with the `/learn` hint (at most once a day per member and channel).
- UI (`ui/`): the welcome card, the nugget card, their buttons and `/learn` (`ui/learn.py`), the card in each knowledge channel (`ui/channel_card.py`), the `/learn` hint (`ui/learn_hint.py`), `/contribute`, its card and its pop-up form (`ui/contribute.py`), the review card in each moderator channel with its Approve and Reject buttons (`ui/review.py`), and the replies and refusal messages (`ui/messages.py`). Like the event handlers, the UI calls the core only through driving ports.

Discord only lets a bot send a message one member alone sees (ephemeral) in reply to that member's interaction, and has no event for a member opening a text channel. So each knowledge channel has a card with a Learn button, kept as its newest message, where members see it when they open the channel; the welcome card is also sent as a direct message when a member joins the server; and `/learn` covers use inside a channel (see Features.md). The channel card calls no use case: it is the same for everyone, and the bot finds it again by its button's custom ID, so nothing about it is stored.

Every button is a `DynamicItem` whose custom ID carries what it acts on (`knowledge:learn:<channel_id>`, `knowledge:react:<nugget_id>:<like|dislike>`, `knowledge:contribute:<channel_id>:<contribute|submit|discard>`, `knowledge:review:<nugget_id>:<approve|reject>`), registered in `setup_hook`, so buttons keep working after a restart and in direct messages.

**The /contribute card** is an ephemeral message that holds the draft itself, as its embed's title and description: nothing is stored until Submit runs `SubmitNugget`. Contribute opens the form, a pop-up (modal), filled from the card; sending the form edits the card. Discord can't show a text box inside a message, so the typing happens in the pop-up. discord.py keeps a modal in memory under a random custom ID, for an hour; it is not a DynamicItem, so a form open across a restart can't be sent. `SentDrafts` (on the client) remembers which cards were submitted, so a second click doesn't submit twice.

**The review card.** Every submitted nugget, from `/contribute` or from the API, gets a review card in the moderator channel of its server. The card is Discord's business, so the core's `SubmitNugget` doesn't post it: `main.py` wraps it in `PostReviewCards` (`ui/review.py`), a `SubmitNuggetUseCase` that submits, then asks `GetReviewCard` for the card and where it goes, and posts it. Both containers get the wrapped use case. A failure to post is logged, never raised: the nugget is saved either way. After a click on Approve or Reject, the UI runs `ReviewNugget`, then `GetReviewCard` to redraw the card with the review. The card is posted by the module that handles its buttons, because discord.py registers the DynamicItem class of every view it sends, and would keep in memory a view sent with plain buttons.

### REST API (`adapters/driving/api/`)

FastAPI, served by uvicorn in the same process and event loop as the Discord client.

- `auth.py` finds out who is calling from their Discord OAuth2 access token, by asking Discord (`GET /oauth2/@me`). It accepts only tokens issued for the bot's own application with the `identify` scope, and keeps the answer for 5 minutes. This is authentication only: it yields a Discord user ID.
- `app.py` holds the routes. Each one turns the request into a driving port's request type, with the caller's user ID as `actor_id`.
- `errors.py` turns each `DomainError` into an HTTP status and message.

Authorization is not decided here: whether the caller may submit to a channel or approve a nugget is checked by the use cases, through the `ChatPlatform` port.

## Core

- `domain/`: the nugget (`Nugget`, `NewNugget`), its status, reactions and verdicts, the rules for its title and text, and its review (`Nugget.review`, which refuses a second review). `errors.py` holds the `DomainError` types.
- `ports/`: the interfaces the core defines. Every method is async (`async def`), because discord.py and FastAPI run on asyncio and a blocking call would stall everything else.
  - `driving/`: what the core offers to driving adapters. One port per use case with its request type, split into commands and queries.
    - `commands/`: `learning.py` (ShowNextNugget, ReactToNugget) and `curation.py` (SubmitNugget, ReviewNugget).
    - `queries/`: `learning.py` (GetNuggetCard, ListKnowledgeChannels) and `curation.py` (ListChannelNuggets, ListMyNuggets, GetReviewCard), with their read models.
  - `driven/`: what the core needs from outside.
    - Write side: `NuggetRepository` (nuggets and their review), `NuggetViews` (which member was shown which nugget), `NuggetReactions` (likes and dislikes).
    - Read side: `NuggetReader`, which returns read models.
    - `ChatPlatform`: Discord's text channels (and whether `@everyone` can see each), and what a member may do there (see the channel, manage the server).
- `use_cases/`: one folder per use case, split like the driving ports. `access.py` holds the checks they share: is this a knowledge channel, can the member see it, which is the server's moderator channel, is the member a moderator.

## Commands and Queries (CQRS)

Use cases that change something (commands) are kept apart from use cases that only read (queries), and so are their two sides of the database:

| | Commands | Queries |
|---|---|---|
| Driving ports | `ports/driving/commands/` | `ports/driving/queries/` |
| Driven ports | `NuggetRepository`, `NuggetViews`, `NuggetReactions` | `NuggetReader` |
| Adapter | `adapters/driven/sqlalchemy/`: SQLAlchemy ORM, async | `adapters/driven/sqlite/`: plain SQL with aiosqlite |
| Works with | domain entities (`Nugget`) | read models (frozen dataclasses defined with the query ports) |

- **Commands** change the database through the write side and return at most what the caller needs to reply: `SubmitNugget` the new nugget's ID, `ShowNextNugget` the ID of the nugget to show (or None). The caller then asks a query for anything it displays: after `ShowNextNugget`, the Discord UI runs `GetNuggetCard` to draw the card; after `SubmitNugget` and `ReviewNugget`, it runs `GetReviewCard`.
- **Queries** never change anything. They read through `NuggetReader` or ask Discord, and return read models, never domain entities. The read side's connection is opened with `PRAGMA query_only`, so SQLite itself refuses a write from it.
- Commands never use `NuggetReader`, and queries never use the write side's ports. `tests/test_architecture.py` checks both.
- Both sides use **one database**. There is no separate read database, no events and no command bus: the read side's SQL reads the tables the write side keeps, and the `DiscordUseCases` and `ApiUseCases` containers given to the driving adapters play the part of a bus.
- **The write side owns the schema.** The tables are the SQLAlchemy models in `adapters/driven/sqlalchemy/models.py`; `Database.open` creates any that are missing at start-up. The read side's SQL in `adapters/driven/sqlite/nugget_reader.py` must follow them. `tests/test_sqlite_nugget_reader.py` runs that SQL against tables the write side created.

## Rules that live in the core

- A member is never shown the same nugget twice: `ShowNextNugget` picks the next unseen nugget and records it in one command. If two clicks pick the same nugget at once, only one records it (the primary key of `nugget_views` allows one row), and the other picks again.
- Only approved nuggets are shown, only in their own channel, and only to a member who can see that channel.
- A member reacts only to a nugget they were shown (also enforced by a foreign key from `nugget_reactions` to `nugget_views`).
- Anyone who can see a knowledge channel may submit to it. Only a moderator of the nugget's server may review it or list the channel's nuggets: a member who can see the server's moderator channel, or who has Manage Server (`access.is_approver`).
- A server's moderator channel is the first, by ID, of `MODERATOR_CHANNEL_IDS` in that server that the bot can see and `@everyone` can't (`access.moderator_channel`). One that `@everyone` can see is ignored, so a mistake in its permissions can't make every member a moderator.
- The review card is shown to the nugget's submitter, to post it, and to moderators; anyone else is told there is no such nugget (`GetReviewCard`).
- A review is final. If two moderators review at once, the first wins: `save_review` only changes a nugget that is still pending, in one `UPDATE`.

A button or an API route alone proves nothing: every check runs in the use case.

## Driven Adapters

- Discord adapter (`adapters/driven/discord/`): implements `ChatPlatform` with discord.py. It is kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py.
- SQLAlchemy adapter (`adapters/driven/sqlalchemy/`): the write side. `database.py` opens the async engine (SQLite through aiosqlite, with foreign keys and write-ahead logging on), `models.py` is the schema, and one module per write port.
- SQLite adapter (`adapters/driven/sqlite/`): the read side, plain SQL with aiosqlite.

To move to Postgres: point the SQLAlchemy engine at Postgres (the models already compile for it), and add a read-side adapter for Postgres with the same SQL. The core does not change.

## Composition Root

`main.py` reads `.env`, opens the database (write side first, because it creates the tables), builds the adapters, passes them to the use cases (`build_use_cases`, which also wraps `SubmitNugget` in the Discord UI's `PostReviewCards`), and runs the Discord client and the API together until either stops. It is the only file that knows which adapters are in use.

## Data Ownership

Discord owns servers, channels, members, roles and permissions. The bot asks Discord each time instead of keeping a copy, which would go out of date. The database stores only what Discord does not know:

- each nugget, the channel and server it belongs to, who submitted it and when, and its review (status, approver, when);
- which nugget was shown to which member, and when;
- each member's reaction to each nugget they were shown, and when.

Rows are never deleted.

## Folder Layout

```
bot/
  core/
    domain/            # nugget.py (entity, rules), errors.py
    ports/
      driving/
        commands/      # learning.py, curation.py
        queries/       # learning.py, curation.py (with the read models)
      driven/          # write side, read side, ChatPlatform
    use_cases/         # access.py, shared checks
      commands/        # one folder per command
      queries/         # one folder per query
  adapters/
    driving/
      discord/         # client.py, use_cases.py (DiscordUseCases)
        ui/            # learn.py, channel_card.py, learn_hint.py, contribute.py, review.py, messages.py
      api/             # app.py, auth.py, errors.py, schemas.py, use_cases.py (ApiUseCases)
    driven/
      discord/         # ChatPlatform implementation
      sqlalchemy/      # write side: database.py, models.py (schema), repositories
      sqlite/          # read side: nugget_reader.py (plain SQL)
main.py                # composition root
```

## Database

SQLite. Postgres later, as above.
