"""Planner factory. Chooses the adapter from configuration; the runtime depends only on the Planner protocol."""

from ..config import Settings
from .base import Planner
from .fixture import FixturePlanner


def build_planner(settings: Settings) -> Planner:
    if settings.provider == "azure":
        from .azure_openai import AzureOpenAIPlanner

        return AzureOpenAIPlanner(
            endpoint=settings.azure_endpoint,
            deployment=settings.azure_chat_deployment,
            api_version=settings.azure_api_version,
            api_key=settings.azure_api_key,
        )
    return FixturePlanner()
