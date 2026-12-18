# Knowledge bot for Discord

This Discord bot teaches members one nugget of knowledge at a time. Each nugget belongs to a knowledge channel, such as #python or #design. A member clicks **Learn** and gets a nugget from that channel, never one they have seen before, and can like or dislike it. Members submit new nuggets through the bot's API, and the server's admins approve them before anyone sees them.

## How it works

1. A member joins your server. The bot sends them a **welcome card** as a direct message, with a **Learn** button for each knowledge channel they can see.
2. The member clicks **Learn**. The bot shows them a card with a nugget of knowledge from that channel.
3. Under the nugget are **Like**, **Dislike** and **Next nugget** buttons. The bot records their reaction, and highlights it on the card. They can change their mind.
4. **Next nugget** shows another nugget from the same channel. The bot records every nugget it shows each member and never shows them the same one again. When they've seen them all, it says so.
5. In a knowledge channel, any member can type **`/learn`** to get a nugget from that channel. Only they see the reply. This works for members who joined before the bot, or who don't accept direct messages.

Each channel has its own nuggets. A member learning in #python only ever sees nuggets submitted for #python.

## Submitting and approving nuggets

The bot runs a small REST API next to it. Callers prove who they are with their own Discord login: a Discord OAuth2 access token for the bot's application.

- **Submitters**: anyone who can see a knowledge channel can submit nuggets to it (`POST /nuggets`) and follow their review (`GET /nuggets/mine`).
- **Approvers**: members with the **Manage Server** permission in the channel's server list the nuggets waiting for review and approve or reject them (`POST /nuggets/{id}/approve` or `/reject`). Members see only approved nuggets.

[API](docs/API.md) describes every route and how to get a token. The API also serves interactive documentation at `/docs`.

## Limitations

- Discord has no event for a member opening a text channel, so the welcome card goes out when a member joins the **server**. Members who were already in the server use `/learn`.
- A member who doesn't accept direct messages from server members doesn't get the welcome card. `/learn` still works for them.
- A review is final: an approved nugget can't be withdrawn through the API, and a rejected one can't be approved later.
- Nuggets come in the order they were submitted.

## What the bot stores

The bot keeps a small SQLite database with three tables: the nuggets and their review, which member was shown which nugget and when, and each member's like or dislike. It stores Discord user, server and channel IDs, never names, messages or tokens.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, choose the knowledge channels and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server, with the API behind HTTPS.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync                          # install Python 3.14 if needed, and the dependencies
uv run pytest                    # run the tests (they don't connect to Discord)
uv run main.py                   # run the bot and its API (needs a .env file)
uv run main.py --profile dev     # run with .env.dev and its own database, bot-dev.db
```

[Develop](docs/Develop.md) sets up the dev profile: the bot with its own settings and its own database, so you can try changes and test data without touching the real database.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the choices made, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design with CQRS that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
- [API](docs/API.md): the REST API.
