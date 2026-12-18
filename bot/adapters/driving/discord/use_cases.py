"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.curation import ReviewNuggetUseCase, SubmitNuggetUseCase
from bot.core.ports.driving.commands.learning import ReactToNuggetUseCase, ShowNextNuggetUseCase
from bot.core.ports.driving.queries.curation import GetReviewCardUseCase
from bot.core.ports.driving.queries.learning import GetNuggetCardUseCase, ListKnowledgeChannelsUseCase


@dataclass(frozen=True)
class DiscordUseCases:
    # --- Commands ---
    show_next_nugget: ShowNextNuggetUseCase  # the Learn and Next buttons, and /learn
    react_to_nugget: ReactToNuggetUseCase  # the Like and Dislike buttons
    submit_nugget: SubmitNuggetUseCase  # /contribute's form (main.py adds the review card)
    review_nugget: ReviewNuggetUseCase  # the review card's Approve and Reject buttons

    # --- Queries ---
    get_nugget_card: GetNuggetCardUseCase  # what a nugget's card shows
    list_knowledge_channels: ListKnowledgeChannelsUseCase  # the welcome card's Learn buttons
    get_review_card: GetReviewCardUseCase  # what a review card shows, and where it goes
