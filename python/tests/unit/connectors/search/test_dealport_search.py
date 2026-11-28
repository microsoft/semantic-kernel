# Copyright (c) Microsoft. All rights reserved.

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from semantic_kernel.connectors import search as search_exports
from semantic_kernel.connectors.dealport import (
    DealportCompanyRecord,
    DealportSearch,
    DealportSearchResponse,
    DealportSettings,
)
from semantic_kernel.data.text_search import TextSearchResult
from semantic_kernel.exceptions import ServiceInitializationError, ServiceInvalidRequestError


@pytest.fixture
def async_client_mock():
    """Mock httpx.AsyncClient context manager for DealportSearch."""
    mock_client = AsyncMock()
    with patch("semantic_kernel.connectors.dealport.AsyncClient.__aenter__", return_value=mock_client):
        yield mock_client


def test_dealport_search_init_and_lazy_export(dealport_unit_test_env):
    """Test DealportSearch initialization from environment and lazy module export."""
    search = DealportSearch()
    assert isinstance(search.settings, DealportSettings)
    assert search.settings.api_key.get_secret_value() == "dp_test_key"
    assert search.settings.base_url == "https://app.dealport.com"
    assert search.preview_only is True
    assert search_exports.DealportSearch is DealportSearch
    assert "DealportSearch" in dir(search_exports)


@pytest.mark.parametrize("exclude_list", [["DP_API_KEY"]], indirect=True)
def test_dealport_search_init_validation_error(dealport_unit_test_env):
    """Test DealportSearch raises ServiceInitializationError when DP_API_KEY is missing."""
    with pytest.raises(ServiceInitializationError, match="Failed to create Dealport settings"):
        DealportSearch(env_file_path="nonexistent.env")


async def test_preview_search_sample_decoding_and_city_filter(dealport_unit_test_env, async_client_mock):
    """Test default zero-cost preview search using `sample`, `unquote_plus`, and `city` -> `cities`."""
    payload = {
        "matching_count": 142,
        "matching_count_more": False,
        "board_url": "https://app.dealport.com/companies/find?state=NY",
        "sample": [
            {
                "id": "cmp_001",
                "name": "Empire Commercial HVAC Inc",
                "domain": "empirehvac.example.com",
                "city": "New York",
                "state": "NY",
                "naics": ["238220", "333415"],
            },
            {
                "id": "cmp_002",
                "name": "Hudson Mechanical Systems",
                "city": "New York",
                "state": "NY",
                "summary": "Filed NY mechanical contractor, 28 employees, independent business.",
            },
            {
                "id": "cmp_003",
                "name": "Extra Sample Excluded By Top",
                "city": "New York",
                "state": "NY",
            },
        ],
    }
    mock_http_response = MagicMock()
    mock_http_response.text = json.dumps(payload)
    async_client_mock.post.return_value = mock_http_response

    connector = DealportSearch()
    results = await connector.search(
        "Empire",
        filter=[
            "lambda x: x.state == 'ny'",
            "lambda x: x.city == 'New York'",
            "lambda x: x.naics == '238220,333415'",
            "lambda x: x.min_employees == 15",
            "lambda x: x.min_revenue == 1500000.5",
            "lambda x: x.independent == 'true'",
        ],
        top=2,
        include_total_count=True,
    )

    items = [item async for item in results.results]
    assert items == [
        "Empire Commercial HVAC Inc | New York | NY | NAICS 238220, 333415 | empirehvac.example.com",
        "Filed NY mechanical contractor, 28 employees, independent business.",
    ]
    assert results.total_count == 142
    assert results.metadata == {
        "matching_count": 142,
        "matching_count_more": False,
        "board_url": "https://app.dealport.com/companies/find?state=NY",
    }

    async_client_mock.post.assert_awaited_once()
    call_args = async_client_mock.post.call_args
    assert call_args.args[0] == "https://app.dealport.com/api/v1/companies/preview"
    assert call_args.kwargs["json"] == {
        "q": "Empire",
        "state": "NY",
        "cities": ["New York"],
        "naics": ["238220", "333415"],
        "min_employees": 15,
        "min_revenue": 1500000.5,
        "independent": True,
    }


