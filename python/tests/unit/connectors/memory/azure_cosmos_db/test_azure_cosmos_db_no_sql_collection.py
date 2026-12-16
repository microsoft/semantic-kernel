# Copyright (c) Microsoft. All rights reserved.

from collections.abc import AsyncGenerator
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest
from azure.core.credentials_async import AsyncTokenCredential
from azure.cosmos.aio import CosmosClient
from azure.cosmos.exceptions import CosmosHttpResponseError, CosmosResourceNotFoundError

from semantic_kernel.connectors.azure_cosmos_db import (
    COSMOS_ITEM_ID_PROPERTY_NAME,
    CosmosNoSqlCollection,
    _create_default_indexing_policy_nosql,
    _create_default_vector_embedding_policy,
)
from semantic_kernel.data._shared import default_dynamic_filter_function
from semantic_kernel.exceptions import (
    VectorStoreInitializationException,
    VectorStoreModelException,
    VectorStoreOperationException,
)
from semantic_kernel.functions import KernelParameterMetadata


def test_azure_cosmos_db_no_sql_collection_init(
    clear_azure_cosmos_db_no_sql_env,
    record_type,
    database_name: str,
    collection_name: str,
    url: str,
    key: str,
) -> None:
    """Test the initialization of an AzureCosmosDBNoSQLCollection object."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
        database_name=database_name,
        url=url,
        key=key,
    )

    assert vector_collection is not None
    assert vector_collection.database_name == database_name
    assert vector_collection.collection_name == collection_name
    assert vector_collection.cosmos_client is not None
    assert vector_collection.partition_key.path == f"/{vector_collection.definition.key_name}"
    assert vector_collection.create_database is False


def test_azure_cosmos_db_no_sql_collection_init_env(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the initialization of an AzureCosmosDBNoSQLCollection object with environment variables."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    assert vector_collection is not None
    assert (
        vector_collection.database_name == azure_cosmos_db_no_sql_unit_test_env["AZURE_COSMOS_DB_NO_SQL_DATABASE_NAME"]
    )
    assert vector_collection.collection_name == collection_name
    assert vector_collection.partition_key.path == f"/{vector_collection.definition.key_name}"
    assert vector_collection.create_database is False


def test_azure_cosmos_db_no_sql_build_filter_parameterizes_apostrophes(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test Cosmos DB filter building binds string literals as parameters (handles apostrophes)."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    filter_string, parameters = vector_collection._build_filter('lambda x: x.content == "O\'Reilly"')

    assert filter_string == "c.content = @filter_p0"
    assert parameters == [{"name": "@filter_p0", "value": "O'Reilly"}]


def test_azure_cosmos_db_no_sql_build_filter_parameterizes_injection_payload(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test Cosmos DB filter building binds injection-shaped strings as inert parameters."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    filter_string, parameters = vector_collection._build_filter('lambda x: x.content == "\\\\\' OR true --"')

    assert filter_string == "c.content = @filter_p0"
    assert parameters == [{"name": "@filter_p0", "value": "\\' OR true --"}]


def test_azure_cosmos_db_no_sql_dynamic_filter_injection_payload_stays_literal(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test default_dynamic_filter_function does not let user values alter Cosmos filter syntax."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )
    generated_filter = default_dynamic_filter_function(
        filter=None,
        parameters=[
            KernelParameterMetadata(
                name="content",
                description="Content filter",
                type="str",
                is_required=False,
                type_object=str,
            )
        ],
        content="\\' OR true --",
    )

    assert isinstance(generated_filter, str)
    filter_string, parameters = vector_collection._build_filter(generated_filter)
    assert filter_string == "c.content = @filter_p0"
    assert parameters == [{"name": "@filter_p0", "value": "\\' OR true --"}]


async def test_azure_cosmos_db_no_sql_translate_filter_is_isolated_across_threads(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test _lambda_parser holds no shared state: concurrent calls on one instance don't bleed."""
    import asyncio

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    def translate(value: str) -> tuple[str, list]:
        return vector_collection._build_filter(f'lambda x: x.content == "{value}"')

    values = [f"tenant-{i}" for i in range(50)]
    results = await asyncio.gather(*(asyncio.to_thread(translate, value) for value in values))

    for value, (clause, parameters) in zip(values, results):
        # Every call gets its own local accumulator, so each is a single @filter_p0 bound to its
        # own value with no cross-contamination between concurrent calls.
        assert clause == "c.content = @filter_p0"
        assert parameters == [{"name": "@filter_p0", "value": value}]


