# Copyright (c) Microsoft. All rights reserved.

import ast
import logging
import sys
from collections.abc import AsyncIterable, Callable
from inspect import getsource
from typing import Any, ClassVar, Final, Literal

from httpx import AsyncClient, HTTPStatusError, RequestError
from pydantic import Field, SecretStr, ValidationError

from semantic_kernel.connectors._search_shared import SearchLambdaVisitor
from semantic_kernel.data.text_search import (
    KernelSearchResults,
    SearchOptions,
    TextSearch,
    TextSearchResult,
    TSearchResult,
)
from semantic_kernel.exceptions import ServiceInitializationError, ServiceInvalidRequestError
from semantic_kernel.kernel_pydantic import KernelBaseModel, KernelBaseSettings
from semantic_kernel.kernel_types import OptionalOneOrList
from semantic_kernel.utils.feature_stage_decorator import experimental
from semantic_kernel.utils.telemetry.user_agent import SEMANTIC_KERNEL_USER_AGENT

if sys.version_info >= (3, 12):
    from typing import override
else:
    from typing_extensions import override

logger: logging.Logger = logging.getLogger(__name__)

DEFAULT_BASE_URL: Final[str] = "https://app.dealport.com"
QUERY_PARAMETERS: Final[list[str]] = [
    "state",
    "city",
    "zip",
    "naics",
    "domain",
    "min_employees",
    "max_employees",
    "min_revenue",
    "max_revenue",
    "independent",
]
BOOLEAN_PARAMETERS: Final[set[str]] = {"independent"}
INTEGER_PARAMETERS: Final[set[str]] = {
    "min_employees",
    "max_employees",
    "min_revenue",
    "max_revenue",
}


class DealportSettings(KernelBaseSettings):
    """Dealport Connector settings.

    The settings are first loaded from environment variables with the prefix 'DP_'. If the
    environment variables are not found, the settings can be loaded from a .env file with the
    encoding 'utf-8'. If the settings are not found in the .env file, validation fails when
    required settings are missing.

    Settings for prefix 'DP_' are:
    - api_key: SecretStr - The Dealport API key (Env var DP_API_KEY)
    - base_url: str - The Dealport API base URL (Env var DP_BASE_URL, defaults to https://app.dealport.com)
    """

    env_prefix: ClassVar[str] = "DP_"

    api_key: SecretStr
    base_url: str = DEFAULT_BASE_URL


@experimental
class DealportCompanyRecord(KernelBaseModel):
    """A cited US company Record returned by Dealport."""

    id: str = ""
    name: str = ""
    domain: str | None = None
    city: str | None = None
    state: str | None = None
    naics: str | None = None
    summary: str | None = None
    record_url: str | None = None

    def format_summary(self) -> str:
        """Format a concise text summary for text-search results."""
        if self.summary:
            return self.summary
        parts: list[str] = [p for p in (self.name, self.city, self.state) if p]
        if self.naics:
            parts.append(f"NAICS {self.naics}")
        if self.domain:
            parts.append(self.domain)
        return " | ".join(parts)

    def resolve_link(self, base_url: str = DEFAULT_BASE_URL) -> str:
        """Return the canonical URL for this Dealport Record."""
        if self.record_url:
            return self.record_url
        clean_base = base_url.rstrip("/")
        if self.id:
            return f"{clean_base}/records/{self.id}"
        return clean_base


@experimental
class DealportSearchResponse(KernelBaseModel):
    """Normalized response from Dealport company preview or search endpoints."""

    data: list[DealportCompanyRecord] = Field(default_factory=list)
    sample_companies: list[DealportCompanyRecord] = Field(default_factory=list)
    matching_count: int | None = None
    meta: dict[str, Any] = Field(default_factory=dict)

    @property
    def records(self) -> list[DealportCompanyRecord]:
        """Return company Records from either search (`data`) or preview (`sample_companies`)."""
        return self.data if self.data else self.sample_companies


