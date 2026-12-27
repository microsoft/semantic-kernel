# Copyright (c) Microsoft. All rights reserved.

import json
from collections import OrderedDict
from unittest.mock import AsyncMock, MagicMock, Mock

import httpx
import pytest

from semantic_kernel.connectors.openapi_plugin import OpenAPIFunctionExecutionParameters
from semantic_kernel.connectors.openapi_plugin.models.rest_api_operation import RestApiOperation
from semantic_kernel.connectors.openapi_plugin.models.rest_api_parameter import RestApiParameter
from semantic_kernel.connectors.openapi_plugin.models.rest_api_parameter_location import (
    RestApiParameterLocation,
)
from semantic_kernel.connectors.openapi_plugin.models.rest_api_payload import RestApiPayload
from semantic_kernel.connectors.openapi_plugin.models.rest_api_payload_property import RestApiPayloadProperty
from semantic_kernel.connectors.openapi_plugin.openapi_manager import OpenApiRunner
from semantic_kernel.connectors.openapi_plugin.server_url_validator import ServerUrlValidationOptions
from semantic_kernel.exceptions import FunctionExecutionException
from semantic_kernel.functions import KernelArguments, KernelPlugin


def test_build_full_url():
    runner = OpenApiRunner({})
    base_url = "http://example.com"
    query_string = "param1=value1&param2=value2"
    expected_url = "http://example.com?param1=value1&param2=value2"
    assert runner.build_full_url(base_url, query_string) == expected_url


def test_build_operation_url():
    runner = OpenApiRunner({})
    operation = MagicMock()
    operation.build_operation_url.return_value = "http://example.com"
    operation.build_query_string.return_value = "param1=value1"
    arguments = {}
    expected_url = "http://example.com?param1=value1"
    assert runner.build_operation_url(operation, arguments) == expected_url


def test_build_json_payload_dynamic_payload():
    runner = OpenApiRunner({}, enable_dynamic_payload=True)

    mock_property1 = Mock()
    mock_property2 = Mock()
    mock_property1.freeze = MagicMock()
    mock_property2.freeze = MagicMock()

    payload_metadata = RestApiPayload(
        media_type="application/json",
        properties=[mock_property1, mock_property2],
        description=None,
        schema=None,
    )
    arguments = {"property1": "value1", "property2": "value2"}

    runner.build_json_object = MagicMock(return_value={"property1": "value1", "property2": "value2"})

    payload_metadata.description = "A dynamic payload"
    assert payload_metadata.description == "A dynamic payload"

    payload_metadata.freeze()

    mock_property1.freeze.assert_called_once()
    mock_property2.freeze.assert_called_once()

    with pytest.raises(
        FunctionExecutionException, match="This `RestApiPayload` instance is frozen and cannot be modified."
    ):
        payload_metadata.description = "Should raise error"

    content, media_type = runner.build_json_payload(payload_metadata, arguments)

    runner.build_json_object.assert_called_once_with(payload_metadata.properties, arguments)
    assert content == '{"property1": "value1", "property2": "value2"}'
    assert media_type == "application/json"


def test_build_json_payload_no_metadata():
    runner = OpenApiRunner({}, enable_dynamic_payload=True)
    arguments = {}

    with pytest.raises(
        FunctionExecutionException, match="Payload can't be built dynamically due to the missing payload metadata."
    ):
        runner.build_json_payload(None, arguments)


def test_build_json_payload_static_payload():
    runner = OpenApiRunner({}, enable_dynamic_payload=False)
    arguments = {runner.payload_argument_name: '{"key": "value"}'}

    content, media_type = runner.build_json_payload(None, arguments)

    assert content == '{"key": "value"}'
    assert media_type == '{"key": "value"}'


def test_build_json_payload_no_payload():
    runner = OpenApiRunner({}, enable_dynamic_payload=False)
    arguments = {}

    with pytest.raises(
        FunctionExecutionException, match=f"No payload is provided by the argument '{runner.payload_argument_name}'."
    ):
        runner.build_json_payload(None, arguments)


