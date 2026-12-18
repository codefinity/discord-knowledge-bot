# API

The bot serves a REST API for submitting nuggets of knowledge and approving them, as members and moderators also do in Discord with `/contribute` and the review cards. It runs in the same process as the bot, at `http://127.0.0.1:8000` unless `API_HOST` and `API_PORT` say otherwise (see [Configure](Configure.md#5-fill-in-the-env-file)). Interactive documentation, where you can try every route, is at `/docs`.

## Who can do what

| Caller | Can |
|---|---|
| Anyone with a valid token | List the knowledge channels they can see. List their own submissions. |
| A member who can see a knowledge channel | Submit nuggets to it. |
| A **moderator** of the channel's server: a member who can see its moderator channel (`MODERATOR_CHANNEL_IDS`), or who has **Manage Server** (or Administrator) | List the channel's nuggets, and approve or reject them. |

Members see a nugget in Discord only once it is approved. A moderator channel that `@everyone` can see makes no one a moderator.

## Authentication

Every route except `/health` needs a Discord OAuth2 access token, sent as:

```
Authorization: Bearer <access token>
```

The token must:

- belong to the member making the call: the bot asks Discord whose token it is;
- have the `identify` scope;
- be issued for **the bot's own application**. A token issued for another application is refused, so that application can't act in the member's name.

The bot remembers a token Discord accepted for 5 minutes, so a revoked token can keep working for up to 5 minutes. The bot never stores tokens.

### Get a token in your browser

This uses Discord's implicit grant, and needs no code.

1. In the [Discord Developer Portal](https://discord.com/developers/applications), open the bot's application, go to **OAuth2**, and under **Redirects** add the address of the API's documentation page, for example `http://localhost:8000/docs`, or `https://knowledge.example.com/docs` once deployed. Click **Save Changes**.
2. Open this link, with the bot's **Application ID** in place of `APPLICATION_ID`, and your redirect address, URL-encoded, in place of the one shown:

   ```
   https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&response_type=token&scope=identify&redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fdocs
   ```

3. Click **Authorize**. Discord sends you back to the documentation page with the token in the address bar:

   ```
   http://localhost:8000/docs#token_type=Bearer&access_token=AbCdEf123...&expires_in=604800&scope=identify
   ```

   Copy the value after `access_token=`, up to the next `&`. It is valid for 7 days (`expires_in` is in seconds).
4. On the documentation page, click **Authorize**, paste the token, and click **Authorize** again. You can now try the routes.

Treat the token like a password: anyone who has it can act as you in this API for 7 days.

### Get a token from your own app

An app (a website, a script) can use Discord's [authorization code grant](https://discord.com/developers/docs/topics/oauth2#authorization-code-grant) with the scope `identify` and the bot application's client ID and secret, and send the access token it gets. The client secret is under **OAuth2** in the Developer Portal; keep it on your server, never in a browser or a public repository.

## Routes

Discord IDs (users, servers, channels) are sent as **strings**, as Discord's own API does: they are too large for JavaScript numbers. You may send them as strings or numbers. Nugget IDs are small integers. Times are UTC, in ISO 8601.

### GET /health

Whether the API is up and the bot connected to Discord. Needs no token.

```json
{"status": "ok", "discord": "connected"}
```

`discord` is `connecting` while the bot starts. Every other route answers `503` until then.

### GET /channels

The knowledge channels you can see, sorted by name, so you know which `channel_id` to submit to.

```json
[{"id": "123456789012345678", "guild_id": "987654321098765432", "name": "python"}]
```

### POST /nuggets

Submit a nugget for a knowledge channel. It starts pending, and its review card appears in the moderator channel of the channel's server, as for `/contribute` (if the server has one).

```sh
curl -X POST http://localhost:8000/nuggets \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"channel_id": "123456789012345678", "title": "Tuples are immutable", "body": "Once made, a tuple cannot change. Use a list if it must."}'
```

| Field | Rules |
|---|---|
| `channel_id` | A knowledge channel you can see. |
| `title` | 1 to 256 characters. Line breaks and repeated spaces become one space. |
| `body` | 1 to 4000 characters. Line breaks and Discord Markdown (`**bold**`, `` `code` ``, lists) are kept. |

Answers `201 Created`:

```json
{"id": 42, "status": "pending"}
```

### GET /nuggets/mine

The nuggets you submitted, in every channel, oldest first, with their review and how members took them.

```json
[
  {
    "id": 42,
    "guild_id": "987654321098765432",
    "channel_id": "123456789012345678",
    "title": "Tuples are immutable",
    "body": "Once made, a tuple cannot change. Use a list if it must.",
    "status": "approved",
    "submitted_by": "111111111111111111",
    "submitted_at": "2026-12-18T09:30:00Z",
    "reviewed_by": "222222222222222222",
    "reviewed_at": "2026-12-18T10:05:00Z",
    "views": 12,
    "likes": 9,
    "dislikes": 1
  }
]
```

`views` is how many members were shown the nugget. `status` is `pending`, `approved` or `rejected`.

### GET /channels/{channel_id}/nuggets

**Moderators only.** A channel's nuggets, oldest first, in the same form as `/nuggets/mine`. Add `?status=pending` for the ones waiting for review (or `approved`, `rejected`).

```sh
curl "http://localhost:8000/channels/123456789012345678/nuggets?status=pending" -H "Authorization: Bearer $TOKEN"
```

### POST /nuggets/{id}/approve

**Moderators only.** Approve a pending nugget: members of its channel start to be shown it. Its review card in Discord keeps its buttons until a moderator clicks one, which then shows this review. Answers:

```json
{"id": 42, "status": "approved"}
```

### POST /nuggets/{id}/reject

**Moderators only.** Reject a pending nugget: it is never shown. Answers `{"id": 42, "status": "rejected"}`.

A review is final: approving or rejecting a nugget that has already been reviewed answers `409`.

## Errors

Refusals have this body:

```json
{"detail": "Only moderators of the nugget's server can review and list its nuggets: members who can see its moderator channel, or who have the Manage Server permission.", "error": "NotAnApprover"}
```

| Status | `error` | When |
|---|---|---|
| 401 | | No token, or a token Discord doesn't accept for this bot (expired, revoked, no `identify` scope, or another application's). |
| 403 | `CannotViewChannel` | You submitted to a channel you can't see, or in a server you're not in. |
| 403 | `NotAnApprover` | You reviewed or listed nuggets of a server where you aren't a moderator. |
| 404 | `NotAKnowledgeChannel` | The channel isn't in `KNOWLEDGE_CHANNEL_IDS`, or the bot can't see it. |
| 404 | `NuggetNotFound` | No nugget has that ID. |
| 409 | `NuggetNotPending` | The nugget has already been approved or rejected. |
| 422 | `InvalidTitle`, `InvalidBody` | The title or text is blank or too long. |
| 422 | | The request is malformed, such as a missing field or an unknown status. FastAPI describes the problem in `detail`. |
| 503 | | The bot is still connecting to Discord, or Discord couldn't check your token. Try again in a few seconds (`Retry-After`). |
