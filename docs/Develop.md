# Develop

The dev profile runs the bot with its own settings, in `.env.dev`, and its own database, `bot-dev.db`. It can use the same bot and the same channels as `.env`. You can try changes, debug, and add or delete test data without touching the real database, `bot.db`. The dev profile never reads `.env`, and never opens the database that `.env` uses.

**Run one copy at a time.** With the token in `.env`, the dev profile goes online as the real bot, with another database. Two copies online with the same token would both answer every member. So stop the real bot, on your computer or on the server, before you start the dev profile, and start the real bot again when you're done. While the dev profile runs, members who use the bot get the nuggets in `bot-dev.db`, and their views and reactions are recorded there. To run both at once, give the dev profile a bot of its own, as in [Use a test bot](#use-a-test-bot).

First follow [Install](Install.md) steps 1 to 3, so that uv, the code and the libraries are in place.

## 1. Create the .env.dev file

Copy `.env.example` to `.env.dev`:

```sh
cp .env.example .env.dev               # macOS or Linux
Copy-Item .env.example .env.dev        # Windows PowerShell
```

Then fill in:

| Setting | What to put |
|---|---|
| `DISCORD_TOKEN` | The bot's token: the same as in `.env`, or a test bot's. |
| `KNOWLEDGE_CHANNEL_IDS` | The knowledge channels to try, separated by commas: the same as in `.env`, or some of them, or a test server's. |
| `MODERATOR_CHANNEL_IDS` | The moderator channel, where review cards appear: the same as in `.env`, or a private channel of your own to keep test cards out of the moderators' way (see [Configure](Configure.md#4-create-the-moderator-channel)). |
| `DATABASE_PATH` | Leave it commented out. The dev profile then uses `bot-dev.db`. Any file will do except the database that `.env` uses. |
| `API_PORT` | Leave it out, for `8000`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
KNOWLEDGE_CHANNEL_IDS=123456789012345678,234567890123456789
MODERATOR_CHANNEL_IDS=345678901234567890
```

Git ignores `.env.dev`, as it does `.env`, so the token stays on your computer.

The bot and the seed script refuse to use the dev profile if `.env.dev` names the same database as `.env`.

## 2. Add nuggets to the dev database

```sh
uv run python -m scripts.seed_nuggets --profile dev
```

- This adds the starter nuggets in `scripts/nuggets.json`, 10 each for the Philosophy and Psychology channels, to `bot-dev.db`. They are added approved, with the bot recorded as their submitter and approver.
- Running it again adds only the nuggets a channel doesn't have yet.
- The bot can be running or stopped.
- The nuggets go to the channels named in the file. To add them to other channels, such as a test server's, pass `--channel` with each label and the channel's ID:

  ```sh
  uv run python -m scripts.seed_nuggets --profile dev --channel Philosophy=111111111111111111 --channel Psychology=222222222222222222
  ```

  With `--channel`, the script adds only the labels you name. To put both in one channel, give the same ID twice.

You can also submit nuggets and approve them through the API, as in step 5.

## 3. Run the bot with the dev profile

Stop the real bot first, if it uses the same token. Then:

```sh
uv run main.py --profile dev
```

Its first log line shows which settings and database it uses:

```
[2026-12-18 09:30:00] [INFO    ] __main__: Settings from .env.dev; database C:\...\discord-knowledge-bot\bot-dev.db
```

When it is ready, it logs `Uvicorn running on http://127.0.0.1:8000` for the API, and `Serving knowledge channel '<name>' in '<server>'` for each knowledge channel in `.env.dev`.

In VS Code, open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)** and press **F5**. You can set breakpoints in the code. Debugging always uses `.env.dev`: the project's VS Code settings load it in place of `.env`, which VS Code would otherwise load. [Install](Install.md#run-it-from-vs-code) explains the setup.

To stop it, press **Ctrl+C** in the terminal, or **Shift+F5** in VS Code. Restart it after you change the code or `.env.dev`.

## 4. Try it in Discord

