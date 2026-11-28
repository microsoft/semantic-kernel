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


async def test_preview_search_strings_and_filters(dealport_unit_test_env, async_client_mock):
    """Test default zero-cost preview search and lambda filter parsing."""
    payload = {
        "matching_count": 142,
        "sample_companies": [
            {
                "id": "cmp_001",
                "name": "Buckeye Commercial HVAC Inc",
                "domain": "buckeyehvac.example.com",
                "city": "Columbus",
                "state": "OH",
                "naics": "238220",
            },
            {
                "id": "cmp_002",
                "name": "Midwest Mechanical Systems",
                "city": "Dayton",
                "state": "OH",
                "summary": "Filed Ohio mechanical license, 28 employees, independent contractor.",
            },
        ],
    }
    mock_http_response = MagicMock()
    mock_http_response.text = json.dumps(payload)
    async_client_mock.post.return_value = mock_http_response

    connector = DealportSearch()
    results = await connector.search(
        "Buckeye",
        filter=[
            "lambda x: x.state == 'oh'",
            "lambda x: x.min_employees == 15",
            "lambda x: x.independent == 'true'",
        ],
        top=2,
        include_total_count=True,
    )

    items = [item async for item in results.results]
    assert items == [
        "Buckeye Commercial HVAC Inc | Columbus | OH | NAICS 238220 | buckeyehvac.example.com",
        "Filed Ohio mechanical license, 28 employees, independent contractor.",
    ]
    assert results.total_count == 142
    assert results.metadata == {"matching_count": 142}

    async_client_mock.post.assert_awaited_once()
    call_args = async_client_mock.post.call_args
    assert call_args.args[0] == "https://app.dealport.com/api/v1/companies/preview"
    assert call_args.kwargs["json"] == {
        "q": "Buckeye",
        "state": "OH",
        "min_employees": 15,
        "independent": True,
    }


async def test_full_company_search_text_search_results_and_records(dealport_unit_test_env, async_client_mock):
    """Test paginated company Record search returning TextSearchResult and DealportCompanyRecord."""
    payload = {
        "data": [
            {
                "id": "cmp_900",
                "name": "Summit Roofing Partners",
                "city": "Cleveland",
                "state": "OH",
                "naics": "238160",
            }
        ],
        "meta": {"total": 19},
    }
    mock_http_response = MagicMock()
    mock_http_response.text = json.dumps(payload)
    async_client_mock.get.return_value = mock_http_response

    connector = DealportSearch(base_url="https://app.dealport.com/", preview_only=False)
    text_results = await connector.search(
        "Summit",
        output_type=TextSearchResult,
        top=5,
        skip=10,
        include_total_count=True,
    )
    items = [item async for item in text_results.results]
    assert len(items) == 1
    assert isinstance(items[0], TextSearchResult)
    assert items[0].name == "Summit Roofing Partners"
    assert items[0].link == "https://app.dealport.com/records/cmp_900"
    assert text_results.total_count == 19

    record_results = await connector.search("Summit", output_type=DealportCompanyRecord)
    records = [rec async for rec in record_results.results]
    assert len(records) == 1
    assert isinstance(records[0], DealportCompanyRecord)
    assert records[0].id == "cmp_900"
    assert record_results.total_count is None

    first_call_kwargs = async_client_mock.get.call_args_list[0].kwargs
    assert first_call_kwargs["params"] == {"q": "Summit", "limit": "5", "offset": "10"}


@pytest.mark.parametrize(
    ("top", "skip", "expected_msg"),
    [
        (0, 0, "Invalid search options"),
        (101, 0, "top value must be less than or equal to 100"),
        (5, -1, "Invalid search options"),
    ],
)
async def test_dealport_search_option_validation(dealport_unit_test_env, top, skip, expected_msg):
    """Test DealportSearch option bounds validation."""
    connector = DealportSearch()
    with pytest.raises(ServiceInvalidRequestError, match=expected_msg):
        await connector.search("HVAC", top=top, skip=skip)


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


def test_dealport_record_custom_url_and_response_fallback():
    """Test DealportCompanyRecord link resolution and DealportSearchResponse fallback."""
    record = DealportCompanyRecord(id="cmp_1", name="Acme", record_url="https://dealport.com/custom")
    assert record.resolve_link() == "https://dealport.com/custom"
    empty_record = DealportCompanyRecord(name="NoId")
    assert empty_record.resolve_link() == "https://app.dealport.com"
    resp = DealportSearchResponse(sample_companies=[record])
    assert resp.records == [record]
