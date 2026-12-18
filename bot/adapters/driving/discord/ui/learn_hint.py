"""The /learn hint: a short reply to a member who writes in a knowledge channel, telling them about /learn.

A bot can only show a message to one member alone in reply to that member's own
interaction, and an ordinary message is not one. So the hint is a public reply
to their message. It doesn't ping them, and it deletes itself after
HINT_LIFETIME seconds. A member gets it at most once per channel every
HINT_COOLDOWN seconds, so a conversation doesn't fill with hints. The bot
remembers when it last hinted in memory only: a restart forgets it.

/learn in the hint is a command mention (</learn:ID>), which members can click,
once Discord has told the bot the command's ID (KnowledgeClient.setup_hook).
"""

import logging
import time
from collections.abc import Callable

import discord

from bot.adapters.driving.discord.ui.channel_card import missing_permissions

log = logging.getLogger(__name__)

HINT_TITLE = "Get a nugget of knowledge"
HINT_LIFETIME = 120  # seconds before the bot deletes the hint
HINT_COOLDOWN = 24 * 60 * 60  # seconds before the same member gets the hint again in the same channel
FORGET_AFTER = 10_000  # entries remembered before the expired ones are dropped
LEARN_COMMAND = "`/learn`"  # until Discord has told the bot the command's ID

# A member's own messages; not "pinned a message", "joined the server" and other system messages.
MEMBER_MESSAGE_TYPES = (discord.MessageType.default, discord.MessageType.reply)


def hint_embed(member_mention: str, learn_command: str = LEARN_COMMAND) -> discord.Embed:
    embed = discord.Embed(
        title=HINT_TITLE,
        description=f"{member_mention}, you can use {learn_command} in this channel to get a nugget of "
        "knowledge from it. Only you will see it, and you're never shown the same nugget twice.",
        colour=discord.Colour.blurple(),
    )
    embed.set_footer(text=f"This message disappears in {HINT_LIFETIME // 60} minutes.")
    return embed


class LearnHints:
    """Replies to members who write in a knowledge channel with the /learn hint, at most once a day each."""

    def __init__(
        self,
        *,
        cooldown: float = HINT_COOLDOWN,
        lifetime: float = HINT_LIFETIME,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.cooldown = cooldown
        self.lifetime = lifetime
        self.learn_command = LEARN_COMMAND
        self._clock = clock
        self._hinted_at: dict[tuple[int, int], float] = {}  # (channel, member) -> when

    async def offer(self, message: discord.Message) -> None:
        """Reply to the member's message in a knowledge channel with the hint, unless they had it recently."""
        if message.author.bot or message.webhook_id is not None or message.type not in MEMBER_MESSAGE_TYPES:
            return
        channel = message.channel
        if not isinstance(channel, discord.TextChannel) or missing_permissions(channel):
            return  # ChannelCards logs the missing permissions.
        now = self._clock()
        key = (channel.id, message.author.id)
        hinted_at = self._hinted_at.get(key)
        if hinted_at is not None and now - hinted_at < self.cooldown:
            return
        self._remember(key, now)
        try:
            await message.reply(
                embed=hint_embed(message.author.mention, self.learn_command),
                mention_author=False,
                delete_after=self.lifetime,
            )
        except discord.HTTPException:
            log.warning("Could not reply with the /learn hint in channel %s", channel.id, exc_info=True)

    def _remember(self, key: tuple[int, int], now: float) -> None:
        if len(self._hinted_at) >= FORGET_AFTER:
            self._hinted_at = {k: t for k, t in self._hinted_at.items() if now - t < self.cooldown}
        self._hinted_at[key] = now