async def test_assigned_callable_and_function_filters(dealport_unit_test_env, async_client_mock):
    """Test assigned lambda variables, tuple-assigned lambdas, and single-return filter functions."""
    mock_http_response = MagicMock()
    mock_http_response.text = json.dumps({"matching_count": 12, "sample": []})
    async_client_mock.post.return_value = mock_http_response

    state_filter = lambda x: x.state == "OH"  # noqa: E731
    city_filter, county_filter = (
        lambda x: x.city == "New Albany",
        lambda x: x.county == "Franklin",
    )

    def employee_filter(x):
        """Filter minimum headcount."""
        return x.min_employees == 20 and x.independent == True  # noqa: E712

    connector = DealportSearch()
    await connector.search(
        "",
        filter=[
            state_filter,
            city_filter,
            county_filter,
            employee_filter,
            lambda x: x.domain == "acme+co.example.com",
        ],
    )

    sent_json = async_client_mock.post.call_args.kwargs["json"]
    assert sent_json == {
        "state": "OH",
        "cities": ["New Albany"],
        "counties": ["Franklin"],
        "min_employees": 20,
        "independent": True,
        "domain": "acme+co.example.com",
    }


@pytest.mark.parametrize(
    "bad_filter",
    [
        "",
        "not valid python ===",
        "lambda x: x.unsupported_field == 'OH'",
        "lambda x: x.state != 'OH'",
        "lambda x: x.state == 'OH' or x.state == 'TX'",
        "lambda x: not (x.state == 'OH')",
        "lambda x: True",
        "lambda x: x.min_employees == -5",
        "lambda x: x.independent == 'maybe'",
        123,
    ],
)
async def test_invalid_filters_rejected_without_sending_request(dealport_unit_test_env, async_client_mock, bad_filter):
    """Test invalid or unparseable filters raise ServiceInvalidRequestError instead of dropping filters."""
    connector = DealportSearch(preview_only=False)
    with pytest.raises(ServiceInvalidRequestError):
        await connector.search("HVAC", filter=bad_filter)
    async_client_mock.get.assert_not_awaited()
    async_client_mock.post.assert_not_awaited()


async def test_full_company_search_array_naics_cursor_and_none_total(dealport_unit_test_env, async_client_mock):
    """Test paid GET /api/v1/companies with array NAICS, cursor pagination, city->cities CSV, and None total_count."""
    payload = {
        "data": [
            {
                "id": "cmp_900",
                "name": "Summit Roofing Partners",
                "city": "Columbus",
                "state": "OH",
                "naics": ["238160", "236220"],
            }
        ],
        "next_cursor": "25",
    }
    mock_http_response = MagicMock()
    mock_http_response.text = json.dumps(payload)
    async_client_mock.get.return_value = mock_http_response

    company_filter = lambda x: x.state == "oh" and x.city == "Columbus, Dublin" and x.naics == "238160,236220"  # noqa: E731

    connector = DealportSearch(base_url="https://app.dealport.com/", preview_only=False)
    text_results = await connector.search(
        "Summit",
        output_type=TextSearchResult,
        filter=company_filter,
        top=25,
        cursor="25",
        include_total_count=True,
    )
    items = [item async for item in text_results.results]
    assert len(items) == 1
    assert isinstance(items[0], TextSearchResult)
    assert items[0].name == "Summit Roofing Partners"
    assert items[0].value == "Summit Roofing Partners | Columbus | OH | NAICS 238160, 236220"
    assert items[0].link == "https://app.dealport.com/records/cmp_900"
    assert text_results.total_count is None
    assert text_results.metadata == {"next_cursor": "25"}

    record_results = await connector.search("Summit", output_type=DealportCompanyRecord, top=50)
    records = [rec async for rec in record_results.results]
    assert len(records) == 1
    assert isinstance(records[0], DealportCompanyRecord)
    assert records[0].id == "cmp_900"
    assert records[0].naics == ["238160", "236220"]
    assert record_results.total_count is None

    first_call_kwargs = async_client_mock.get.call_args_list[0].kwargs
    assert first_call_kwargs["params"] == {
        "q": "Summit",
        "limit": "25",
        "cursor": "25",
        "state": "OH",
        "cities": "Columbus,Dublin",
        "naics": "238160,236220",
    }
    second_call_kwargs = async_client_mock.get.call_args_list[1].kwargs
    assert second_call_kwargs["params"] == {"q": "Summit", "limit": "50"}


