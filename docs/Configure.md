# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, choose the knowledge channels, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2, and for API tokens (see [API](API.md#authentication)).
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, under **Privileged Gateway Intents**, turn on **Server Members Intent** and click **Save Changes**. The bot needs it to notice members joining, and to check which channels each member can see. Leave the other two intents off.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=84992
```

Choose your server and click **Authorize**. If you will have knowledge channels in several servers, open the link once for each server.

The link asks for four permissions (the number 84992 at its end) and the `applications.commands` scope, which lets the bot add `/learn`:

- **View Channels**, to work in the knowledge channels.
- **Send Messages**, **Embed Links** and **Read Message History**, for the card with a Learn button that the bot keeps as the newest message of each knowledge channel, and for the short `/learn` hint it replies with when a member writes there. It looks through the channel's recent messages to find its card again after a restart, and needs Read Message History to reply to a message.

The bot needs nothing more: everything else it shows is an answer to a member's own interaction, or a direct message. It never posts anything but its card and the `/learn` hint in your channels. Don't give it **Administrator**. It doesn't need the **Message Content Intent** either: it notices that a member wrote, without reading what.

If you invited the bot with an older link that asked only for View Channels, open the link above again and click **Authorize** to add the other three. Or allow them for the bot in each knowledge channel (**Edit Channel > Permissions**).

To keep a knowledge channel for nuggets only, turn off **Send Messages** for `@everyone` in it, and leave it on for the bot. The card then never has to move, and nobody needs the `/learn` hint.

## 3. Choose the knowledge channels

A knowledge channel is a text channel with its own nuggets, such as #python or #design.

1. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
2. Right-click each knowledge channel and choose **Copy Channel ID**. Together, these IDs make up your `KNOWLEDGE_CHANNEL_IDS`.

Who can learn from a channel, and submit nuggets to it, follows Discord's own permissions: anyone who can see the channel. Who can approve nuggets follows them too: members with **Manage Server** (or Administrator) in the channel's server. To make someone an approver, give one of their roles Manage Server.

Members get the welcome card only if they accept direct messages from server members (**User Settings > Content & Social**, or the server's **Privacy Settings**). Those who don't can still use `/learn`.

## 4. Fill in the .env file

The bot reads its settings from a file named `.env` in the bot's folder, beside `main.py`. Copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `KNOWLEDGE_CHANNEL_IDS` | Yes | The knowledge channels' IDs from step 3, separated by commas. One ID is fine. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The bot creates the file, but the folder must already exist. SQLite also keeps two files beside it while the bot runs, ending in `-wal` and `-shm`. |
| `API_HOST` | No | The address the API listens on. The default, `127.0.0.1`, accepts requests from this computer only. |
| `API_PORT` | No | The API's port. The default is `8000`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
KNOWLEDGE_CHANNEL_IDS=123456789012345678,234567890123456789
DATABASE_PATH=/opt/knowledgebot/bot.db
```

- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- API callers send their Discord tokens, so don't expose the API to a network without HTTPS. Keep `API_HOST=127.0.0.1` and put a reverse proxy with HTTPS in front of it, as in [Deploy](Deploy.md#7-put-the-api-behind-https).
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.
- To try changes with settings and a database of their own, in `.env.dev`, see [Develop](Develop.md).

## 5. Allow API tokens

Submitters and approvers call the API with a Discord token issued for the bot's application. To let them get one in their browser, add a redirect under **OAuth2 > Redirects** in the Developer Portal: the API's documentation page, such as `http://localhost:8000/docs`. [API](API.md#get-a-token-in-your-browser) has the steps.

## 6. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is in the bot's folder, beside `main.py`. |
| `KNOWLEDGE_CHANNEL_IDS must list the numeric IDs of the knowledge text channels, separated by commas.` | Paste the channel IDs only: digits, separated by commas, with no quotes. |
| `API_PORT must be a port number from 1 to 65535, or empty.` | Fix or remove `API_PORT`. |
| `Discord refused the token in DISCORD_TOKEN. ...` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |
| `Turn on the Server Members Intent ...` | Do step 1.5, then start the bot again. |
| `[Errno 98] ... address already in use` (Linux) or `[Errno 10048]` (Windows) | Another program, or another copy of the bot, uses the API's port. Stop it, or set another `API_PORT`. |

Once the bot is connected, it logs one of these for each knowledge channel:

- `Serving knowledge channel '<name>' in '<server>'`: that channel is set up.
- `Knowledge channel <ID> in KNOWLEDGE_CHANNEL_IDS is not a text channel the bot can see`: the ID is for a channel that is not a text channel, or that is in a server the bot isn't in. The other channels still work.

If the bot can't post the card in a knowledge channel, it logs `Can't keep the Learn card in knowledge channel '<name>' (<ID>): give the bot <permissions> there.` Allow those permissions for the bot in that channel, as in step 2, and restart the bot. Members can still use `/learn` meanwhile.

`/learn` can take a minute to appear in Discord the first time. If it doesn't, restart your Discord app (Ctrl+R on a computer).

## Fixed settings

These are set in code, in `bot/core/domain/nugget.py`, not in `.env`: the longest title (256 characters) and text (4000 characters), which come from Discord's limits for a card.
