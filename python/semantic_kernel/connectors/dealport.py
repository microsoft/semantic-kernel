# Copyright (c) Microsoft. All rights reserved.

import ast
import logging
import math
import re
import sys
import textwrap
from collections.abc import AsyncIterable, Callable
from inspect import getsourcelines
from typing import Any, ClassVar, Final, Literal
from urllib.parse import unquote_plus

from httpx import AsyncClient, HTTPStatusError, RequestError
from pydantic import AliasChoices, Field, SecretStr, ValidationError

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
MAX_PAGE_SIZE: Final[int] = 50
QUERY_PARAMETERS: Final[list[str]] = [
    "state",
    "city",
    "cities",
    "county",
    "counties",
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
}
NUMBER_PARAMETERS: Final[set[str]] = {
    "min_revenue",
    "max_revenue",
}
LIST_PARAMETERS: Final[dict[str, str]] = {
    "city": "cities",
    "cities": "cities",
    "county": "counties",
    "counties": "counties",
    "naics": "naics",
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
    naics: str | list[str] | None = Field(
        default=None,
        validation_alias=AliasChoices("naics", "naics_codes"),
    )
    summary: str | None = None
    record_url: str | None = None

    def format_summary(self) -> str:
        """Format a concise text summary for text-search results."""
        if self.summary:
            return self.summary
        parts: list[str] = [p for p in (self.name, self.city, self.state) if p]
        if isinstance(self.naics, str):
            clean_naics = self.naics.strip()
            if clean_naics:
                parts.append(f"NAICS {clean_naics}")
        elif isinstance(self.naics, list):
            codes = [code.strip() for code in self.naics if isinstance(code, str) and code.strip()]
            if codes:
                parts.append(f"NAICS {', '.join(codes)}")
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
    sample: list[DealportCompanyRecord] = Field(
        default_factory=list,
        validation_alias=AliasChoices("sample", "sample_companies"),
    )
    matching_count: int | None = None
    matching_count_more: bool | None = None
    next_cursor: str | None = None
    board_url: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)

    @property
    def records(self) -> list[DealportCompanyRecord]:
        """Company Records from either search (`data`) or preview (`sample`)."""
        return self.data if self.data else self.sample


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
                calls GET /api/v1/companies for cursor-paginated company Records.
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
        cursor: str | None = None,
        **kwargs: Any,
    ) -> "KernelSearchResults[TSearchResult]":
        if cursor is not None:
            kwargs["cursor"] = cursor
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
        if response.matching_count_more is not None:
            metadata["matching_count_more"] = response.matching_count_more
        if response.next_cursor is not None:
            metadata["next_cursor"] = response.next_cursor
        if response.board_url is not None:
            metadata["board_url"] = response.board_url
        return metadata

    def _get_total_count(self, response: DealportSearchResponse, options: SearchOptions) -> int | None:
        if not options.include_total_count:
            return None
        if response.matching_count is not None:
            return response.matching_count
        total = response.meta.get("total")
        if isinstance(total, int) and not isinstance(total, bool):
            return total
        return None

    def _validate_options(self, options: SearchOptions) -> None:
        if options.top <= 0:
            raise ServiceInvalidRequestError("top value must be greater than 0.")
        if options.top > MAX_PAGE_SIZE:
            raise ServiceInvalidRequestError(f"top value must be less than or equal to {MAX_PAGE_SIZE}.")
        if options.skip < 0:
            raise ServiceInvalidRequestError("skip value must be greater than or equal to 0.")
        if not self.preview_only and options.skip > 0:
            raise ServiceInvalidRequestError(
                "Nonzero skip is not supported when preview_only is False; pass cursor from metadata['next_cursor']."
            )
        raw_cursor = getattr(options, "cursor", None)
        if raw_cursor is not None:
            if self.preview_only:
                raise ServiceInvalidRequestError("cursor pagination is only supported when preview_only is False.")
            if not isinstance(raw_cursor, str) or not raw_cursor.strip():
                raise ServiceInvalidRequestError("cursor must be a non-empty string.")

    def _extract_callable_ast(self, filter_fn: Callable[..., Any]) -> ast.AST:
        """Extract the filter expression AST from a lambda or single-return function."""
        lines, start_lineno = getsourcelines(filter_fn)
        raw_source = "".join(lines)
        dedented = textwrap.dedent(raw_source)
        first_raw = next((line for line in lines if line.strip()), "")
        first_dedented = next((line for line in dedented.splitlines(True) if line.strip()), "")
        indent_offset = len(first_raw) - len(first_dedented)
        stripped = dedented.strip()

        tree: ast.AST
        try:
            eval_tree = ast.parse(stripped, mode="eval")
            if isinstance(eval_tree.body, ast.Lambda):
                return eval_tree.body
            tree = eval_tree
        except SyntaxError:
            try:
                tree = ast.parse(dedented, mode="exec")
            except SyntaxError:
                tree = ast.parse(f"_wrap({stripped})", mode="eval")

        if isinstance(tree, ast.Module) and len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef):
            fn_def = tree.body[0]
            stmts = [
                stmt
                for stmt in fn_def.body
                if not (
                    isinstance(stmt, ast.Expr)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                )
            ]
            if len(stmts) == 1 and isinstance(stmts[0], ast.Return) and stmts[0].value is not None:
                return stmts[0].value
            raise ValueError("Only single-expression filter functions are supported.")

        lambdas = [node for node in ast.walk(tree) if isinstance(node, ast.Lambda)]
        if len(lambdas) == 1:
            return lambdas[0]
        code_obj = getattr(filter_fn, "__code__", None)
        if len(lambdas) > 1 and code_obj is not None:
            positions = [
                (lineno, col)
                for lineno, _end_lineno, col, _end_col in code_obj.co_positions()
                if lineno is not None and col is not None
            ]
            matches = [
                node
                for node in lambdas
                if positions
                and all(
                    (node.lineno + start_lineno - 1, node.col_offset + indent_offset)
                    <= pos
                    <= (
                        (node.end_lineno or node.lineno) + start_lineno - 1,
                        (node.end_col_offset or node.col_offset) + indent_offset,
                    )
                    for pos in positions
                )
            ]
            if matches:
                matches.sort(
                    key=lambda node: (
                        (node.end_lineno or node.lineno) - node.lineno,
                        (node.end_col_offset or 0) - node.col_offset,
                    )
                )
                return matches[0]
        raise ValueError("Unable to extract a unique filter lambda expression.")

    def _validate_filter_ast(self, node: ast.AST) -> None:
        """Ensure the filter expression contains only supported equality and AND nodes."""
        body = node.body if isinstance(node, ast.Lambda) else node
        if isinstance(body, ast.Compare):
            return
        if isinstance(body, ast.BoolOp) and isinstance(body.op, ast.And):
            for child in body.values:
                self._validate_filter_ast(child)
            return
        raise ValueError(f"Unsupported filter expression node: {type(body).__name__}.")

    def _parse_filter_lambda(self, filter_lambda: Callable[..., Any] | str) -> list[dict[str, str]]:
        """Parse a string lambda or Python callable into validated, decoded {field: value} dicts."""
        if isinstance(filter_lambda, str):
            expr = filter_lambda.strip()
            if not expr:
                raise ValueError("Filter expression cannot be empty.")
            expr_node: ast.AST = ast.parse(expr, mode="eval").body
        elif callable(filter_lambda):
            expr_node = self._extract_callable_ast(filter_lambda)
        else:
            raise TypeError(f"Unsupported filter type: {type(filter_lambda).__name__}.")

        self._validate_filter_ast(expr_node)
        visitor = SearchLambdaVisitor(valid_parameters=QUERY_PARAMETERS)
        visitor.visit(expr_node)
        if not visitor.filters:
            raise ValueError("Filter expression did not produce any query conditions.")
        return [{field: unquote_plus(value) for field, value in item.items()} for item in visitor.filters]

    def _coerce_scalar_filter_value(self, field: str, raw_value: str) -> str | int | float | bool:
        cleaned = raw_value.strip()
        if field in BOOLEAN_PARAMETERS:
            lowered = cleaned.lower()
            if lowered in {"1", "true", "yes"}:
                return True
            if lowered in {"0", "false", "no"}:
                return False
            raise ValueError(f"Invalid boolean value for '{field}': {raw_value!r}.")
        if field in INTEGER_PARAMETERS:
            parsed_int = int(cleaned)
            if parsed_int < 0:
                raise ValueError(f"'{field}' must be greater than or equal to 0.")
            return parsed_int
        if field in NUMBER_PARAMETERS:
            if re.fullmatch(r"[+-]?\d+", cleaned):
                parsed_num: int | float = int(cleaned)
            else:
                parsed_num = float(cleaned)
            if not math.isfinite(parsed_num) or parsed_num < 0:
                raise ValueError(f"'{field}' must be a finite non-negative number.")
            return parsed_num
        if not cleaned:
            raise ValueError(f"Filter value for '{field}' cannot be empty.")
        if field == "state":
            return cleaned.upper()
        return cleaned

    def _apply_filter_value(self, params: dict[str, Any], field: str, raw_value: str) -> None:
        if field in LIST_PARAMETERS:
            target_field = LIST_PARAMETERS[field]
            splitter = r"[\s,]+" if target_field == "naics" else r","
            items = [part.strip() for part in re.split(splitter, raw_value) if part.strip()]
            if not items:
                raise ValueError(f"Filter value for '{field}' cannot be empty.")
            existing: list[str] = list(params.get(target_field, []))
            for item in items:
                if item not in existing:
                    existing.append(item)
            params[target_field] = existing
            return
        params[field] = self._coerce_scalar_filter_value(field, raw_value)

    def _build_request_parameters(self, query: str, options: SearchOptions) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if query and query.strip():
            params["q"] = query.strip()
        if not self.preview_only:
            params["limit"] = options.top
            raw_cursor = getattr(options, "cursor", None)
            if isinstance(raw_cursor, str) and raw_cursor.strip():
                params["cursor"] = raw_cursor.strip()

        if options.filter is None:
            return params

        filters = options.filter if isinstance(options.filter, list) else [options.filter]
        if not filters:
            return params
        for item in filters:
            try:
                for parsed in self._parse_filter_lambda(item):
                    for field, value in parsed.items():
                        self._apply_filter_value(params, field, value)
            except Exception as exc:
                raise ServiceInvalidRequestError(f"Invalid filter expression {item!r}: {exc}") from exc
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
                    query_params: dict[str, str] = {}
                    for key, val in params.items():
                        if val is False or val is None:
                            continue
                        if val is True:
                            query_params[key] = "1"
                        elif isinstance(val, list):
                            query_params[key] = ",".join(str(entry) for entry in val)
                        else:
                            query_params[key] = str(val)
                    response = await client.get(url, headers=headers, params=query_params)
                response.raise_for_status()
                parsed = DealportSearchResponse.model_validate_json(response.text)
                if self.preview_only and parsed.sample:
                    parsed.sample = parsed.sample[options.skip : options.skip + options.top]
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