def test_build_json_object():
    runner = OpenApiRunner({})
    properties = [MagicMock()]
    properties[0].name = "prop1"
    properties[0].type = "string"
    properties[0].is_required = True
    properties[0].properties = []
    arguments = {"prop1": "value1"}
    result = runner.build_json_object(properties, arguments)
    assert result == {"prop1": "value1"}


def test_build_json_object_missing_required_argument():
    runner = OpenApiRunner({})
    properties = [MagicMock()]
    properties[0].name = "prop1"
    properties[0].type = "string"
    properties[0].is_required = True
    properties[0].properties = []
    arguments = {}
    with pytest.raises(FunctionExecutionException, match="No argument is found for the 'prop1' payload property."):
        runner.build_json_object(properties, arguments)


def test_build_json_object_recursive():
    runner = OpenApiRunner({})

    nested_property1 = Mock()
    nested_property1.name = "property1.nested_property1"
    nested_property1.type = "string"
    nested_property1.is_required = True
    nested_property1.properties = []

    nested_property2 = Mock()
    nested_property2.name = "property2.nested_property2"
    nested_property2.type = "integer"
    nested_property2.is_required = False
    nested_property2.properties = []

    nested_properties = [nested_property1, nested_property2]

    property1 = Mock()
    property1.name = "property1"
    property1.type = "object"
    property1.properties = nested_properties
    property1.is_required = True

    property2 = Mock()
    property2.name = "property2"
    property2.type = "string"
    property2.is_required = False
    property2.properties = []

    properties = [property1, property2]

    arguments = {
        "property1.nested_property1": "nested_value1",
        "property1.nested_property2": 123,
        "property2": "value2",
    }

    result = runner.build_json_object(properties, arguments)

    expected_result = {"property1": {"property1.nested_property1": "nested_value1"}, "property2": "value2"}

    assert result == expected_result


def test_build_json_object_recursive_missing_required_argument():
    runner = OpenApiRunner({})

    nested_property1 = MagicMock()
    nested_property1.name = "nested_property1"
    nested_property1.type = "string"
    nested_property1.is_required = True
    nested_property1.properties = []

    nested_property2 = MagicMock()
    nested_property2.name = "nested_property2"
    nested_property2.type = "integer"
    nested_property2.is_required = False
    nested_property2.properties = []

    nested_properties = [nested_property1, nested_property2]

    property1 = MagicMock()
    property1.name = "property1"
    property1.type = "object"
    property1.properties = nested_properties
    property1.is_required = True

    property2 = MagicMock()
    property2.name = "property2"
    property2.type = "string"
    property2.is_required = False
    property2.properties = []

    properties = [property1, property2]

    arguments = {
        "property1.nested_property2": 123,
        "property2": "value2",
    }

    with pytest.raises(
        FunctionExecutionException, match="No argument is found for the 'nested_property1' payload property."
    ):
        runner.build_json_object(properties, arguments)


