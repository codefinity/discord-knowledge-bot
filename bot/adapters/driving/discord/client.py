"""The Discord client: receives events and interactions from Discord and hands them to the core (driving adapter)."""

import logging

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.channel_card import ChannelCards
from bot.adapters.driving.discord.ui.contribute import CardButton, SentDrafts, contribute_command
from bot.adapters.driving.discord.ui.learn import LearnButton, ReactionButton, learn_command, send_welcome
from bot.adapters.driving.discord.ui.learn_hint import LearnHints
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.review import ReviewButton, check_moderator_channels
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.core.ports.driving.queries.learning import ListKnowledgeChannelsRequest

log = logging.getLogger(__name__)


class KnowledgeClient(discord.Client):
    def __init__(
        self, *, knowledge_channel_ids: frozenset[int], moderator_channel_ids: frozenset[int]
    ) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers and their channels
        # That a message was posted in a knowledge channel, so that the card
        # moves below it and its author gets the /learn hint. Not its text:
        # that is the privileged Message Content, which the bot doesn't need.
        intents.guild_messages = True
        # Privileged (turned on in the Developer Portal): members joining the
        # server, and every member's roles, to check what they can see.
        intents.members = True
        super().__init__(intents=intents)
        self.knowledge_channel_ids = knowledge_channel_ids
        # Where each server's moderators review contributions (ui/review.py).
        self.moderator_channel_ids = moderator_channel_ids
        self.tree = app_commands.CommandTree(self)
        self.tree.add_command(learn_command)
        self.tree.add_command(contribute_command)
        self.tree.error(self._on_app_command_error)
        self.channel_cards = ChannelCards()
        self.learn_hints = LearnHints()
        # The /contribute cards already submitted, so a second click doesn't submit them again.
        self.sent_drafts = SentDrafts()
        self._use_cases: DiscordUseCases | None = None

    # The use cases need a ChatPlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> DiscordUseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: DiscordUseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every button (Learn, Next, Like, Dislike, the
        # /contribute card's, Approve and Reject), in servers and in direct
        # messages, including those sent before a restart.
        self.add_dynamic_items(LearnButton, ReactionButton, CardButton, ReviewButton)
        # Register /learn and /contribute with Discord. It replaces the bot's
        # global commands with the ones in the tree, so it is safe to run on
        # every start.
        commands = await self.tree.sync()
        # The hint names /learn with its ID, so that members can click it.
        for command in commands:
            if command.name == learn_command.name:
                self.learn_hints.learn_command = command.mention

    async def on_ready(self) -> None:
        # Also called after Discord drops the connection and the bot reconnects.
        for channel_id in sorted(self.knowledge_channel_ids):
            channel = self.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel):
                log.info("Serving knowledge channel %r in %r", channel.name, channel.guild.name)
                # The card members see when they open the channel (feature 1).
                await self.channel_cards.refresh(channel)
            else:
                log.error(
                    "Knowledge channel %s in KNOWLEDGE_CHANNEL_IDS is not a text channel the bot can see",
                    channel_id,
                )
        # Where the review cards of contributions go.
        check_moderator_channels(self)

    async def on_message(self, message: discord.Message) -> None:
        # The bot's own card is the newest message after it posts it; anyone
        # else's message pushes it up, so it moves below once the channel is quiet.
        if self.user is not None and message.author.id == self.user.id:
            return
        channel = message.channel
        if isinstance(channel, discord.TextChannel) and channel.id in self.knowledge_channel_ids:
            self.channel_cards.message_arrived(channel)
            await self.learn_hints.offer(message)

    async def close(self) -> None:
        self.channel_cards.close()
        await super().close()

    async def on_member_join(self, member: discord.Member) -> None:
        # A member who must first pass the server's rules screening or
        # onboarding cannot see its channels yet. They get the card once they
        # have, with the roles they have chosen by then (on_member_update).
        if member.bot or member.pending:
            return
        await self._welcome(member)

    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        if before.pending and not after.pending and not after.bot:
            await self._welcome(after)

    async def _welcome(self, member: discord.Member) -> None:
        """Send a new member the welcome card, with a Learn button for each knowledge channel they can see."""
        try:
            channels = await self.use_cases.list_knowledge_channels.execute(
                ListKnowledgeChannelsRequest(user_id=member.id, guild_id=member.guild.id)
            )
        except Exception:
            log.exception("Could not list the knowledge channels for member %s", member.id)
            return
        if not channels:
            return  # No knowledge channel in this server that they can see.
        try:
            await send_welcome(member, channels)
        except discord.Forbidden:
            # They don't accept direct messages from server members, or have
            # blocked the bot. /learn still works for them.
            log.info("Could not send the welcome card to member %s, who does not accept DMs", member.id)
        except discord.HTTPException:
            log.warning("Could not send the welcome card to member %s", member.id, exc_info=True)

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)