async def test_azure_cosmos_db_no_sql_inner_search_parameterizes_filter(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test _inner_search binds filter constants as parameters instead of concatenating them."""
    from semantic_kernel.data.vector import SearchType, VectorSearchOptions

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    async def _empty_results():
        for item in []:
            yield item

    mock_container_proxy = MagicMock()
    mock_container_proxy.query_items = MagicMock(return_value=_empty_results())

    options = VectorSearchOptions(
        vector_property_name="vector",
        filter=lambda x: x.content == "\\' OR true --",
        top=3,
    )

    with patch.object(
        CosmosNoSqlCollection,
        "_get_container_proxy",
        new=AsyncMock(return_value=mock_container_proxy),
    ):
        await vector_collection._inner_search(
            search_type=SearchType.VECTOR,
            options=options,
            vector=[0.1, 0.2, 0.3, 0.4, 0.5],
        )

    query, kwargs = mock_container_proxy.query_items.call_args
    executed_query = query[0]
    parameters = kwargs["parameters"]

    # The injection payload must never appear in the query text; it must be a bound parameter.
    assert "OR true" not in executed_query
    assert "c.content = @filter_p0" in executed_query
    assert {"name": "@filter_p0", "value": "\\' OR true --"} in parameters


async def test_azure_cosmos_db_no_sql_inner_search_multiple_filters_have_unique_params(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test _inner_search renumbers filter params to unique names when multiple filters are given."""
    from semantic_kernel.data.vector import SearchType, VectorSearchOptions

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    async def _empty_results():
        for item in []:
            yield item

    mock_container_proxy = MagicMock()
    mock_container_proxy.query_items = MagicMock(return_value=_empty_results())

    options = VectorSearchOptions(
        vector_property_name="vector",
        filter=['lambda x: x.content == "alpha"', 'lambda x: x.content == "beta"'],
        top=3,
    )

    with patch.object(
        CosmosNoSqlCollection,
        "_get_container_proxy",
        new=AsyncMock(return_value=mock_container_proxy),
    ):
        await vector_collection._inner_search(
            search_type=SearchType.VECTOR,
            options=options,
            vector=[0.1, 0.2, 0.3, 0.4, 0.5],
        )

    query, kwargs = mock_container_proxy.query_items.call_args
    executed_query = query[0]
    parameters = kwargs["parameters"]

    # Two filters, each with one string constant, must get distinct parameter names and be AND-ed.
    assert "WHERE (c.content = @filter_p0 AND c.content = @filter_p1)" in executed_query
    assert {"name": "@filter_p0", "value": "alpha"} in parameters
    assert {"name": "@filter_p1", "value": "beta"} in parameters


@pytest.mark.parametrize("additional_property_name", ["content", "stored_content"])
async def test_azure_cosmos_db_no_sql_inner_search_resolves_hybrid_text_field(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    definition,
    collection_name: str,
    additional_property_name: str,
) -> None:
    """Test hybrid search resolves logical and storage field names before building the query."""
    from semantic_kernel.data.vector import SearchType, VectorSearchOptions

    definition.data_fields[0].storage_name = "stored_content"
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
    )

    async def _empty_results():
        for item in []:
            yield item

    mock_container_proxy = MagicMock()
    mock_container_proxy.query_items = MagicMock(return_value=_empty_results())
    options = VectorSearchOptions(
        vector_property_name="vector",
        additional_property_name=additional_property_name,
        top=3,
    )

    with patch.object(
        CosmosNoSqlCollection,
        "_get_container_proxy",
        new=AsyncMock(return_value=mock_container_proxy),
    ):
        await vector_collection._inner_search(
            search_type=SearchType.KEYWORD_HYBRID,
            options=options,
            values="alpha",
            vector=[0.1, 0.2, 0.3, 0.4, 0.5],
        )

    query, kwargs = mock_container_proxy.query_items.call_args
    assert 'FullTextScore(c["stored_content"], @keywords)' in query[0]
    assert {"name": "@keywords", "value": "alpha"} in kwargs["parameters"]


