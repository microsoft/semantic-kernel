# Copyright (c) Microsoft. All rights reserved.

from dataclasses import dataclass
from unittest.mock import ANY, AsyncMock, patch
from uuid import UUID

import pytest
from pydantic import BaseModel
from weaviate import WeaviateAsyncClient
from weaviate.classes.config import Configure, DataType, Property
from weaviate.collections.classes.config_vectorizers import VectorDistances
from weaviate.collections.classes.data import DataObject

from semantic_kernel.connectors.weaviate import WeaviateCollection
from semantic_kernel.data.vector import VectorStoreCollectionDefinition, VectorStoreField
from semantic_kernel.exceptions import (
    ServiceInvalidExecutionSettingsError,
    VectorStoreInitializationException,
    VectorStoreOperationException,
)


@patch(
    "semantic_kernel.connectors.weaviate.use_async_with_weaviate_cloud",
    return_value=AsyncMock(spec=WeaviateAsyncClient),
)
def test_weaviate_collection_init_with_weaviate_cloud(
    mock_use_weaviate_cloud,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object with Weaviate Cloud."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        url="https://test.cloud.weaviate.com/",
        api_key="test_api_key",
        env_file_path="fake_env_file_path.env",
    )

    assert collection.collection_name == collection_name
    assert collection.async_client is not None
    mock_use_weaviate_cloud.assert_called_once_with(
        cluster_url="https://test.cloud.weaviate.com/",
        auth_credentials=ANY,
    )


@patch(
    "semantic_kernel.connectors.weaviate.use_async_with_local",
    return_value=AsyncMock(spec=WeaviateAsyncClient),
)
def test_weaviate_collection_init_with_local(
    mock_use_weaviate_local,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object with Weaviate local deployment."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        local_host="localhost",
        env_file_path="fake_env_file_path.env",
    )

    assert collection.collection_name == collection_name
    assert collection.async_client is not None
    mock_use_weaviate_local.assert_called_once_with(host="localhost")


@patch(
    "semantic_kernel.connectors.weaviate.use_async_with_embedded",
    return_value=AsyncMock(spec=WeaviateAsyncClient),
)
def test_weaviate_collection_init_with_embedded(
    mock_use_weaviate_embedded,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object with Weaviate embedded deployment."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        use_embed=True,
        env_file_path="fake_env_file_path.env",
    )

    assert collection.collection_name == collection_name
    assert collection.async_client is not None
    mock_use_weaviate_embedded.assert_called_once()


