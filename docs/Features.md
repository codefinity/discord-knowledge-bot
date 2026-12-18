# Features of the bot

## The request

1. When a user joins the channel, display a private message card asking the user to click on Learn.
2. When the user clicks Learn, display a card with a nugget of knowledge.
3. The user can click a like or dislike icon on the card.
4. Record the user's like or dislike in the database.
5. Record which nugget was shown, and never show the same nugget to that user again.
6. Group the nuggets by channel.
7. Work in several text channels, but display only the nuggets meant for the channel where the bot is used.

API:

1. Submit a knowledge nugget.
2. An admin approves the nugget.
3. The nugget submitter and the approver authenticate with their Discord auth token.

## How each feature is built

### 1. Welcome card

Discord has no event for a member opening or "joining" a text channel, and a bot can only send a message that one member alone sees (an ephemeral message) in reply to that member's own click or command. So:

- **In the channel**: each knowledge channel has a card from the bot, "Learn something new", with a **Learn** button. The bot keeps it as the channel's **newest message**, so members see it as soon as they open the channel. When someone posts in the channel, the card moves below their message once nobody has posted for 10 seconds. The card is the same for everyone; the nugget a member gets by clicking Learn is ephemeral, shown to them alone.
- **When a member writes in the channel**, the bot replies with a short card: "<member>, you can use /learn in this channel to get a nugget of knowledge from it. Only you will see it, and you're never shown the same nugget twice." `/learn` in it can be clicked. A bot can't answer an ordinary message privately, so the reply is public; it doesn't ping the member, and it deletes itself after 2 minutes. A member gets it at most once per channel every 24 hours, so conversations don't fill up with it (the bot remembers this until it restarts). Bots, webhooks and Discord's own notices (pins, joins) get none.
- When a member **joins the server**, the bot also sends them a welcome card as a **direct message**: "Welcome to <server>!", with a **Learn** button for each knowledge channel of that server that they can see (one button, labelled "Learn", if there is only one; at most 25, Discord's limit).
- A member who must first pass the server's rules screening or onboarding gets the card once they have, so the buttons match the channels their new roles let them see.
- No direct message is sent if the member can see no knowledge channel, or if the member is a bot. A member who doesn't accept direct messages gets none; the bot logs it.
- In any knowledge channel, **`/learn`** does what a Learn button does, in an ephemeral reply. It covers members who joined before the bot, and those who don't accept direct messages. In a thread, it uses the channel the thread belongs to.

### 2. The nugget card

Clicking **Learn** (or using `/learn`) shows a card with the nugget's title and text, the channel it is from, and three buttons: **Like**, **Dislike** and **Next nugget**. In a server the card is ephemeral; in a direct message it stays in the member's history. Next nugget works like Learn, for the same channel, and posts a new card.

### 3 and 4. Like and dislike

Clicking Like or Dislike records the member's reaction and redraws the card: the chosen button turns green (Like) or red (Dislike), and the footer says what they chose. A member has at most one reaction to a nugget; clicking the other button replaces it. A member can only react to a nugget they were shown.

### 5. Nuggets are never repeated

The bot records each nugget it shows a member, with the time. Learn picks the first approved nugget of the channel, in the order they were submitted, that the member has never been shown. When they have seen them all, the bot says so, and a nugget approved later is shown to them next time. If two clicks pick the same nugget at once, only one records it and the other picks the next one.

### 6 and 7. Channels

Each nugget belongs to one knowledge channel, chosen when it is submitted. The knowledge channels are listed in `.env` (`KNOWLEDGE_CHANNEL_IDS`), and can be in several servers. Learn and `/learn` show only the nuggets of their channel. `/learn` in any other channel is refused with a message.

A member must be able to see a channel to learn from it: a Learn button in an old direct message stops working for a member who has left the server or lost access to the channel.

## API

The API is described in [API.md](API.md).

- **Submit**: anyone who can see a knowledge channel can submit a nugget to it: a title (1 to 256 characters, on one line) and a text (1 to 4000 characters). It starts **pending**.
- **Approve or reject**: an approver is a member with the **Manage Server** permission (or Administrator) in the nugget's server. Approving makes the nugget available to members of its channel; rejecting means it is never shown. A review is final.
- **Follow**: submitters list their own nuggets with their status. Approvers list a channel's nuggets, filtered by status, with how many members were shown each one and how many liked or disliked it.
- **Authentication**: every caller sends `Authorization: Bearer <token>`, where the token is a Discord OAuth2 access token with the `identify` scope, issued for the bot's own application. The bot asks Discord whose token it is. Tokens issued for other applications are refused, so another app holding a member's token cannot act in their name.

## Choices made without asking (please confirm)

These were not settled by the request. Each has a sensible default; tell us if you want another.

- **"Joins the channel"**: as you asked, the card is shown as soon as a member opens a knowledge channel, as the channel's newest message (see feature 1). Because Discord can't show it to one member alone at that moment, it is the same public card for everyone. New members also get it by direct message when they join the server; tell us if you'd rather drop that.
- **The /learn hint** is a public reply, deleted after 2 minutes, at most once per member per channel every 24 hours. Alternatives: a direct message instead, another interval, or only for members who have never used Learn in that channel.
- **Who is an admin**: members with Manage Server in the nugget's server. Alternatives: a role named in `.env`, or Manage Channels on the knowledge channel itself.
- **Order**: oldest submitted first. Alternatives: random, or newest first.
- **Changing a reaction** is allowed; the newest one counts.
- **Reject** exists next to approve, and a review cannot be undone.

## Open questions

- Should approved nuggets be editable or withdrawable, for example to fix a typo?
- Should a submitter be told (for example by direct message) when their nugget is approved or rejected?
