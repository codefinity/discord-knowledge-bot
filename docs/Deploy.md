# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service, with its API behind nginx and HTTPS. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token and the knowledge channels' IDs. See [Configure](Configure.md), steps 1 to 3.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- A domain name for the API, such as `knowledge.example.com`, whose DNS points at the server. API callers send their Discord tokens, so the API must use HTTPS, and HTTPS needs a domain.
- Ports 80 and 443 open to the internet, for the API and its certificate. The bot itself only connects out to Discord.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

Install curl, git, nginx and certbot:

```sh
sudo apt update
sudo apt install -y curl git nginx certbot python3-certbot-nginx
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/knowledgebot knowledgebot
```

The bot runs as the `knowledgebot` user, which can't log in. The user's home folder, `/opt/knowledgebot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u knowledgebot -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive. Leave out your `.venv`, your `.env` and `.env.dev` files and your databases:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude=.env.dev --exclude="*.db*" --exclude=__pycache__ --exclude=.pytest_cache -czf ../knowledgebot.tar.gz .
   scp ../knowledgebot.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/knowledgebot.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/knowledgebot`. It warns that `/opt/knowledgebot/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN`, `KNOWLEDGE_CHANNEL_IDS` and `MODERATOR_CHANNEL_IDS`, as described in [Configure](Configure.md#5-fill-in-the-env-file).

Also set `DATABASE_PATH=/opt/knowledgebot/bot.db`. This keeps the database outside the `app` folder, so it is safe when you replace the code. Leave `API_HOST` and `API_PORT` out: the API then listens on `127.0.0.1:8000`, where only nginx can reach it.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `Serving knowledge channel '<name>' in '<server>'` for each knowledge channel, and `Moderators review contributions in '<name>' in '<server>'` for each moderator channel, type `/learn` in one of them in Discord. The bot should answer that there's no new nugget for you (there are none yet), visible only to you.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Put the API behind HTTPS

Run steps 7 and 8 as your own user, not in the bot user's shell: the bot's user can't use `sudo`. `whoami` should print your own username, not `knowledgebot`.

Create an nginx site that passes requests to the API, with your domain in place of `knowledge.example.com`:

```sh
sudo tee /etc/nginx/sites-available/knowledgebot > /dev/null <<'EOF'
server {
    listen 80;
    server_name knowledge.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # A nugget is at most a few kilobytes.
        client_max_body_size 64k;
    }
}
EOF
sudo ln -s /etc/nginx/sites-available/knowledgebot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Then get a certificate. Certbot also changes the site to use HTTPS, sends HTTP requests to HTTPS, and renews the certificate by itself:

```sh
sudo certbot --nginx -d knowledge.example.com
```

If the server runs the ufw firewall, allow web traffic: `sudo ufw allow 'Nginx Full'`.

Finally, in the Developer Portal under **OAuth2 > Redirects**, add `https://knowledge.example.com/docs`, so that members can get API tokens (see [API](API.md#get-a-token-in-your-browser)).

## 8. Run the bot as a service

Create the service file:

```sh
sudo tee /etc/systemd/system/knowledgebot.service > /dev/null <<'EOF'
[Unit]
Description=Knowledge nugget Discord bot and its API
Wants=network-online.target
After=network-online.target

[Service]
User=knowledgebot
Group=knowledgebot
WorkingDirectory=/opt/knowledgebot/app
ExecStart=/opt/knowledgebot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now knowledgebot
systemctl status knowledgebot
```

The status should say `active (running)`. Check the API from anywhere:

```sh
curl https://knowledge.example.com/health
```

It should answer `{"status":"ok","discord":"connected"}`.

## Everyday tasks

### Read the logs

```sh
journalctl -u knowledgebot -f          # follow new lines; Ctrl+C to stop
journalctl -u knowledgebot -b          # everything since the server booted
```

### Restart or stop the bot

Restart the bot after you change `.env`:

```sh
sudo systemctl restart knowledgebot
sudo systemctl stop knowledgebot
```

While the bot is stopped, members joining the server get no welcome card, the buttons and `/learn` don't answer, and the API is down (nginx answers `502 Bad Gateway`).

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u knowledgebot -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/knowledgebot.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart knowledgebot
```

### Back up the database

`sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u knowledgebot sqlite3 /opt/knowledgebot/bot.db ".backup '/opt/knowledgebot/bot-backup.db'"
```

Copy `bot-backup.db` somewhere off the server. Don't copy `bot.db` by itself while the bot runs: recent changes may still be in `bot.db-wal`.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u knowledgebot -n 50`, then see [Check the settings](Configure.md#7-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`. The code must be in `/opt/knowledgebot/app`, as in step 3: the service file's `ProtectHome=yes` hides `/home` from the service. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| The log says `Turn on the Server Members Intent` | Turn it on in the Developer Portal (Configure, step 1.5), then restart the service. |
| The log says `is not a text channel the bot can see` | One of the IDs in `KNOWLEDGE_CHANNEL_IDS` is wrong, or is for a voice channel, thread or forum, or the bot isn't in that server. |
| `/learn` or `/contribute` doesn't appear in Discord | The bot was invited without the `applications.commands` scope. Open the invite link from Configure, step 2, again. Then restart your Discord app. |
| No card with a Learn button in a knowledge channel | The log shows `Can't keep the Learn card ...` with the permissions to allow for the bot in that channel (see [Configure](Configure.md#2-invite-the-bot-to-your-server)). Restart the bot after allowing them. |
| No review card in the moderator channel after `/contribute` | The log says why when the bot starts (see the moderator channel's messages in [Configure](Configure.md#7-check-the-settings)): usually the bot wasn't added to the private channel, or `@everyone` can see it. The nugget is saved anyway, and waits for review. |
| New members get no welcome card | The log shows `does not accept DMs` for members who block direct messages from the server. If nothing is logged, check that the Server Members Intent is on, and that the member can see at least one knowledge channel. |
| The API answers `502 Bad Gateway` | The bot isn't running, or listens on another port than nginx expects. Check `systemctl status knowledgebot` and `API_PORT`. |
| The API answers `503` | The bot is still connecting to Discord, which takes a few seconds after a start. If it lasts, the log shows why. |
| The API answers `401` to a fresh token | The token was issued for another application, or without the `identify` scope. Get one with the bot's Application ID as in [API](API.md#get-a-token-in-your-browser). |
| The browser shows `Invalid OAuth2 redirect_uri` when getting a token | Add the exact redirect address to **OAuth2 > Redirects** in the Developer Portal (step 7). |
| `sudo` asks for the password for `knowledgebot` | You are still in the bot user's shell. Type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