def test_weaviate_collection_init_with_invalid_settings_more_than_one_backends(
    weaviate_unit_test_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object with multiple backend options enabled."""
    collection_name = "TestCollection"

    with pytest.raises(ServiceInvalidExecutionSettingsError):
        WeaviateCollection(
            record_type=record_type,
            definition=definition,
            collection_name=collection_name,
            env_file_path="fake_env_file_path.env",
        )


def test_weaviate_collection_init_with_invalid_settings_no_backends(
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object with no backend options enabled."""
    collection_name = "TestCollection"

    with pytest.raises(ServiceInvalidExecutionSettingsError):
        WeaviateCollection(
            record_type=record_type,
            definition=definition,
            collection_name=collection_name,
            env_file_path="fake_env_file_path.env",
        )


def test_weaviate_collection_init_with_custom_client(
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object with a custom client."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=AsyncMock(spec=WeaviateAsyncClient),
        env_file_path="fake_env_file_path.env",
    )

    assert collection.collection_name == collection_name
    assert collection.async_client is not None


@patch(
    "semantic_kernel.connectors.weaviate.use_async_with_local",
    side_effect=Exception,
)
def test_weaviate_collection_init_fail_to_create_client(
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test the initialization of a WeaviateCollection object raises an error when failing to create a client."""
    collection_name = "TestCollection"

    with pytest.raises(VectorStoreInitializationException):
        WeaviateCollection(
            record_type=record_type,
            definition=definition,
            collection_name=collection_name,
            local_host="localhost",
            env_file_path="fake_env_file_path.env",
        )


@patch(
    "semantic_kernel.connectors.weaviate.use_async_with_weaviate_cloud",
    return_value=AsyncMock(spec=WeaviateAsyncClient),
)
def test_weaviate_collection_init_with_lower_case_collection_name(
    mock_use_weaviate_cloud,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test a collection name with lower case letters."""
    collection_name = "testCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        url="https://test.cloud.weaviate.com",
        api_key="test_api_key",
        env_file_path="fake_env_file_path.env",
    )

    assert collection.collection_name[0].isupper()
    assert collection.async_client is not None


@pytest.mark.parametrize("index_kind, distance_function", [("hnsw", "cosine_distance")])
async def test_weaviate_collection_ensure_collection_exists(
    clear_weaviate_env,
    record_type,
    definition,
    mock_async_client,
) -> None:
    """Test the creation of a collection in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    await collection.ensure_collection_exists()

    mock_async_client.collections.create.assert_called_once_with(
        name=collection_name,
        properties=[
            Property(
                name="content",
                data_type=DataType.TEXT,
            )
        ],
        vector_index_config=None,
        vectorizer_config=[
            Configure.NamedVectors.none(
                name="vector",
                vector_index_config=Configure.VectorIndex.hnsw(distance_metric=VectorDistances.COSINE),
            )
        ],
    )


@pytest.mark.parametrize(
    "collections_side_effects",
    [
        {"create": Exception},
    ],
    indirect=True,
)
async def test_weaviate_collection_ensure_collection_exists_fail(
    mock_async_client,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test failing to create a collection in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    with pytest.raises(VectorStoreOperationException):
        await collection.ensure_collection_exists()


async def test_weaviate_collection_ensure_collection_deleted(
    clear_weaviate_env,
    record_type,
    definition,
    mock_async_client,
) -> None:
    """Test the deletion of a collection in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    await collection.ensure_collection_deleted()

    mock_async_client.collections.delete.assert_called_once_with(collection_name)


@pytest.mark.parametrize(
    "collections_side_effects",
    [
        {"delete": Exception},
    ],
    indirect=True,
)
async def test_weaviate_collection_ensure_collection_deleted_fail(
    mock_async_client,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test failing to delete a collection in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    with pytest.raises(VectorStoreOperationException):
        await collection.ensure_collection_deleted()


async def test_weaviate_collection_collection_exist(
    clear_weaviate_env,
    record_type,
    definition,
    mock_async_client,
) -> None:
    """Test checking if a collection exists in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    await collection.collection_exists()

    mock_async_client.collections.exists.assert_called_once_with(collection_name)


@pytest.mark.parametrize(
    "collections_side_effects",
    [
        {"exists": Exception},
    ],
    indirect=True,
)
async def test_weaviate_collection_collection_exist_fail(
    mock_async_client,
    clear_weaviate_env,
    record_type,
    definition,
) -> None:
    """Test failing to check if a collection exists in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    with pytest.raises(VectorStoreOperationException):
        await collection.collection_exists()


async def test_weaviate_collection_serialize_data(
    mock_async_client,
    clear_weaviate_env,
    record_type,
    definition,
    dataclass_vector_data_model,
) -> None:
    """Test upserting data into a collection in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    with patch.object(collection, "_inner_upsert") as mock_inner_upsert:
        data = dataclass_vector_data_model()
        await collection.upsert(data)

        mock_inner_upsert.assert_called_once_with([
            DataObject(
                properties={"content": "content1"},
                uuid=data.id,
                vector={"vector": data.vector},
                references=None,
            )
        ])


async def test_weaviate_collection_deserialize_data(
    mock_async_client,
    clear_weaviate_env,
    record_type,
    definition,
    dataclass_vector_data_model,
) -> None:
    """Test getting data from a collection in Weaviate."""
    collection_name = "TestCollection"

    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name=collection_name,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )

    data = dataclass_vector_data_model()
    weaviate_data_object = DataObject(
        properties={"content": "content1"},
        uuid=data.id,
        vector={"vector": data.vector or [1, 2, 3]},
    )

    with patch.object(collection, "_inner_get", return_value=[weaviate_data_object]) as mock_inner_get:
        await collection.get(key=data.id)

        mock_inner_get.assert_called_once_with([data.id], include_vectors=False, options=None)


@pytest.mark.parametrize("model_kind", ["dict", "dataclass", "pydantic"])
@pytest.mark.parametrize("aliased_field", [None, "key", "data", "vector"])
@pytest.mark.parametrize("named_vectors", [True, False])
async def test_weaviate_storage_names_round_trip(
    mock_async_client,
    clear_weaviate_env,
    definition,
    dataclass_vector_data_model,
    record_type,
    model_kind,
    aliased_field,
    named_vectors,
) -> None:
    model_type = {"dict": dict, "dataclass": dataclass_vector_data_model, "pydantic": record_type}[model_kind]
    if aliased_field:
        field = {
            "key": definition.key_field,
            "data": definition.data_fields[0],
            "vector": definition.vector_fields[0],
        }[aliased_field]
        field.storage_name = f"stored_{field.name}"

    collection = WeaviateCollection(
        record_type=model_type,
        definition=definition,
        collection_name="TestCollection",
        named_vectors=named_vectors,
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )
    first_id = "00000000-0000-0000-0000-000000000001"
    second_id = "00000000-0000-0000-0000-000000000002"

    def make_record(key, content, vector):
        if model_kind == "dict":
            return {"id": key, "content": content, "vector": vector}
        return model_type(id=key, content=content, vector=vector)

    records = [
        make_record(first_id, "alpha", [1.0, 0.0, 0.0, 0.0, 0.0]),
        make_record(second_id, "beta", [0.0, 1.0, 0.0, 0.0, 0.0]),
    ]

    stored_records = await collection.serialize(records)
    returned_records = [
        DataObject(
            properties=stored.properties,
            uuid=UUID(str(stored.uuid)),
            vector=stored.vector if named_vectors else {"default": stored.vector},
        )
        for stored in stored_records
    ]

    assert collection.deserialize(returned_records, include_vectors=True) == records


@pytest.mark.parametrize("model_kind", ["dict", "dataclass", "pydantic"])
async def test_weaviate_storage_names_round_trip_with_overlapping_names(
    mock_async_client,
    clear_weaviate_env,
    definition,
    model_kind,
) -> None:
    @dataclass
    class DataclassRecord:
        id: str
        title: str
        body: str
        vector: list[float]

    class PydanticRecord(BaseModel):
        id: str
        title: str
        body: str
        vector: list[float]

    model_type = {
        "dict": dict,
        "dataclass": DataclassRecord,
        "pydantic": PydanticRecord,
    }[model_kind]
    overlap_definition = VectorStoreCollectionDefinition(
        fields=[
            VectorStoreField("key", name="id", type="str"),
            VectorStoreField("data", name="title", storage_name="body", type="str"),
            VectorStoreField("data", name="body", storage_name="text", type="str"),
            VectorStoreField(
                "vector",
                name="vector",
                dimensions=definition.vector_fields[0].dimensions,
                index_kind=definition.vector_fields[0].index_kind,
                distance_function=definition.vector_fields[0].distance_function,
                type="float",
            ),
        ]
    )
    collection = WeaviateCollection(
        record_type=model_type,
        definition=overlap_definition,
        collection_name="TestCollection",
        async_client=mock_async_client,
        env_file_path="fake_env_file_path.env",
    )
    record = (
        {
            "id": "00000000-0000-0000-0000-000000000001",
            "title": "alpha",
            "body": "beta",
            "vector": [1.0, 0.0, 0.0, 0.0, 0.0],
        }
        if model_kind == "dict"
        else model_type(
            id="00000000-0000-0000-0000-000000000001",
            title="alpha",
            body="beta",
            vector=[1.0, 0.0, 0.0, 0.0, 0.0],
        )
    )

    stored = (await collection.serialize(record))[0]
    returned = DataObject(properties=stored.properties, uuid=UUID(str(stored.uuid)), vector=stored.vector)

    assert stored.properties == {"body": "alpha", "text": "beta"}
    assert collection.deserialize(returned, include_vectors=True) == record


def test_weaviate_collection_build_filter_keeps_apostrophes(clear_weaviate_env, record_type, definition) -> None:
    """Weaviate filters are objects, not query strings, so the value must be passed through unchanged."""
    collection = WeaviateCollection(
        record_type=record_type,
        definition=definition,
        collection_name="TestCollection",
        async_client=AsyncMock(spec=WeaviateAsyncClient),
        env_file_path="fake_env_file_path.env",
    )

    result = collection._build_filter('lambda x: x.content == "O\'Brien"')

    assert result.target == "content"
    assert result.value == "O'Brien"
