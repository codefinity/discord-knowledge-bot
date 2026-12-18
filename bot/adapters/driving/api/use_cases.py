"""The use cases the API calls, each typed by its driving port.

main.py builds the implementations and hands them to create_app. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.curation import ReviewNuggetUseCase, SubmitNuggetUseCase
from bot.core.ports.driving.queries.curation import ListChannelNuggetsUseCase, ListMyNuggetsUseCase
from bot.core.ports.driving.queries.learning import ListKnowledgeChannelsUseCase


@dataclass(frozen=True)
class ApiUseCases:
    # --- Commands ---
    submit_nugget: SubmitNuggetUseCase  # POST /nuggets
    review_nugget: ReviewNuggetUseCase  # POST /nuggets/{id}/approve and /reject

    # --- Queries ---
    list_knowledge_channels: ListKnowledgeChannelsUseCase  # GET /channels
    list_channel_nuggets: ListChannelNuggetsUseCase  # GET /channels/{id}/nuggets
    list_my_nuggets: ListMyNuggetsUseCase  # GET /nuggets/mine
