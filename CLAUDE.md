# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that serves nuggets of knowledge, one knowledge channel at a time. Members contribute nuggets with `/contribute` (or a REST API), and moderators approve them from a review card in a private moderator channel (or the API). It is written in Python. Every feature in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`, and you should read it before you design anything:

- `docs/Features.md`: the behaviour the bot must have, the choices made without asking the user (to confirm), and the open questions.
- `docs/Architecture.md`: the hexagonal design with CQRS that you must follow.
- `docs/Technology.md`: the stack (Python, discord.py, FastAPI, uvicorn, httpx, SQLAlchemy, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/API.md`: the REST API, its authentication and errors.
- `docs/Documents.md`: the user docs required. They are written: `README.md` (at the root), `docs/Configure.md` (Discord setup, permissions, the moderator channel, `.env`), `docs/Install.md` (run locally), `docs/Deploy.md` (systemd and nginx on Ubuntu 20.04.6), `docs/API.md` and `docs/Develop.md` (the dev profile: `.env.dev`, `bot-dev.db`, seeding, debugging, an optional test bot). Keep them in step when behaviour, settings, routes or permissions change. The invite link in Configure.md encodes the permissions as the integer 84992 (View Channels 1024 + Send Messages 2048 + Embed Links 16384 + Read Message History 65536) with the scopes `bot applications.commands`.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                    # create .venv and install dependencies
uv run main.py                             # run the bot and the API (needs a .env file; see .env.example)
uv run main.py --profile dev               # run with .env.dev and bot-dev.db (copied from .env.example; docs/Develop.md)
uv run pytest                              # run all tests
uv run pytest tests/test_learning.py       # run one test file
uv run pytest -k "never_shown"             # run tests whose names match
uv add <pkg>                               # add a runtime dependency
uv add --dev <pkg>                         # add a dev-only dependency
```

No linter or formatter is configured yet. Tests call use cases with `asyncio.run`; there is no pytest-asyncio.

## Code layout

```
bot/core/domain/                  nugget.py (Nugget, NewNugget, NuggetStatus, Reaction, Verdict, clean_title,
                                  clean_body, Nugget.review), errors.py (DomainError types)
bot/core/ports/driving/commands/  learning.py (ShowNextNugget, ReactToNugget), curation.py (SubmitNugget, ReviewNugget)
bot/core/ports/driving/queries/   learning.py (GetNuggetCard, ListKnowledgeChannels), curation.py (ListChannelNuggets,
                                  ListMyNuggets, GetReviewCard); each with its read models (NuggetCard, KnowledgeChannel,
                                  NuggetSummary, ReviewCard)
bot/core/ports/driven/            write side: NuggetRepository, NuggetViews, NuggetReactions; read side: NuggetReader;
                                  ChatPlatform (Discord channels, with everyone_can_view, and MemberAccess)
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query, implementing its port
bot/core/use_cases/access.py      require_knowledge_channel, require_viewer, moderator_channel, is_approver,
                                  require_approver (the last two take moderator_channel_ids)
bot/adapters/driving/discord/     client.py (events, /learn registration), use_cases.py (DiscordUseCases)
bot/adapters/driving/discord/ui/  learn.py (welcome card, LearnButton, ReactionButton, nugget card, /learn),
                                  channel_card.py (the card in each knowledge channel; ChannelCards keeps it newest),
                                  learn_hint.py (LearnHints: the /learn hint replied to members who write there),
                                  contribute.py (/contribute's card: Draft, CardButton, ContributeModal, SentDrafts), review.py (the review card,
                                  ReviewButton, PostReviewCards, check_moderator_channels),
                                  messages.py (replies; explain() maps every DomainError to text)
bot/adapters/driving/api/         app.py (create_app, routes), auth.py (DiscordAuthenticator), errors.py (describe() maps
                                  every DomainError to a status), schemas.py (pydantic bodies), use_cases.py (ApiUseCases)
bot/adapters/driven/discord/      chat_platform.py (ChatPlatform)
bot/adapters/driven/sqlalchemy/   WRITE side: database.py (engine, create_all), models.py (THE schema), one module per port
bot/adapters/driven/sqlite/       READ side: nugget_reader.py (plain SQL over aiosqlite, PRAGMA query_only)
main.py                           composition root: reads .env or .env.<profile> (read_env, load_settings, check_separate),
                                  build_use_cases() wires both containers, runs client + API
scripts/seed_nuggets.py           operator tool (its own composition root): adds scripts/nuggets.json as approved nuggets
                                  through the write-side repository; skips titles a channel already has; looks up each
                                  channel's guild and the bot's user ID (recorded as submitter and approver) in Discord;
                                  --profile like main.py; --channel LABEL=ID moves a label to another channel and keeps
                                  only the labels named (for other channels, such as a test server's)
tests/                            fakes.py + conftest.py (FakeChatPlatform, FakeStore behind all four storage ports);
                                  discord_fakes.py (FakeTextChannel, FakeClient, FakeMessage, FakeInteraction, connect() wiring the real
                                  use cases for UI flow tests: test_contribute.py, test_review_card.py);
                                  use case tests; real-database tests for each side; test_round_trip.py; test_api.py
                                  (TestClient); test_discord_auth.py (httpx.MockTransport); test_architecture.py
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `DiscordUseCases` and/or `ApiUseCases`, wiring in `main.build_use_cases`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain` and a status in `api/errors.describe` (`tests/test_discord_ui.py` fails if one is missing). Driving adapters import only driving ports, request types, read models and domain types, never use case classes, driven ports or driven adapters; only `main.py` does.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break; `tests/test_architecture.py` checks the first four:

- **The core stays pure.** `bot/core/` must not import `discord`, `fastapi`, `starlette`, `httpx`, `uvicorn`, `sqlalchemy`, `aiosqlite` or `sqlite3`. Test use cases with the fakes in `tests/fakes.py`.
- **CQRS, by the user's choice: SQLAlchemy for the write side, plain SQL for the read side.** Commands use only the write ports (`NuggetRepository`, `NuggetViews`, `NuggetReactions`), implemented with the SQLAlchemy ORM in `adapters/driven/sqlalchemy/`. Queries use only `NuggetReader`, implemented with hand-written SQL over aiosqlite in `adapters/driven/sqlite/`, and `ChatPlatform`. Don't use SQLAlchemy in the read side or raw SQL in the write side.
- **Commands return at most an ID; queries return read models.** `ShowNextNugget` returns the nugget's ID and the UI then asks `GetNuggetCard` for the card. Queries never return domain entities and never change anything; the read connection is `PRAGMA query_only`.
- **Driving adapters call the core only through driving ports.** There are two: Discord and the API. They share use case instances, built once in `main.build_use_cases`.
- **The write side owns the schema.** The tables are the models in `adapters/driven/sqlalchemy/models.py`; `Database.open` runs `create_all`, which adds missing tables but never alters existing ones. When you change a table, change the read side's SQL too (`tests/test_sqlite_nugget_reader.py` runs it against the models' tables), and remember that existing databases are not migrated: there is no Alembic yet.
- **One database, two connections.** The SQLAlchemy engine and the reader's aiosqlite connection open the same SQLite file. `database.py` turns on `foreign_keys` and WAL for every write connection. `main.run` opens the write side first, because it creates the tables.
- **Authorization lives in the use cases, authentication in the API adapter.** `auth.py` only turns a Discord OAuth2 token into a user ID (`GET /oauth2/@me`, accepting only tokens for the bot's own application with `identify`, cached 5 minutes by SHA-256 digest). Whether that user may submit (can see the channel) or approve (a moderator: can see the server's moderator channel, or has Manage Server) is checked in the use case through `ChatPlatform`, via `use_cases/access.py`. A Discord button proves nothing either: `ShowNextNugget` checks the member can still see the channel.
- **Discord owns servers, channels, members and permissions.** Ask `ChatPlatform` each time; don't copy them into the database.
- **`main.py` is the composition root.** It is the only place that reads `.env` and chooses the adapters. The `ChatPlatform` needs the client, so `main.py` creates the client first and then sets `client.use_cases`. `serve()` runs the client and uvicorn on one loop and stops the other when one ends.