def _create_customer_plugin(properties, sent, enable_payload_namespacing=False):
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "Customers", "version": "1.0"},
        "servers": [{"url": "https://api.example.com"}],
        "paths": {
            "/customers": {
                "post": {
                    "operationId": "createCustomer",
                    "requestBody": {
                        "content": {"application/json": {"schema": {"type": "object", "properties": properties}}}
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text="created")

    return KernelPlugin.from_openapi(
        plugin_name="customers",
        openapi_parsed_spec=spec,
        execution_settings=OpenAPIFunctionExecutionParameters(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
            enable_payload_namespacing=enable_payload_namespacing,
            # Skips the DNS lookup of the server, the mock transport never connects to it.
            allow_private_network_access=True,
        ),
    )


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object"},
        {"type": "object", "additionalProperties": {"type": "string"}},
        {"type": "object", "properties": {}},
    ],
)
async def test_free_form_object_argument_is_sent(kernel, schema):
    sent = []
    plugin = _create_customer_plugin({"email": {"type": "string"}, "metadata": schema}, sent)

    arguments = KernelArguments(email="a@example.com", metadata={"order_id": "6735"})
    await kernel.invoke(plugin["createCustomer"], arguments)

    assert sent == [{"email": "a@example.com", "metadata": {"order_id": "6735"}}]


async def test_free_form_object_is_omitted_without_argument(kernel):
    sent = []
    plugin = _create_customer_plugin({"email": {"type": "string"}, "metadata": {"type": "object"}}, sent)

    await kernel.invoke(plugin["createCustomer"], KernelArguments(email="a@example.com"))

    assert sent == [{"email": "a@example.com"}]


@pytest.mark.parametrize(
    ("enable_payload_namespacing", "arguments"),
    [
        (False, {"city": "Pune", "labels": {"kind": "home"}}),
        (True, {"address_city": "Pune", "address_labels": {"kind": "home"}}),
    ],
)
# A schema with properties can leave out the type, and OpenAPI 3.1 allows a list of types.
@pytest.mark.parametrize("object_type", [{"type": "object"}, {}, {"type": ["object", "null"]}])
async def test_nested_object_arguments_are_sent(kernel, object_type, enable_payload_namespacing, arguments):
    sent = []
    address = {**object_type, "properties": {"city": {"type": "string"}, "labels": {"type": "object"}}}
    plugin = _create_customer_plugin({"address": address}, sent, enable_payload_namespacing)

    await kernel.invoke(plugin["createCustomer"], KernelArguments(**arguments))

    assert sent == [{"address": {"city": "Pune", "labels": {"kind": "home"}}}]


@pytest.mark.parametrize("enable_payload_namespacing", [False, True])
@pytest.mark.parametrize(
    "properties",
    [
        {"city": {"type": "string"}},
        {"geo": {"type": "object", "properties": {"lat": {"type": "number"}}}},
    ],
)
@pytest.mark.parametrize("object_type", [{}, {"type": ["object", "null"]}])
async def test_nested_object_without_plain_type_is_omitted_without_arguments(
    kernel, object_type, properties, enable_payload_namespacing
):
    sent = []
    address = {**object_type, "properties": properties}
    plugin = _create_customer_plugin(
        {"email": {"type": "string"}, "address": address}, sent, enable_payload_namespacing
    )

    await kernel.invoke(plugin["createCustomer"], KernelArguments(email="a@example.com"))

    assert sent == [{"email": "a@example.com"}]


@pytest.mark.parametrize("object_type", [None, ["object", "null"]])
def test_build_json_object_checks_required_nested_property_only_with_arguments(object_type):
    city = RestApiPayloadProperty(name="city", type="string", properties=[], is_required=True)
    street = RestApiPayloadProperty(name="street", type="string", properties=[])
    address = RestApiPayloadProperty(name="address", type=object_type, properties=[city, street])
    runner = OpenApiRunner({})

    assert runner.build_json_object([address], {}) == {}
    assert runner.build_json_object([address], {"city": "Pune"}) == {"address": {"city": "Pune"}}
    with pytest.raises(FunctionExecutionException, match="No argument is found for the 'city' payload property."):
        runner.build_json_object([address], {"street": "MG Road"})


def test_build_operation_payload_no_request_body():
    runner = OpenApiRunner({})
    operation = MagicMock()
    operation.request_body = None
    arguments = {}
    assert runner.build_operation_payload(operation, arguments) == (None, None)


def test_get_argument_name_for_payload_no_namespacing():
    runner = OpenApiRunner({}, enable_payload_namespacing=False)
    assert runner.get_argument_name_for_payload("prop1") == "prop1"


def test_get_argument_name_for_payload_with_namespacing():
    runner = OpenApiRunner({}, enable_payload_namespacing=True)
    assert runner.get_argument_name_for_payload("prop1", "namespace") == "namespace.prop1"


def test_build_operation_payload_with_request_body():
    runner = OpenApiRunner({})

    request_body = RestApiPayload(
        media_type="application/json",
        properties=["property1", "property2"],
        description=None,
        schema=None,
    )
    operation = Mock(spec=RestApiOperation)
    operation.request_body = request_body

    arguments = {"property1": "value1", "property2": "value2"}

    runner.build_json_payload = MagicMock(
        return_value=('{"property1": "value1", "property2": "value2"}', "application/json")
    )

    payload, media_type = runner.build_operation_payload(operation, arguments)

    runner.build_json_payload.assert_called_once_with(request_body, arguments)
    assert payload == '{"property1": "value1", "property2": "value2"}'
    assert media_type == "application/json"


def test_build_operation_payload_without_request_body():
    runner = OpenApiRunner({})

    operation = Mock(spec=RestApiOperation)
    operation.request_body = None

    arguments = {runner.payload_argument_name: '{"property1": "value1"}'}

    runner.build_json_payload = MagicMock(return_value=('{"property1": "value1"}', "application/json"))

    payload, media_type = runner.build_operation_payload(operation, arguments)

    runner.build_json_payload.assert_not_called()
    assert payload is None
    assert media_type is None


def test_build_operation_payload_no_request_body_no_payload_argument():
    runner = OpenApiRunner({})

    operation = Mock(spec=RestApiOperation)
    operation.request_body = None

    arguments = {}

    payload, media_type = runner.build_operation_payload(operation, arguments)

    assert payload is None
    assert media_type is None


def test_get_first_response_media_type():
    runner = OpenApiRunner({})
    responses = OrderedDict()
    response = MagicMock()
    response.media_type = "application/xml"
    responses["200"] = response
    assert runner._get_first_response_media_type(responses) == "application/xml"


def test_get_first_response_media_type_default():
    runner = OpenApiRunner({})
    responses = OrderedDict()
    assert runner._get_first_response_media_type(responses) == runner.media_type_application_json


async def test_run_operation():
    runner = OpenApiRunner(
        {}, server_url_validation_options=ServerUrlValidationOptions(allowed_base_urls=["http://example.com"])
    )
    operation = MagicMock()
    arguments = {}
    options = MagicMock()
    options.server_url_override = None
    options.api_host_url = None
    operation.build_headers.return_value = {"header": "value"}
    operation.method = "GET"
    runner.build_operation_url = MagicMock(return_value="http://example.com")
    runner.build_operation_payload = MagicMock(return_value=('{"key": "value"}', "application/json"))

    response = MagicMock()
    response.media_type = "application/json"
    operation.responses = OrderedDict([("200", response)])

    async def mock_request(*args, **kwargs):
        response = MagicMock()
        response.text = "response text"
        return response

    runner.http_client = AsyncMock()
    runner.http_client.request = mock_request

    runner.auth_callback = AsyncMock(return_value={"Authorization": "Bearer token"})

    runner.http_client.headers = {"header": "client-value"}

    result = await runner.run_operation(operation, arguments, options)
    assert result == "response text"


@pytest.mark.parametrize(
    ("method", "route", "is_allowed"),
    [
        ("GET", "safe", True),
        ("POST", "safe", True),
        ("GET", "SAFE", False),
        ("POST", "SAFE", False),
    ],
)
async def test_run_operation_enforces_allowed_base_url_path_case_before_authentication(method, route, is_allowed):
    runner = OpenApiRunner(
        {},
        server_url_validation_options=ServerUrlValidationOptions(
            allowed_base_urls=["https://api.example.com/api/safe"]
        ),
    )
    operation = RestApiOperation(
        id="caseSensitiveOperation",
        method=method,
        servers=[{"url": "https://api.example.com"}],
        path="/api/{route}",
        params=[
            RestApiParameter(
                name="route",
                type="string",
                location=RestApiParameterLocation.PATH,
                is_required=True,
            )
        ],
    )
    response = MagicMock()
    response.text = "response text"
    runner.http_client = AsyncMock()
    runner.http_client.headers = {}
    runner.http_client.request = AsyncMock(return_value=response)
    runner.auth_callback = AsyncMock(return_value={"Authorization": "******"})

    if is_allowed:
        result = await runner.run_operation(operation, {"route": route})

        assert result == "response text"
        runner.auth_callback.assert_awaited_once_with()
        runner.http_client.request.assert_awaited_once()
        request = runner.http_client.request.await_args.kwargs
        assert request["method"] == method
        assert request["url"] == "https://api.example.com/api/safe"
        assert request["headers"]["Authorization"] == "******"
    else:
        with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
            await runner.run_operation(operation, {"route": route})

        runner.auth_callback.assert_not_awaited()
        runner.http_client.request.assert_not_awaited()


@pytest.mark.parametrize(
    ("allowed_base_url", "url", "is_allowed"),
    [
        ("https://api.example.com/api", "https://api.example.com/api/.", True),
        ("https://api.example.com/api", "https://api.example.com/api/users/..", True),
        ("https://api.example.com/api/", "https://api.example.com/api/.", False),
        ("https://api.example.com/api/", "https://api.example.com/api/users/..", False),
        ("https://api.example.com/api/", "https://api.example.com/api//.", True),
        ("https://api.example.com/api//", "https://api.example.com/api//.", False),
    ],
)
async def test_run_operation_enforces_allowed_base_url_with_wire_targets(allowed_base_url, url, is_allowed):
    runner = OpenApiRunner(
        {},
        server_url_validation_options=ServerUrlValidationOptions(allowed_base_urls=[allowed_base_url]),
    )
    operation = MagicMock()
    operation.method = "GET"
    operation.build_headers.return_value = {}
    operation.responses = OrderedDict()
    runner.build_operation_url = MagicMock(return_value=url)
    runner.build_operation_payload = MagicMock(return_value=(None, None))
    response = MagicMock()
    response.text = "response text"
    runner.http_client = AsyncMock()
    runner.http_client.headers = {}
    runner.http_client.request = AsyncMock(return_value=response)
    runner.auth_callback = AsyncMock(return_value={"Authorization": "******"})

    if is_allowed:
        result = await runner.run_operation(operation)
        assert result == "response text"
        runner.auth_callback.assert_awaited_once_with()
        runner.http_client.request.assert_awaited_once()
    else:
        with pytest.raises(FunctionExecutionException, match="allowed base URLs"):
            await runner.run_operation(operation)
        runner.auth_callback.assert_not_awaited()
        runner.http_client.request.assert_not_awaited()


async def test_run_operation_blocks_disallowed_url_before_request():
    runner = OpenApiRunner({})
    operation = MagicMock()
    operation.method = "GET"
    runner.build_operation_url = MagicMock(return_value="https://127.0.0.1/latest/meta-data/")
    runner.http_client = AsyncMock()
    runner.http_client.request = AsyncMock()

    with pytest.raises(FunctionExecutionException, match="loopback"):
        await runner.run_operation(operation, {}, None)

    operation.build_headers.assert_not_called()
    runner.http_client.request.assert_not_called()


async def test_run_operation_blocks_server_variable_ssrf_before_request():
    runner = OpenApiRunner({})
    operation = RestApiOperation(
        id="getCloudMetadata",
        method="GET",
        servers=[
            {
                "url": "https://{api_server}/",
                "variables": {"api_server": {"default": "api.example.com"}},
            }
        ],
        path="latest/meta-data/",
    )
    runner.http_client = AsyncMock()
    runner.http_client.request = AsyncMock()

    with pytest.raises(FunctionExecutionException, match="link-local"):
        await runner.run_operation(operation, {"api_server": "169.254.169.254"}, None)

    runner.http_client.request.assert_not_called()