- Open a knowledge channel. Its newest message is the bot's card, **Learn something new**. Click **Learn**, or type `/learn`: the bot shows you a nugget, only to you, with Like, Dislike and Next nugget buttons.
- Post a message in the channel. The bot replies at once with the `/learn` hint, which disappears after 2 minutes. About 10 seconds after the last message, the card moves below them. You get the hint again in that channel only after 24 hours, or after the bot restarts.
- Type `/contribute` in a knowledge channel. On the card that appears, click **Contribute**, fill in the form and send it, then click **Submit**. The card turns green, and the review card appears in the moderator channel. Click **Approve**: the card turns green, and the nugget is in the dev database's nuggets for that channel. Click **Learn** to be shown it (after the seeded nuggets, which come first). The nugget is in `bot-dev.db` only; the real bot never shows it.
- To see the **welcome card**, a member has to join the server. Use a second Discord account:
  1. Right-click the server and choose **Invite People** to get an invite link.
  2. Join with the second account. The bot sends it the welcome card as a direct message.
  3. To see the card again, kick the second account and join again.

  The second account must accept direct messages from server members.

## 5. Try the API

The dev API's documentation is at <http://localhost:8000/docs>, or at the port in `API_PORT`. Get a token as described in [API](API.md#get-a-token-in-your-browser). The token must be issued for the application whose bot token is in `.env.dev`: with the token in `.env`, that is the real bot's application. The redirect you add in the Developer Portal must be the dev API's `/docs` address.

## Start afresh

To empty the dev database, stop the bot and delete `bot-dev.db` and the files beside it:

```sh
rm -f bot-dev.db bot-dev.db-wal bot-dev.db-shm                # macOS or Linux
Remove-Item bot-dev.db* -ErrorAction SilentlyContinue         # Windows PowerShell
```

This forgets every nugget, view and reaction in the dev database. The real `bot.db` is not touched. The bot creates a new, empty database when it starts; run step 2 again to add the starter nuggets.

## Use a test bot

To run the dev profile while the real bot runs, for example once it is deployed, give the dev profile a bot of its own in a test server:

1. **Create a test server.** In Discord, click **+** (**Add a Server**) at the bottom of the server list, then **Create My Own**, and give it a name. Create a text channel for each knowledge channel you want to try. You own the server, so you can approve nuggets there.
2. **Create the test bot.** In the [Discord Developer Portal](https://discord.com/developers/applications), create a second application, as in [Configure](Configure.md#1-create-the-bot-in-discord) step 1: copy its Application ID, reset and copy its token, and turn on **Server Members Intent**. Invite it to the test server with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server) step 2, using the test application's ID.
3. **Change `.env.dev`.** Put in the test bot's token and the test server's channel IDs, and set `API_PORT=8001`, so that the test bot's API and the real bot's can both run on this computer.
4. **Add nuggets** with `--channel` and the test server's channel IDs, as in step 2.
5. **API tokens** must be issued for the test application: add `http://localhost:8001/docs` to its redirects, and use its ID in the authorization link.

A test server also lets you try things you wouldn't do to real members, such as making a channel private to check that members only get nuggets from channels they can see.

## Run the tests

```sh
uv run pytest
```

The tests need neither `.env` nor `.env.dev`. They connect to nothing, and use temporary databases.

## Other profiles

`--profile NAME` reads `.env.NAME`, and uses the database `bot-NAME.db` unless `DATABASE_PATH` says otherwise. So you can have more than one, such as `--profile staging`. Profile names use lowercase letters, digits, `-` and `_`. Every profile must have a database of its own, different from the one `.env` uses.

Without `--profile`, the bot reads `.env`, as on the server.

## Messages

| Message | What to do |
|---|---|
| `There is no .env.dev file for the dev profile. ...` | Do step 1. The file must be in the project folder, beside `main.py`. |
| `.env.dev uses the same database as .env ...` | Remove `DATABASE_PATH` from `.env.dev`. |
| `Knowledge channel <ID> in KNOWLEDGE_CHANNEL_IDS is not a text channel the bot can see` | Check the ID, and that the bot in `.env.dev` is in that channel's server. |
| `Moderator channel ...` or `... has no moderator channel` | See the moderator channel's messages in [Configure](Configure.md#7-check-the-settings). |
| `The bot can't see channel <ID>. ...` (seeding) | The bot in `.env.dev` isn't in the server of a channel in the file. Pass `--channel` with channels it can see, as in step 2. |
| `[Errno 10048]` (Windows) or `[Errno 98] ... address already in use` | Another program, or the real bot, uses the API's port. Stop it, or set another `API_PORT` in `.env.dev`. |
| Members get two welcome cards, or a copy of the bot logs that an interaction was already acknowledged | Two copies of the bot run with the same token. Stop one. |
