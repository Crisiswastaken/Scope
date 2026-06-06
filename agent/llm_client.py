"""Shared OpenAI client factory.

Prefers Azure OpenAI when Azure settings are present, otherwise uses the
standard OpenAI API with logical model names such as ``gpt-4.1``.
"""

import os

from openai import AsyncAzureOpenAI, AsyncOpenAI

_azure_client: AsyncOpenAI | AsyncAzureOpenAI | None = None
_openai_client: AsyncOpenAI | None = None


def _is_inference_base_url(endpoint: str) -> bool:
    """Return True when the endpoint is already an OpenAI-compatible base URL."""
    return endpoint.strip().rstrip("/").endswith("/openai/v1")


def _deployment_env_names(model: str) -> list[str]:
    """Return supported deployment env var names for a logical model."""
    if model == "gpt-4o-mini":
        return [
            "AZURE_OPENAI_DEPLOYMENT_MINI",
            "AZURE_OPENAI_DEPLOYMENT_4O_MINI",
        ]
    if model == "gpt-4.1":
        return [
            "AZURE_OPENAI_DEPLOYMENT_4_1",
            "AZURE_OPENAI_DEPLOYMENT_41",
            "AZURE_OPENAI_DEPLOYMENT_GPT_4_1",
        ]
    normalized = model.upper().replace(".", "_").replace("-", "_")
    return [f"AZURE_OPENAI_DEPLOYMENT_{normalized}"]


def _get_required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _has_azure_config() -> bool:
    return bool(os.getenv("AZURE_OPENAI_API_KEY", "").strip() and os.getenv("AZURE_OPENAI_ENDPOINT", "").strip())


def _get_azure_client() -> AsyncOpenAI | AsyncAzureOpenAI:
    """Get the shared Azure-backed client."""
    global _azure_client
    azure_key = _get_required_env("AZURE_OPENAI_API_KEY")
    azure_endpoint = _get_required_env("AZURE_OPENAI_ENDPOINT")

    if _azure_client is None:
        if _is_inference_base_url(azure_endpoint):
            _azure_client = AsyncOpenAI(
                api_key=azure_key,
                base_url=azure_endpoint.rstrip("/"),
            )
        else:
            _azure_client = AsyncAzureOpenAI(
                api_key=azure_key,
                api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2025-01-01-preview"),
                azure_endpoint=azure_endpoint.rstrip("/"),
            )

    return _azure_client


def _get_openai_client() -> AsyncOpenAI:
    """Get the shared standard OpenAI client."""
    global _openai_client
    if _openai_client is None:
        _openai_client = AsyncOpenAI(api_key=_get_required_env("OPENAI_API_KEY"))
    return _openai_client


def get_client_for_model(model: str) -> AsyncOpenAI | AsyncAzureOpenAI:
    """Return the configured client for the requested logical model."""
    _ = model
    if _has_azure_config():
        return _get_azure_client()
    return _get_openai_client()


def resolve_model_name(model: str) -> str:
    """Resolve a logical model name to an Azure deployment or OpenAI model."""
    if not _has_azure_config():
        return model

    for env_name in _deployment_env_names(model):
        deployment = os.getenv(env_name, "").strip()
        if deployment:
            return deployment

    raise RuntimeError(
        f"No Azure deployment configured for model '{model}'. "
        f"Set one of: {', '.join(_deployment_env_names(model))}"
    )
