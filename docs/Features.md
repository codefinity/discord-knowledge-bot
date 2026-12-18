# Features of the bot

## The request

1. When a user joins the channel, display a private message card asking the user to click on Learn.
2. When the user clicks Learn, display a card with a nugget of knowledge. (You then asked for it to show who contributed the nugget, by their ID.)
3. The user can click a like or dislike icon on the card.
4. Record the user's like or dislike in the database.
5. Record which nugget was shown, and never show the same nugget to that user again.
6. Group the nuggets by channel.
7. Work in several text channels, but display only the nuggets meant for the channel where the bot is used.
8. The command `/contribute` shows a card where the user can contribute a nugget. Once they have submitted it, a card appears in a text channel that only moderators can see, where they can approve it, and it becomes one of the channel's nuggets. (You then asked for a card first, with Contribute, Submit and Discard, and for the form as one pop-up, as built.)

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

Clicking **Learn** (or using `/learn`) shows a card with the nugget's title and text, the channel it is from, who contributed it, and three buttons: **Like**, **Dislike** and **Next nugget**. In a server the card is ephemeral; in a direct message it stays in the member's history. Next nugget works like Learn, for the same channel, and posts a new card.

**Contributed by** is a mention of the contributor's Discord user ID, `<@ID>`, which Discord shows as their name; it can be clicked to see their profile, and never notifies them. The nuggets added with the seed script name the bot itself, which recorded them. If the viewer's Discord app doesn't know the member (for example, they deleted their account), it can't show their name.

### 3 and 4. Like and dislike

Clicking Like or Dislike records the member's reaction and redraws the card: the chosen button turns green (Like) or red (Dislike), and the footer says what they chose. A member has at most one reaction to a nugget; clicking the other button replaces it. A member can only react to a nugget they were shown.

### 5. Nuggets are never repeated

The bot records each nugget it shows a member, with the time. Learn picks the first approved nugget of the channel, in the order they were submitted, that the member has never been shown. When they have seen them all, the bot says so, and a nugget approved later is shown to them next time. If two clicks pick the same nugget at once, only one records it and the other picks the next one.

### 6 and 7. Channels

Each nugget belongs to one knowledge channel, chosen when it is submitted. The knowledge channels are listed in `.env` (`KNOWLEDGE_CHANNEL_IDS`), and can be in several servers. Learn and `/learn` show only the nuggets of their channel. `/learn` in any other channel is refused with a message.

A member must be able to see a channel to learn from it: a Learn button in an old direct message stops working for a member who has left the server or lost access to the channel.

### 8. Contributing a nugget, and its review

- **`/contribute`** in a knowledge channel (or a thread of one) shows a **card in the chat**, which only the member sees, with three buttons: **Contribute**, **Submit** and **Discard**. `/contribute` in any other channel is refused.
- **Contribute** opens a pop-up form, **Contribute a nugget**, with two boxes: a **Title** (1 to 256 characters, on one line) and the **Nugget** itself (1 to 4000 characters, line breaks allowed). These are the limits of the nugget's card. The form opens with what the card already shows, so the member can change it. When they send it, the card shows the nugget as members will see it. Nothing is saved yet.
- **Submit**, once both are written, saves the nugget as **pending**, for that channel. The card turns green and says: "Thanks! Your nugget was sent for review. Once a moderator approves it, members of #channel will start to be shown it." A second click doesn't submit it twice. If the bot refuses the nugget, it says why, and the card keeps it, to fix and submit again.
- **Discard** throws the draft away.
- The draft lives only in the card, so it is lost if the member dismisses the card, or their Discord app reloads, before they submit it. A form must be sent within an hour of opening it, and before the bot restarts; the card keeps the draft either way.
- **The review card** then appears in the **moderator channel** of the server: a text channel only the moderators can see, named in `.env` (`MODERATOR_CHANNEL_IDS`, one per server). It says "A nugget for #channel is waiting for review", and shows the title, the text, the channel and who contributed it, with **Approve** and **Reject** buttons.
- **Moderators** are the members who can see the moderator channel, and the members with **Manage Server** (or Administrator). They are the only ones who may approve or reject, from the card or through the API. The server's admins choose them with the channel's permissions.
- Clicking **Approve** makes the nugget one of the channel's nuggets: members are shown it by Learn from then on. **Reject** means it is never shown. The card then turns green or red, says who approved or rejected it, and loses its buttons. A review is final; if two moderators click at once, the first one counts, and the other is told it was already reviewed.
- A nugget submitted through the API gets a review card too. If it is reviewed through the API, its card keeps its buttons until someone clicks one; the click then shows the review that was made.
- **Safety**: a moderator channel that `@everyone` can see is ignored, because its permissions would make every member a moderator. Its server then has no review cards, and only members with Manage Server can approve, through the API. The bot logs this when it starts.
- A server without a moderator channel gets no review cards: its nuggets wait for review through the API.

## API

The API is described in [API.md](API.md).

- **Submit**: anyone who can see a knowledge channel can submit a nugget to it: a title (1 to 256 characters, on one line) and a text (1 to 4000 characters). It starts **pending**.
- **Approve or reject**: only a moderator of the nugget's server may: a member who can see its moderator channel, or who has the **Manage Server** permission (or Administrator). Approving makes the nugget available to members of its channel; rejecting means it is never shown. A review is final. Every submission also gets a review card in the moderator channel (feature 8).
- **Follow**: submitters list their own nuggets with their status. Moderators list a channel's nuggets, filtered by status, with how many members were shown each one and how many liked or disliked it.
- **Authentication**: every caller sends `Authorization: Bearer <token>`, where the token is a Discord OAuth2 access token with the `identify` scope, issued for the bot's own application. The bot asks Discord whose token it is. Tokens issued for other applications are refused, so another app holding a member's token cannot act in their name.

## Choices made without asking (please confirm)

These were not settled by the request. Each has a sensible default; tell us if you want another.

- **"Joins the channel"**: as you asked, the card is shown as soon as a member opens a knowledge channel, as the channel's newest message (see feature 1). Because Discord can't show it to one member alone at that moment, it is the same public card for everyone. New members also get it by direct message when they join the server; tell us if you'd rather drop that.
- **The /learn hint** is a public reply, deleted after 2 minutes, at most once per member per channel every 24 hours. Alternatives: a direct message instead, another interval, or only for members who have never used Learn in that channel.
- **Who is a moderator** (your "admin" and "moderator"): you chose the members who can see the moderator channel; members with Manage Server count too, so the server's admins are never locked out.
- **One moderator channel per server**, listed in `.env`. If a server has more than one, the bot uses the one with the lowest ID and logs the others. Nuggets submitted through the API get a review card too, so moderators review everything in one place.
- **The card** is shown only to the member who used `/contribute`: a public draft would show every member nuggets no moderator has reviewed yet.
- **The form is a pop-up**, as you chose: Discord can't show a text box inside a message, and the only other place to type is a command's options in the message bar, which take one line each. **Contribute** keeps its name after the nugget is written, and opens the form again to change it.
- **Reject** asks for no reason, and the contributor isn't told the outcome (see the open questions).
- **A contributor is shown their own nugget** by Learn once it is approved, like any other member. Alternative: count it as already shown to them.
- **Order**: oldest submitted first. Alternatives: random, or newest first.
- **Changing a reaction** is allowed; the newest one counts.
- **Reject** exists next to approve, and a review cannot be undone.

## Open questions

- Should approved nuggets be editable or withdrawable, for example to fix a typo?
- Should a submitter be told (for example by direct message) when their nugget is approved or rejected?