## Domain rules (from `docs/Features.md`)

- **Knowledge channels** are the text channels whose IDs are in `.env` (`KNOWLEDGE_CHANNEL_IDS`), possibly in several servers. Each nugget belongs to one, and stores its server's ID too (so a review still works if the channel is deleted). Learn, Next and `/learn` show only the nuggets of their channel.
- **Welcome card** (the user's "private message card when a user joins the channel"; they then asked for it "as soon as the user joins the text channel"): Discord has no event for opening a text channel, and ephemeral messages need an interaction. So:
  - **In the channel** (`ui/channel_card.py`): each knowledge channel has a public card ("Learn something new", one `LearnButton`), kept as its newest message. `on_ready` runs `ChannelCards.refresh` per channel: keep the card if it is the newest message, else post a new one and delete the old (and edit it if its text changed). `on_message` (any author but the bot) calls `message_arrived`, which moves the card once the channel has had no message for `REPOST_DELAY` (10 s), and again if a message arrived meanwhile. The card is found by author == bot and its Learn button's custom ID in the last 50 messages, so nothing is stored. It uses no use case. Missing permissions are logged once per channel.
  - **The /learn hint** (`ui/learn_hint.py`, the user's "when the user types something in the channel, show a card saying that they can use the /learn command"): `on_message` also calls `LearnHints.offer`, which replies to the message (`mention_author=False`, `delete_after=120`) with an embed naming the member and `/learn`. At most once per (channel, member) every 24 hours, remembered in memory only. No hint for bots, webhooks or system messages (only `MessageType.default` and `reply`), nor without the channel permissions. `setup_hook` sets `learn_hints.learn_command` to the synced command's `mention` (`</learn:ID>`, clickable); until then it is plain `/learn`. Public because ephemeral messages need an interaction.
  - **By DM**: on `on_member_join`, or on `on_member_update` when `pending` turns False (rules screening/onboarding). One Learn button per knowledge channel the member can see (`ListKnowledgeChannels` with `guild_id`), max 25.
  - `/learn` covers use inside a channel (and a thread's parent channel). Features.md lists this for the user to confirm.
- **Never twice:** `ShowNextNugget` picks the first approved nugget of the channel, by ID (submission order), not in `nugget_views` for that user, and records it. `record_shown` returns False when the row already exists (two clicks at once), and the use case loops; each pass records the nugget it picked, so the loop ends.
- **Reactions:** one per (user, nugget), replaced by a new one (`record_reaction` upserts and retries once on an IntegrityError race). Only for nuggets shown to the user: checked in `ReactToNugget`, and by the composite foreign key `nugget_reactions(user_id, nugget_id) -> nugget_views`.
- **Moderators** (by the user's choice): approvers are members who can see the server's moderator channel, plus members with Manage Server (or Administrator) in the nugget's server (`access.is_approver`). The moderator channel is the first, by ID, of `MODERATOR_CHANNEL_IDS` in that server that the bot can see and `@everyone` can't (`access.moderator_channel`; `ChannelInfo.everyone_can_view`). One that `@everyone` can see is ignored, so a permissions mistake can't make every member a moderator. The same rule covers the API's review and list routes.
- **Review:** Pending -> approved or rejected, final (`Nugget.review` raises `NuggetNotPending`). `save_review` is one `UPDATE ... WHERE status = 'pending'`, so of two approvers acting at once the first wins and the second gets `NuggetNotPending` with the stored status.
- **/contribute and the review card** (the user's "/contribute should show a card where the user can contribute ... a card should appear in a text channel that is visible only to a moderator, where they can approve"): `/contribute` (knowledge channels only) answers with an ephemeral card with Contribute, Submit and Discard (the user's "show a card initially and give options like Contribute, Submit, Discard", after trying a pop-up-free form and a pop-up alone; messages can't hold text inputs). Contribute opens `ContributeModal` (one pop-up: Title 1-256, Nugget 1-4000, paragraph), prefilled from the card; its submit edits the card (`response.edit_message`). The draft lives in the card's embed (title = nugget title, description = body; placeholders only in a "Still to write" field), read back with `Draft.of(interaction.message)`, so nothing is stored. Submit (disabled until both parts are written) runs `SubmitNugget`; a refusal leaves the card as it is. `client.sent_drafts` (`SentDrafts`) claims a card's message ID before submitting, so a double click can't submit twice. `build_use_cases(client=...)` wraps `SubmitNugget` in `PostReviewCards`, for both containers, so API submissions get a card too: it runs `GetReviewCard` (allowed for the submitter and moderators) and posts the card in `moderator_channel_id`, logging failures, never raising. Approve/Reject run `ReviewNugget`, then `GetReviewCard` to redraw the card (green or red, "Approved by", no buttons); on `NuggetNotPending` (reviewed elsewhere) it redraws and says so. `on_ready` runs `check_moderator_channels`, which logs each problem. Nothing about the card is stored; a card of a nugget reviewed through the API keeps its buttons until clicked.
- **Text limits:** title 1-256 characters on one line (`clean_title` collapses whitespace), body 1-4000 characters (`clean_body` strips only the ends). They come from Discord's embed limits. The database has matching CHECK constraints.

## discord.py details that matter here

- Every button is a `DynamicItem` (`LearnButton`: `knowledge:learn:<channel_id>`; `ReactionButton`: `knowledge:react:<nugget_id>:<like|dislike>`; `CardButton`: `knowledge:contribute:<channel_id>:<contribute|submit|discard>`; `ReviewButton`: `knowledge:review:<nugget_id>:<approve|reject>`), registered with `add_dynamic_items` in `setup_hook`. They work in DMs and after restarts.
- **Send a view only from the module that handles its buttons.** `ViewStore.add_view` registers the DynamicItem class of every view sent (keyed by template, so another class with the same template would replace the handler), and keeps any view with plain custom-ID buttons in memory forever. That is why `ui/review.py`, not a driven adapter, posts the review card.
- **Modals are keyed by custom ID alone** in discord.py's view store, so `ContributeModal` keeps the default random custom ID (a fixed one would mix members' forms). It has `MODAL_TIMEOUT` (1 hour) so unsent forms don't pile up; a form can't be sent after that or after a restart (the card keeps the draft). Its fields use `discord.ui.Label` (discord.py 2.6+), with the text inputs in `title_input`/`body_input` (`Modal.title` is taken).
- **Do not call `view.stop()` on these views** after sending them. The view store keeps no fully dynamic view anyway, and `ViewStore.remove_view` can pop the DynamicItems' patterns from the store and break every button.
- discord.py only logs exceptions from a DynamicItem's callback, so each callback catches `Exception` and calls `report_failure`. `/learn` errors go through `tree.error`.
- `learn()` defers (`thinking=True`, ephemeral in a server, not in a DM) before calling the core; `react()` defers the component update and then edits the card with `edit_original_response`.
- `tree.sync()` runs in `setup_hook` on every start; it replaces the bot's global commands, so it is idempotent.
- Intents: `guilds`, `guild_messages` (that a message was posted, for the channel card and the /learn hint; not its text, which would need the privileged Message Content) and `members`. **Members is privileged** and must be turned on in the Developer Portal; without it discord.py raises `PrivilegedIntentsRequired`, which `main.main` turns into a message. `DiscordChatPlatform` uses the member cache and falls back to `fetch_member`.
- Guild permissions: `member.guild_permissions.manage_guild` (True for the owner and Administrators); channel visibility: `channel.permissions_for(member).view_channel`. Only `discord.TextChannel` counts as a knowledge channel (announcement channels included; threads, forums and voice channels not).
- Permissions: View Channels, plus Send Messages, Embed Links and Read Message History for the channel card (posting it, and finding it again in the history) and the /learn hint (a reply needs Read Message History). In the moderator channel, which is private, the bot must be added and needs View Channels, Send Messages and Embed Links. Interaction replies and DMs need none of them, nor does editing a card through its button's interaction. A bot deletes its own messages without Manage Messages.

## API details that matter here

- FastAPI app built by `create_app(use_cases, authenticator, is_bot_ready=client.is_ready)`. Until the client is ready every authenticated route answers 503, because channel and member checks would wrongly refuse. `/health` needs no token.
- Snowflakes go out as strings (`schemas.Snowflake`), come in as strings or numbers.
- `DomainError` -> JSON `{"detail", "error"}` via `errors.domain_error_handler`; 401 and 503 come from the `current_user` dependency.
- uvicorn runs with `log_config=None`, so it logs through the logging that `discord.utils.setup_logging()` sets up. Ctrl+C is caught by uvicorn, which ends `server.serve()`; `serve()` then closes the client.
- FastAPI's TestClient needs `httpx2` (a dev dependency); the runtime authenticator uses `httpx`.

## Database schema

Defined in `bot/adapters/driven/sqlalchemy/models.py`, created by `Database.open`:

- `nuggets`: `id` INTEGER PK, `guild_id`, `channel_id`, `title`, `body`, `status` ('pending'/'approved'/'rejected'), `submitted_by`, `submitted_at`, `reviewed_by`, `reviewed_at`. CHECKs on status, lengths, and that reviewer and review time are set exactly when not pending. Indexes on (`channel_id`, `status`) and `submitted_by`.
- `nugget_views`: PK (`user_id`, `nugget_id`), FK to `nuggets`, `shown_at`. Index on `nugget_id`.
- `nugget_reactions`: PK (`user_id`, `nugget_id`), FK (`user_id`, `nugget_id`) to `nugget_views`, `reaction` ('like'/'dislike'), `reacted_at`. Index on `nugget_id`.

Discord IDs are BIGINT. Every time is UTC from the database's `CURRENT_TIMESTAMP` (set explicitly on update, for `reviewed_at` and `reacted_at`), stored by SQLite as text like `2026-12-18 09:30:00`; the read side parses it with `datetime.fromisoformat` and attaches UTC. Rows are never deleted.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `KNOWLEDGE_CHANNEL_IDS` (comma-separated; `main.parse_channel_ids`), and optionally `MODERATOR_CHANNEL_IDS` (one per server; empty means no review cards; a knowledge channel can't be one), `DATABASE_PATH` (default `bot.db`), `API_HOST` (default `127.0.0.1`) and `API_PORT` (default 8000; `main.parse_port`). `.env.example` documents them. Environment variables win over the file. `.env` is read from the project folder (beside `main.py`); `DATABASE_PATH` is relative to the working directory.
- **Profiles** (the dev environment): `--profile NAME` (main.py and the seed script) reads only `.env.NAME`, never `.env`, and defaults the database to `bot-NAME.db`. There is no separate template: `.env.dev` is copied from `.env.example`. By the user's choice, a profile may use the same `DISCORD_TOKEN` and channels as `.env`; `check_separate` refuses only a profile whose resolved database path equals `.env`'s (main.py and the seed script). With a shared token, only one copy may be online at a time (both would answer every member); Develop.md says so and offers an optional test bot (own application, test server, `API_PORT=8001`) for running both. `load_settings` takes `environ` and `directory` so tests don't touch `os.environ`; nothing calls `load_dotenv`.
- **Debugging uses `.env.dev`, by the user's choice.** VS Code's Python debugger injects an env file into the process (`${workspaceFolder}/.env` by default), and environment variables win over the settings file, so every configuration in `.vscode/launch.json` sets `"envFile": "${workspaceFolder}/.env.dev"` (the bot also gets `--profile dev`), and `.vscode/settings.json` sets `python.envFile` to `.env.dev` and `python.terminal.useEnvFile` to false. There is no launch configuration for the real `.env`; run it with `uv run main.py`. `tests/test_dev_environment.py` checks this.
- API callers send Discord tokens, so the API must only be exposed through HTTPS: Deploy.md puts nginx with certbot in front of `127.0.0.1:8000`.
- The deployment target is **Ubuntu 20.04.6 LTS**. Its system Python is 3.8, so Deploy.md provisions Python 3.14 through uv (`uv python install`), not apt.