@experimental
class DealportSearch(KernelBaseModel, TextSearch):
    """A search connector that queries cited US company Records via the Dealport REST API."""

    settings: DealportSettings
    preview_only: bool = True

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        preview_only: bool = True,
        env_file_path: str | None = None,
        env_file_encoding: str | None = None,
    ) -> None:
        """Initialize a new instance of DealportSearch.

        Args:
            api_key: Optional Dealport API key overriding DP_API_KEY.
            base_url: Optional Dealport base URL overriding DP_BASE_URL.
            preview_only: When True (default), calls POST /api/v1/companies/preview ($0.00)
                to return matching counts and sample Records without balance spend. When False,
                calls GET /api/v1/companies for paginated company Records.
            env_file_path: Optional path to a .env file.
            env_file_encoding: Optional encoding for the .env file.
        """
        settings_kwargs: dict[str, Any] = {
            "api_key": api_key,
            "env_file_path": env_file_path,
            "env_file_encoding": env_file_encoding,
        }
        if base_url is not None:
            settings_kwargs["base_url"] = base_url
        try:
            settings = DealportSettings(**settings_kwargs)
        except ValidationError as ex:
            raise ServiceInitializationError("Failed to create Dealport settings.") from ex

        super().__init__(settings=settings, preview_only=preview_only)  # type: ignore[call-arg]

    @override
    async def search(
        self,
        query: str,
        output_type: type[str] | type[TSearchResult] | Literal["Any"] = str,
        *,
        filter: OptionalOneOrList[Callable[..., Any] | str] = None,
        skip: int = 0,
        top: int = 5,
        include_total_count: bool = False,
        **kwargs: Any,
    ) -> "KernelSearchResults[TSearchResult]":
        try:
            options = SearchOptions(
                filter=filter,
                skip=skip,
                top=top,
                include_total_count=include_total_count,
                **kwargs,
            )
        except ValidationError as ex:
            raise ServiceInvalidRequestError(f"Invalid search options: {ex}") from ex
        response = await self._inner_search(query=query, options=options)
        results_stream: Any = (
            self._get_result_strings(response)
            if output_type is str
            else self._get_text_search_results(response)
            if output_type is TextSearchResult
            else self._get_company_records(response)
        )
        return KernelSearchResults(
            results=results_stream,
            total_count=self._get_total_count(response, options),
            metadata=self._get_metadata(response),
        )

    async def _get_result_strings(self, response: DealportSearchResponse) -> AsyncIterable[str]:
        for record in response.records:
            yield record.format_summary()

    async def _get_text_search_results(self, response: DealportSearchResponse) -> AsyncIterable[TextSearchResult]:
        for record in response.records:
            yield TextSearchResult(
                name=record.name,
                value=record.format_summary(),
                link=record.resolve_link(self.settings.base_url),
            )

    async def _get_company_records(self, response: DealportSearchResponse) -> AsyncIterable[DealportCompanyRecord]:
        for record in response.records:
            yield record

    def _get_metadata(self, response: DealportSearchResponse) -> dict[str, Any]:
        metadata = dict(response.meta)
        if response.matching_count is not None:
            metadata["matching_count"] = response.matching_count
        return metadata

    def _get_total_count(self, response: DealportSearchResponse, options: SearchOptions) -> int | None:
        if not options.include_total_count:
            return None
        if response.matching_count is not None:
            return response.matching_count
        total = response.meta.get("total")
        if isinstance(total, int):
            return total
        return len(response.records)

    def _validate_options(self, options: SearchOptions) -> None:
        if options.top <= 0:
            raise ServiceInvalidRequestError("top value must be greater than 0.")
        if options.top > 100:
            raise ServiceInvalidRequestError("top value must be less than or equal to 100.")
        if options.skip < 0:
            raise ServiceInvalidRequestError("skip value must be greater than or equal to 0.")

    def _parse_filter_lambda(self, filter_lambda: Callable[..., Any] | str) -> list[dict[str, str]]:
        """Parse a string lambda or Python callable into validated {field: value} dicts."""
        expr = filter_lambda if isinstance(filter_lambda, str) else getsource(filter_lambda).strip()
        tree = ast.parse(expr, mode="eval")
        visitor = SearchLambdaVisitor(valid_parameters=QUERY_PARAMETERS)
        visitor.visit(tree.body)
        return visitor.filters

    def _coerce_filter_value(self, field: str, raw_value: Any) -> str | int | bool:
        if field in BOOLEAN_PARAMETERS:
            if isinstance(raw_value, bool):
                return raw_value
            return str(raw_value).strip().lower() in {"1", "true", "yes"}
        if field in INTEGER_PARAMETERS:
            return int(raw_value)
        if field == "state":
            return str(raw_value).strip().upper()
        return str(raw_value).strip()

    def _build_request_parameters(self, query: str, options: SearchOptions) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if query and query.strip():
            params["q"] = query.strip()
        if not self.preview_only:
            params["limit"] = options.top
            if options.skip:
                params["offset"] = options.skip

        if not options.filter:
            return params

        filters = options.filter if isinstance(options.filter, list) else [options.filter]
        for item in filters:
            try:
                for parsed in self._parse_filter_lambda(item):
                    for field, value in parsed.items():
                        params[field] = self._coerce_filter_value(field, value)
            except Exception as exc:
                logger.warning(f"Failed to parse filter lambda: {item}, ignoring filter. Error: {exc}")
        return params

    async def _inner_search(self, query: str, options: SearchOptions) -> DealportSearchResponse:
        self._validate_options(options)
        base = self.settings.base_url.rstrip("/")
        params = self._build_request_parameters(query, options)
        headers = {
            "Authorization": f"Bearer {self.settings.api_key.get_secret_value()}",
            "Accept": "application/json",
            "User-Agent": SEMANTIC_KERNEL_USER_AGENT,
        }

        try:
            async with AsyncClient(timeout=10) as client:
                if self.preview_only:
                    url = f"{base}/api/v1/companies/preview"
                    response = await client.post(url, headers=headers, json=params)
                else:
                    url = f"{base}/api/v1/companies"
                    query_params = {
                        key: ("1" if val is True else str(val))
                        for key, val in params.items()
                        if val is not False and val is not None
                    }
                    response = await client.get(url, headers=headers, params=query_params)
                response.raise_for_status()
                parsed = DealportSearchResponse.model_validate_json(response.text)
                if self.preview_only and parsed.sample_companies:
                    parsed.sample_companies = parsed.sample_companies[options.skip : options.skip + options.top]
                return parsed
        except HTTPStatusError as ex:
            logger.error(f"Failed to get Dealport search results: {ex}")
            raise ServiceInvalidRequestError("Failed to get search results.") from ex
        except RequestError as ex:
            logger.error(f"Client error occurred while querying Dealport: {ex}")
            raise ServiceInvalidRequestError("A client error occurred while getting search results.") from ex
        except Exception as ex:
            logger.error(f"Unexpected error occurred while querying Dealport: {ex}")
            raise ServiceInvalidRequestError("An unexpected error occurred while getting search results.") from ex