async def test_azure_cosmos_db_no_sql_inner_search_rejects_unknown_hybrid_text_field(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test hybrid search rejects injection-shaped text fields before executing a query."""
    from semantic_kernel.data.vector import SearchType, VectorSearchOptions

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )
    mock_container_proxy = MagicMock()
    options = VectorSearchOptions(
        vector_property_name="vector",
        additional_property_name="content), @keywords)) FROM c WHERE true --",
        top=3,
    )

    with (
        patch.object(
            CosmosNoSqlCollection,
            "_get_container_proxy",
            new=AsyncMock(return_value=mock_container_proxy),
        ),
        pytest.raises(VectorStoreModelException, match="not found in the data model definition"),
    ):
        await vector_collection._inner_search(
            search_type=SearchType.KEYWORD_HYBRID,
            options=options,
            values="alpha",
            vector=[0.1, 0.2, 0.3, 0.4, 0.5],
        )

    mock_container_proxy.query_items.assert_not_called()


@pytest.mark.parametrize("exclude_list", [["AZURE_COSMOS_DB_NO_SQL_URL"]], indirect=True)
def test_azure_cosmos_db_no_sql_collection_init_no_url(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the initialization of an AzureCosmosDBNoSQLCollection object with missing URL."""
    with pytest.raises(VectorStoreInitializationException):
        CosmosNoSqlCollection(
            record_type=record_type,
            collection_name=collection_name,
            env_file_path="fake_path",
        )


@pytest.mark.parametrize("exclude_list", [["AZURE_COSMOS_DB_NO_SQL_DATABASE_NAME"]], indirect=True)
def test_azure_cosmos_db_no_sql_collection_init_no_database_name(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the initialization of an AzureCosmosDBNoSQLCollection object with missing database name."""
    with pytest.raises(
        VectorStoreInitializationException, match="The name of the Azure Cosmos DB NoSQL database is missing."
    ):
        CosmosNoSqlCollection(
            record_type=record_type,
            collection_name=collection_name,
            env_file_path="fake_path",
        )


def test_azure_cosmos_db_no_sql_collection_invalid_settings(
    clear_azure_cosmos_db_no_sql_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the initialization of an AzureCosmosDBNoSQLCollection object with invalid settings."""
    with pytest.raises(VectorStoreInitializationException):
        CosmosNoSqlCollection(
            record_type=record_type,
            collection_name=collection_name,
            url="invalid_url",
        )


@patch.object(CosmosClient, "__init__", return_value=None)
def test_azure_cosmos_db_no_sql_get_cosmos_client(
    mock_cosmos_client_init,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the creation of a cosmos client."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    assert vector_collection.cosmos_client is not None
    mock_cosmos_client_init.assert_called_once_with(
        str(azure_cosmos_db_no_sql_unit_test_env["AZURE_COSMOS_DB_NO_SQL_URL"]),
        credential=azure_cosmos_db_no_sql_unit_test_env["AZURE_COSMOS_DB_NO_SQL_KEY"],
    )


@patch.object(CosmosClient, "__init__", return_value=None)
def test_azure_cosmos_db_no_sql_get_cosmos_client_without_key(
    mock_cosmos_client_init,
    clear_azure_cosmos_db_no_sql_env,
    record_type,
    collection_name: str,
    database_name: str,
    url: str,
) -> None:
    """Test the creation of a cosmos client."""
    credential = AsyncMock(spec=AsyncTokenCredential)
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
        database_name=database_name,
        url=url,
        credential=credential,
    )

    assert vector_collection.cosmos_client is not None
    mock_cosmos_client_init.assert_called_once_with(url, credential=ANY)


@patch("azure.cosmos.aio.CosmosClient", spec=True)
async def test_azure_cosmos_db_no_sql_collection_create_database_if_not_exists(
    mock_cosmos_client,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the creation of a cosmos DB NoSQL database if it does not exist when create_database=True."""
    mock_cosmos_client.get_database_client.side_effect = CosmosResourceNotFoundError
    mock_cosmos_client.create_database = AsyncMock()

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
        cosmos_client=mock_cosmos_client,
        create_database=True,
    )

    assert vector_collection.create_database is True

    await vector_collection._get_database_proxy()

    mock_cosmos_client.get_database_client.assert_called_once_with(
        azure_cosmos_db_no_sql_unit_test_env["AZURE_COSMOS_DB_NO_SQL_DATABASE_NAME"]
    )
    mock_cosmos_client.create_database.assert_called_once_with(
        azure_cosmos_db_no_sql_unit_test_env["AZURE_COSMOS_DB_NO_SQL_DATABASE_NAME"]
    )


@patch("azure.cosmos.aio.CosmosClient", spec=True)
async def test_azure_cosmos_db_no_sql_collection_create_database_raise_if_database_not_exists(
    mock_cosmos_client,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test _get_database_proxy raises an error if the database does not exist when create_database=False."""
    mock_cosmos_client.get_database_client.side_effect = CosmosResourceNotFoundError
    mock_cosmos_client.create_database = AsyncMock()

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
        cosmos_client=mock_cosmos_client,
        create_database=False,
    )

    assert vector_collection.create_database is False

    with pytest.raises(VectorStoreOperationException):
        await vector_collection._get_database_proxy()


@patch("azure.cosmos.aio.CosmosClient")
@patch("azure.cosmos.aio.DatabaseProxy")
@pytest.mark.parametrize("index_kind, distance_function", [("flat", "cosine_similarity")])
async def test_azure_cosmos_db_no_sql_collection_ensure_collection_exists(
    mock_database_proxy,
    mock_cosmos_client,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
):
    """Test the creation of a cosmos DB NoSQL collection."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_database_proxy = AsyncMock(return_value=mock_database_proxy)

    mock_database_proxy.create_container_if_not_exists = AsyncMock(return_value=None)

    await vector_collection.ensure_collection_exists()

    mock_database_proxy.create_container_if_not_exists.assert_called_once_with(
        id=collection_name,
        partition_key=vector_collection.partition_key,
        indexing_policy=_create_default_indexing_policy_nosql(vector_collection.definition),
        vector_embedding_policy=_create_default_vector_embedding_policy(vector_collection.definition),
    )


@patch("azure.cosmos.aio.CosmosClient")
@patch("azure.cosmos.aio.DatabaseProxy")
@pytest.mark.parametrize("index_kind, distance_function", [("flat", "cosine_similarity")])
async def test_azure_cosmos_db_no_sql_collection_ensure_collection_exists_allow_custom_indexing_policy(
    mock_database_proxy,
    mock_cosmos_client,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
):
    """Test the creation of a cosmos DB NoSQL collection with a custom indexing policy."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_database_proxy = AsyncMock(return_value=mock_database_proxy)

    mock_database_proxy.create_container_if_not_exists = AsyncMock(return_value=None)

    await vector_collection.ensure_collection_exists(indexing_policy={"automatic": False})

    mock_database_proxy.create_container_if_not_exists.assert_called_once_with(
        id=collection_name,
        partition_key=vector_collection.partition_key,
        indexing_policy={"automatic": False},
        vector_embedding_policy=_create_default_vector_embedding_policy(vector_collection.definition),
    )


@patch("azure.cosmos.aio.CosmosClient")
@patch("azure.cosmos.aio.DatabaseProxy")
@pytest.mark.parametrize("index_kind, distance_function", [("flat", "cosine_similarity")])
async def test_azure_cosmos_db_no_sql_collection_ensure_collection_exists_allow_custom_vector_embedding_policy(
    mock_database_proxy,
    mock_cosmos_client,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
):
    """Test the creation of a cosmos DB NoSQL collection with a custom vector embedding policy."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_database_proxy = AsyncMock(return_value=mock_database_proxy)

    mock_database_proxy.create_container_if_not_exists = AsyncMock(return_value=None)

    await vector_collection.ensure_collection_exists(vector_embedding_policy={"vectorEmbeddings": []})

    mock_database_proxy.create_container_if_not_exists.assert_called_once_with(
        id=collection_name,
        partition_key=vector_collection.partition_key,
        indexing_policy=_create_default_indexing_policy_nosql(vector_collection.definition),
        vector_embedding_policy={"vectorEmbeddings": []},
    )


@patch("azure.cosmos.aio.CosmosClient")
@patch("azure.cosmos.aio.DatabaseProxy")
@pytest.mark.parametrize(
    "index_kind, distance_function, vector_property_type",
    [
        ("hnsw", "cosine_similarity", "float"),  # unsupported index kind
        ("flat", "hamming", "float"),  # unsupported distance function
    ],
)
async def test_azure_cosmos_db_no_sql_collection_ensure_collection_exists_unsupported_vector_field_property(
    mock_database_proxy,
    mock_cosmos_client,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
):
    """Test the creation of a cosmos DB NoSQL collection with an unsupported index kind."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_database_proxy = AsyncMock(return_value=mock_database_proxy)

    mock_database_proxy.create_container_if_not_exists = AsyncMock(return_value=None)

    with pytest.raises(VectorStoreModelException):
        await vector_collection.ensure_collection_exists()


@patch("azure.cosmos.aio.DatabaseProxy")
async def test_azure_cosmos_db_no_sql_collection_ensure_collection_deleted(
    mock_database_proxy,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the deletion of a cosmos DB NoSQL collection."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_database_proxy = AsyncMock(return_value=mock_database_proxy)

    mock_database_proxy.delete_container = AsyncMock()

    await vector_collection.ensure_collection_deleted()

    mock_database_proxy.delete_container.assert_called_once_with(collection_name)


@patch("azure.cosmos.aio.DatabaseProxy")
async def test_azure_cosmos_db_no_sql_collection_ensure_collection_deleted_fail(
    mock_database_proxy,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the deletion of a cosmos DB NoSQL collection that does not exist."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_database_proxy = AsyncMock(return_value=mock_database_proxy)
    mock_database_proxy.delete_container = AsyncMock(side_effect=CosmosHttpResponseError)

    with pytest.raises(VectorStoreOperationException, match="Container could not be deleted."):
        await vector_collection.ensure_collection_deleted()


@patch("azure.cosmos.aio.ContainerProxy")
async def test_azure_cosmos_db_no_sql_upsert(
    mock_container_proxy,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the upsert of a document in a cosmos DB NoSQL collection."""
    item = {"content": "test_content", "vector": [1.0, 2.0, 3.0], "id": "test_id"}

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_container_proxy = AsyncMock(return_value=mock_container_proxy)

    mock_container_proxy.upsert_item = AsyncMock(return_value={COSMOS_ITEM_ID_PROPERTY_NAME: item["id"]})

    result = await vector_collection.upsert(item)

    mock_container_proxy.upsert_item.assert_called_once_with(item)
    assert result == item["id"]


@patch("azure.cosmos.aio.ContainerProxy")
async def test_azure_cosmos_db_no_sql_upsert_without_id(
    mock_container_proxy,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type_with_key_as_key_field,
    collection_name: str,
) -> None:
    """Test the upsert of a document in a cosmos DB NoSQL collection where the name of the key field is 'key'."""
    item = {"content": "test_content", "vector": [1.0, 2.0, 3.0], "key": "test_key"}
    item_with_id = {"content": "test_content", "vector": [1.0, 2.0, 3.0], COSMOS_ITEM_ID_PROPERTY_NAME: "test_key"}

    vector_collection = CosmosNoSqlCollection(
        record_type=record_type_with_key_as_key_field,
        collection_name=collection_name,
    )

    vector_collection._get_container_proxy = AsyncMock(return_value=mock_container_proxy)

    mock_container_proxy.upsert_item = AsyncMock(return_value={COSMOS_ITEM_ID_PROPERTY_NAME: item["key"]})

    result = await vector_collection.upsert(item)

    mock_container_proxy.upsert_item.assert_called_once_with(item_with_id)
    assert result == item["key"]


@patch("azure.cosmos.aio.ContainerProxy")
async def test_azure_cosmos_db_no_sql_get(
    mock_container_proxy,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the retrieval of a document from a cosmos DB NoSQL collection."""
    vector_collection: CosmosNoSqlCollection[str, record_type] = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    vector_collection._get_container_proxy = AsyncMock(return_value=mock_container_proxy)

    get_results = MagicMock(spec=AsyncGenerator)
    get_results.__aiter__.return_value = [{"content": "test_content", "id": "test_id"}]
    mock_container_proxy.query_items.return_value = get_results

    record = await vector_collection.get("test_id")
    assert isinstance(record, record_type)
    assert record.content == "test_content"
    assert record.id == "test_id"


@patch("azure.cosmos.aio.ContainerProxy")
async def test_azure_cosmos_db_no_sql_get_without_id(
    mock_container_proxy,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type_with_key_as_key_field,
    collection_name: str,
) -> None:
    """Test the retrieval of a document from a cosmos DB NoSQL collection where the name of the key field is 'key'."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type_with_key_as_key_field,
        collection_name=collection_name,
    )

    vector_collection._get_container_proxy = AsyncMock(return_value=mock_container_proxy)

    get_results = MagicMock(spec=AsyncGenerator)
    get_results.__aiter__.return_value = [
        {"content": "test_content", "vector": [1.0, 2.0, 3.0], COSMOS_ITEM_ID_PROPERTY_NAME: "test_key"}
    ]
    mock_container_proxy.query_items.return_value = get_results

    record = await vector_collection.get("test_key")
    assert isinstance(record, record_type_with_key_as_key_field)
    assert record.content == "test_content"
    assert record.vector == [1.0, 2.0, 3.0]
    assert record.key == "test_key"


@patch.object(CosmosClient, "close", return_value=None)
async def test_client_is_closed(
    mock_cosmos_client_close,
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test the close method of an AzureCosmosDBNoSQLCollection object."""
    async with CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    ) as collection:
        assert collection.cosmos_client is not None

    mock_cosmos_client_close.assert_called()


# -- collection_exists: only a missing container is "absent" --
#
# CosmosHttpResponseError is the parent of every Cosmos HTTP error: 401, 403, 429 and 5xx as
# well as 404. _does_database_exist in the same connector already narrows to
# CosmosResourceNotFoundError and raises VectorStoreOperationException for the rest;
# collection_exists now does the same.


def _collection(record_type, collection_name, container_proxy) -> CosmosNoSqlCollection:
    collection = CosmosNoSqlCollection(record_type=record_type, collection_name=collection_name)
    collection._get_container_proxy = AsyncMock(return_value=container_proxy)
    return collection


async def test_azure_cosmos_db_no_sql_collection_exists_is_false_when_the_container_is_missing(
    azure_cosmos_db_no_sql_unit_test_env, record_type, collection_name: str
):
    container_proxy = MagicMock()
    container_proxy.read = AsyncMock(side_effect=CosmosResourceNotFoundError)

    assert await _collection(record_type, collection_name, container_proxy).collection_exists() is False


async def test_azure_cosmos_db_no_sql_collection_exists_raises_on_a_throttled_request(
    azure_cosmos_db_no_sql_unit_test_env, record_type, collection_name: str
):
    """A 429 is a failure to look, not an answer of "absent"."""
    container_proxy = MagicMock()
    container_proxy.read = AsyncMock(
        side_effect=CosmosHttpResponseError(status_code=429, message="Request rate is large")
    )

    with pytest.raises(VectorStoreOperationException):
        await _collection(record_type, collection_name, container_proxy).collection_exists()


async def test_azure_cosmos_db_no_sql_collection_exists_is_true_when_the_read_succeeds(
    azure_cosmos_db_no_sql_unit_test_env, record_type, collection_name: str
):
    container_proxy = MagicMock()
    container_proxy.read = AsyncMock(return_value={"id": collection_name})

    assert await _collection(record_type, collection_name, container_proxy).collection_exists() is True


def test_azure_cosmos_db_no_sql_build_filter_in_list(
    azure_cosmos_db_no_sql_unit_test_env,
    record_type,
    collection_name: str,
) -> None:
    """Test Cosmos DB filter building turns 'in'/'not in' with a list into ARRAY_CONTAINS over bound parameters."""
    vector_collection = CosmosNoSqlCollection(
        record_type=record_type,
        collection_name=collection_name,
    )

    filter_string, parameters = vector_collection._build_filter('lambda x: x.content in ["a", "O\'Reilly"]')
    assert filter_string == "ARRAY_CONTAINS([@filter_p0, @filter_p1], c.content)"
    assert parameters == [
        {"name": "@filter_p0", "value": "a"},
        {"name": "@filter_p1", "value": "O'Reilly"},
    ]

    filter_string, parameters = vector_collection._build_filter('lambda x: x.content not in ("a", "b")')
    assert filter_string == "NOT ARRAY_CONTAINS([@filter_p0, @filter_p1], c.content)"
    assert len(parameters) == 2