@pytest.mark.parametrize(
    ("preview_only", "top", "skip", "cursor", "expected_msg"),
    [
        (True, 0, 0, None, "Invalid search options"),
        (True, 51, 0, None, "top value must be less than or equal to 50"),
        (False, 51, 0, None, "top value must be less than or equal to 50"),
        (True, 5, -1, None, "Invalid search options"),
        (False, 5, 10, None, "Nonzero skip is not supported when preview_only is False"),
        (True, 5, 0, "25", "cursor pagination is only supported when preview_only is False"),
        (False, 5, 0, "   ", "cursor must be a non-empty string"),
    ],
)
async def test_dealport_search_option_validation(
    dealport_unit_test_env,
    async_client_mock,
    preview_only,
    top,
    skip,
    cursor,
    expected_msg,
):
    """Test DealportSearch option bounds and cursor/skip validation across preview and paid modes."""
    connector = DealportSearch(preview_only=preview_only)
    with pytest.raises(ServiceInvalidRequestError, match=expected_msg):
        await connector.search("HVAC", top=top, skip=skip, cursor=cursor)
    async_client_mock.get.assert_not_awaited()
    async_client_mock.post.assert_not_awaited()


async def test_dealport_search_http_and_client_errors(dealport_unit_test_env, async_client_mock):
    """Test DealportSearch maps HTTP and transport errors to ServiceInvalidRequestError."""
    connector = DealportSearch()

    bad_resp = MagicMock()
    bad_resp.raise_for_status.side_effect = httpx.HTTPStatusError("HTTP 402", request=MagicMock(), response=MagicMock())
    async_client_mock.post.return_value = bad_resp
    with pytest.raises(ServiceInvalidRequestError, match="Failed to get search results"):
        await connector.search("HVAC")

    async_client_mock.post.side_effect = httpx.RequestError("Connection reset")
    with pytest.raises(ServiceInvalidRequestError, match="A client error occurred"):
        await connector.search("HVAC")

    async_client_mock.post.side_effect = RuntimeError("Unexpected")
    with pytest.raises(ServiceInvalidRequestError, match="An unexpected error occurred"):
        await connector.search("HVAC")


def test_dealport_record_aliases_and_response_fallback():
    """Test DealportCompanyRecord naics_codes alias, string NAICS, empty NAICS list, and sample fallback."""
    record = DealportCompanyRecord.model_validate({
        "id": "cmp_1",
        "name": "Acme Industrial",
        "city": "Dayton",
        "state": "OH",
        "naics_codes": ["332710"],
        "record_url": "https://dealport.com/custom",
    })
    assert record.resolve_link() == "https://dealport.com/custom"
    assert record.format_summary() == "Acme Industrial | Dayton | OH | NAICS 332710"

    str_naics_record = DealportCompanyRecord(id="cmp_2", name="Buckeye Plumbing", state="OH", naics="238220")
    assert str_naics_record.format_summary() == "Buckeye Plumbing | OH | NAICS 238220"

    empty_naics_record = DealportCompanyRecord(name="NoId", naics=[])
    assert empty_naics_record.format_summary() == "NoId"
    assert empty_naics_record.resolve_link() == "https://app.dealport.com"

    resp = DealportSearchResponse.model_validate({"sample": [record.model_dump()]})
    assert resp.records == [record]
    legacy_resp = DealportSearchResponse.model_validate({"sample_companies": [record.model_dump()]})
    assert legacy_resp.records == [record]
