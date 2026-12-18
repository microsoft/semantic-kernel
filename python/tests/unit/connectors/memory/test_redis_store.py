# Copyright (c) Microsoft. All rights reserved.

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import numpy as np
from pytest import fixture, mark, raises
from redis.asyncio.client import Redis
from redis.exceptions import ClusterDownError, NoPermissionError, ResponseError
from redis.exceptions import ConnectionError as RedisConnectionError

import semantic_kernel.connectors.redis as redis_module
from semantic_kernel.connectors.redis import (
    RedisCollectionTypes,
    RedisHashsetCollection,
    RedisJsonCollection,
    RedisStore,
)
from semantic_kernel.data.vector import VectorSearchOptions, VectorStoreCollectionDefinition, VectorStoreField
from semantic_kernel.exceptions import VectorStoreInitializationException, VectorStoreOperationException

BASE_PATH = "redis.asyncio.client.Redis"
BASE_PATH_FT = "redis.commands.search.AsyncSearch"
BASE_PATH_JSON = "redis.commands.json.commands.JSONCommands"


@fixture
def vector_store(redis_unit_test_env):
    return RedisStore(env_file_path="test.env")


@fixture
def collection_hash(redis_unit_test_env, definition):
    return RedisHashsetCollection(
        record_type=dict,
        collection_name="test",
        definition=definition,
        env_file_path="test.env",
    )


@fixture
def collection_json(redis_unit_test_env, definition):
    return RedisJsonCollection(
        record_type=dict,
        collection_name="test",
        definition=definition,
        env_file_path="test.env",
    )


@fixture
def collection_with_prefix_hash(redis_unit_test_env, definition):
    return RedisHashsetCollection(
        record_type=dict,
        collection_name="test",
        definition=definition,
        prefix_collection_name_to_key_names=True,
        env_file_path="test.env",
    )


@fixture
def collection_with_prefix_json(redis_unit_test_env, definition):
    return RedisJsonCollection(
        record_type=dict,
        collection_name="test",
        definition=definition,
        prefix_collection_name_to_key_names=True,
        env_file_path="test.env",
    )


@fixture(autouse=True)
def moc_list_collection_names():
    with patch(f"{BASE_PATH}.execute_command") as mock_get_collections:
        mock_get_collections.return_value = [b"test"]
        yield mock_get_collections


@fixture(autouse=True)
def mock_collection_exists():
    with patch(f"{BASE_PATH_FT}.info", new=AsyncMock()) as mock_collection_exists:
        mock_collection_exists.return_value = True
        yield mock_collection_exists


@fixture(autouse=True)
def mock_ensure_collection_exists():
    with patch(f"{BASE_PATH_FT}.create_index", new=AsyncMock()) as mock_reensure_collection_exists:
        yield mock_reensure_collection_exists


@fixture(autouse=True)
def mock_ensure_collection_deleted():
    with patch(f"{BASE_PATH_FT}.dropindex", new=AsyncMock()) as mock_ensure_collection_deleted:
        yield mock_ensure_collection_deleted


@fixture(autouse=True)
def mock_upsert_hash():
    with patch(f"{BASE_PATH}.hset", new=AsyncMock()) as mock_upsert:
        yield mock_upsert


@fixture(autouse=True)
def mock_upsert_json():
    with patch(f"{BASE_PATH_JSON}.set", new=AsyncMock()) as mock_upsert:
        yield mock_upsert


@fixture(autouse=True)
def mock_get_hash():
    with patch(f"{BASE_PATH}.hgetall", new=AsyncMock()) as mock_get:
        mock_get.return_value = {
            b"content": b"content",
            b"vector": np.array([1.0, 2.0, 3.0]).tobytes(),
        }
        yield mock_get


@fixture(autouse=True)
def mock_get_json():
    with patch(f"{BASE_PATH_JSON}.mget", new=AsyncMock()) as mock_get:
        mock_get.return_value = [
            [
                {
                    "content": "content",
                    "vector": [1.0, 2.0, 3.0],
                }
            ]
        ]
        yield mock_get


@fixture(autouse=True)
def mock_delete_hash():
    with patch(f"{BASE_PATH}.delete", new=AsyncMock()) as mock_delete:
        yield mock_delete


@fixture(autouse=True)
def mock_delete_json():
    with patch(f"{BASE_PATH_JSON}.delete", new=AsyncMock()) as mock_delete:
        yield mock_delete


def test_vector_store_defaults(vector_store):
    assert vector_store.redis_database is not None
    assert vector_store.redis_database.connection_pool.connection_kwargs["host"] == "localhost"


def test_vector_store_with_client(redis_unit_test_env):
    vector_store = RedisStore(redis_database=Redis.from_url(redis_unit_test_env["REDIS_CONNECTION_STRING"]))
    assert vector_store.redis_database is not None
    assert vector_store.redis_database.connection_pool.connection_kwargs["host"] == "localhost"


@mark.parametrize("exclude_list", [["REDIS_CONNECTION_STRING"]], indirect=True)
def test_vector_store_fail(redis_unit_test_env):
    with raises(VectorStoreInitializationException, match="Failed to create Redis settings."):
        RedisStore(env_file_path="test.env")


async def test_store_list_collection_names(vector_store, moc_list_collection_names):
    collections = await vector_store.list_collection_names()
    assert collections == ["test"]


@mark.parametrize("type_", ["hashset", "json"])
def test_get_collection(vector_store, definition, type_):
    if type_ == "hashset":
        collection = vector_store.get_collection(
            collection_name="test",
            record_type=dict,
            definition=definition,
            collection_type=RedisCollectionTypes.HASHSET,
        )
        assert isinstance(collection, RedisHashsetCollection)
    else:
        collection = vector_store.get_collection(
            collection_name="test",
            record_type=dict,
            definition=definition,
            collection_type=RedisCollectionTypes.JSON,
        )
        assert isinstance(collection, RedisJsonCollection)
    assert collection.collection_name == "test"
    assert collection.redis_database == vector_store.redis_database
    assert collection.record_type is dict
    assert collection.definition == definition


@mark.parametrize("type_", ["hashset", "json"])
def test_collection_init(redis_unit_test_env, definition, type_):
    if type_ == "hashset":
        collection = RedisHashsetCollection(
            record_type=dict,
            collection_name="test",
            definition=definition,
            env_file_path="test.env",
        )
    else:
        collection = RedisJsonCollection(
            record_type=dict,
            collection_name="test",
            definition=definition,
            env_file_path="test.env",
        )
    assert collection.collection_name == "test"
    assert collection.redis_database is not None
    assert collection.record_type is dict
    assert collection.definition == definition
    assert collection.prefix_collection_name_to_key_names is False


@mark.parametrize("type_", ["hashset", "json"])
def test_init_with_type(redis_unit_test_env, record_type, type_):
    if type_ == "hashset":
        collection = RedisHashsetCollection(record_type=record_type, collection_name="test")
    else:
        collection = RedisJsonCollection(record_type=record_type, collection_name="test")
    assert collection is not None
    assert collection.record_type is record_type
    assert collection.collection_name == "test"


@mark.parametrize("exclude_list", [["REDIS_CONNECTION_STRING"]], indirect=True)
def test_collection_fail(redis_unit_test_env, definition):
    with raises(VectorStoreInitializationException, match="Failed to create Redis settings."):
        RedisHashsetCollection(
            record_type=dict,
            collection_name="test",
            definition=definition,
            env_file_path="test.env",
        )
    with raises(VectorStoreInitializationException, match="Failed to create Redis settings."):
        RedisJsonCollection(
            record_type=dict,
            collection_name="test",
            definition=definition,
            env_file_path="test.env",
        )


@mark.parametrize("type_", ["hashset", "json"])
async def test_upsert(collection_hash, collection_json, type_):
    collection = collection_hash if type_ == "hashset" else collection_json
    ids = await collection.upsert(records={"id": "id1", "content": "content", "vector": [1.0, 2.0, 3.0]})
    assert ids == "id1"


async def test_upsert_with_prefix(collection_with_prefix_hash, collection_with_prefix_json):
    ids = await collection_with_prefix_hash.upsert(
        records={"id": "id1", "content": "content", "vector": [1.0, 2.0, 3.0]}
    )
    assert ids == "id1"
    ids = await collection_with_prefix_json.upsert(
        records={"id": "id1", "content": "content", "vector": [1.0, 2.0, 3.0]}
    )
    assert ids == "id1"


@mark.parametrize("prefix", [True, False])
@mark.parametrize("type_", ["hashset", "json"])
async def test_get(
    collection_hash, collection_json, collection_with_prefix_hash, collection_with_prefix_json, type_, prefix
):
    if prefix:
        collection = collection_with_prefix_hash if type_ == "hashset" else collection_with_prefix_json
    else:
        collection = collection_hash if type_ == "hashset" else collection_json

    records = await collection.get("id1")
    assert records is not None


@mark.parametrize("type_", ["hashset", "json"])
async def test_delete(collection_hash, collection_json, type_):
    collection = collection_hash if type_ == "hashset" else collection_json
    await collection._inner_delete(["id1"])


async def test_collection_exists(collection_hash, mock_collection_exists):
    await collection_hash.collection_exists()


@mark.parametrize(
    "message",
    [
        "Unknown Index name",
        "Unknown index name (or name is an alias itself)",
        "test: no such index",
        "SEARCH_INDEX_NOT_FOUND",
        "Index not found",
    ],
)
async def test_collection_exists_false(collection_hash, mock_collection_exists, message):
    # ResponseError is what redis-py raises when FT.INFO reports an unknown index, worded
    # differently across Redis Search versions. The previous bare Exception did not represent
    # that, and matched a timeout just as readily.
    mock_collection_exists.side_effect = ResponseError(message)
    exists = await collection_hash.collection_exists()
    assert not exists


async def test_collection_exists_propagates_connection_errors(collection_hash, mock_collection_exists):
    """A cluster that cannot be reached is not an absent index.

    ensure_collection_deleted() drops the index only when collection_exists() says it is there, so
    reporting a connection failure as "not there" made the delete a silent no-op.
    """
    mock_collection_exists.side_effect = RedisConnectionError("connection refused")
    with raises(RedisConnectionError):
        await collection_hash.collection_exists()


@mark.parametrize(
    "error",
    [
        NoPermissionError("User default has no permissions to run the 'ft.info' command"),
        ClusterDownError("The cluster is down"),
        ResponseError("ERR unexpected reply"),
        # The wording match must not apply to a subclass, even when the message happens to
        # contain a missing-index phrase (here through the user name).
        NoPermissionError("User search_index_not_found has no permissions to run the 'ft.info' command"),
    ],
    ids=["no_permission", "cluster_down", "other_response_error", "no_permission_with_matching_text"],
)
async def test_collection_exists_propagates_other_response_errors(collection_hash, mock_collection_exists, error):
    """Only the missing-index reply means "not there".

    NoPermissionError and ClusterDownError subclass ResponseError, so catching ResponseError alone
    still reported a denied or failed FT.INFO as an absent index.
    """
    mock_collection_exists.side_effect = error
    with raises(type(error)):
        await collection_hash.collection_exists()


async def test_ensure_collection_deleted_propagates_permission_errors(
    collection_hash, mock_collection_exists, mock_ensure_collection_deleted
):
    """A denied FT.INFO must fail the delete instead of skipping the drop and returning normally."""
    mock_collection_exists.side_effect = NoPermissionError(
        "User default has no permissions to run the 'ft.info' command"
    )
    with raises(NoPermissionError):
        await collection_hash.ensure_collection_deleted()
    mock_ensure_collection_deleted.assert_not_called()


async def test_ensure_collection_deleted(collection_hash, mock_ensure_collection_deleted):
    await collection_hash.ensure_collection_deleted()
    await collection_hash.ensure_collection_deleted()


async def test_create_index(collection_hash, mock_ensure_collection_exists):
    await collection_hash.ensure_collection_exists()


async def test_create_index_manual(collection_hash, mock_ensure_collection_exists):
    from redis.commands.search.index_definition import IndexDefinition, IndexType

    fields = ["fields"]
    index_definition = IndexDefinition(prefix="test:", index_type=IndexType.HASH)
    await collection_hash.ensure_collection_exists(index_definition=index_definition, fields=fields)


async def test_create_index_fail(collection_hash, mock_ensure_collection_exists):
    with raises(VectorStoreOperationException, match="Invalid index type supplied."):
        await collection_hash.ensure_collection_exists(index_definition="index_definition", fields="fields")


async def test_process_search_results_with_legacy_redisvl_api():
    results = object()
    query = object()

    def legacy_process_results(results_arg, query_arg, storage_type):
        assert results_arg is results
        assert query_arg is query
        assert storage_type is redis_module.StorageType.HASH
        return [{"id": "legacy"}]

    with patch.object(redis_module, "process_results", new=legacy_process_results):
        processed = await redis_module._process_search_results(
            results,
            query,
            "test",
            object(),
            redis_module.RedisCollectionTypes.HASHSET,
        )

    assert processed == [{"id": "legacy"}]


async def test_process_search_results_with_current_redisvl_api():
    results = object()
    query = object()
    expected_schema = object()
    index = type("Index", (), {"schema": expected_schema})()
    redis_database = object()

    def current_process_results(results_arg, query_arg, schema):
        assert results_arg is results
        assert query_arg is query
        assert schema is expected_schema
        return [{"id": "current"}]

    with (
        patch.object(redis_module, "process_results", new=current_process_results),
        patch.object(
            redis_module.AsyncSearchIndex,
            "from_existing",
            new=AsyncMock(return_value=index),
        ) as from_existing,
    ):
        processed = await redis_module._process_search_results(
            results,
            query,
            "test",
            redis_database,
            redis_module.RedisCollectionTypes.HASHSET,
        )

    from_existing.assert_awaited_once_with(name="test", redis_client=redis_database)
    assert processed == [{"id": "current"}]


def test_hash_deserialization_handles_omitted_vector(collection_hash):
    records = collection_hash._deserialize_store_models_to_dicts([{"id": "id1", "content": "content"}])

    assert records[0]["vector"] is None


@fixture
def aliased_definition():
    return VectorStoreCollectionDefinition(
        fields=[
            VectorStoreField("key", name="id", type="str"),
            VectorStoreField("data", name="content", type="str", storage_name="doc_content", is_indexed=True),
            VectorStoreField("vector", name="vector", dimensions=3, type="float", storage_name="doc_vector"),
        ]
    )


@fixture
def aliased_collection(request, redis_unit_test_env, aliased_definition):
    return request.param(
        record_type=dict,
        collection_name="test",
        definition=aliased_definition,
        env_file_path="test.env",
    )


@mark.parametrize("aliased_collection", [RedisHashsetCollection, RedisJsonCollection], indirect=True)
@mark.parametrize("include_vectors", [True, False])
def test_search_returns_storage_names(aliased_collection, include_vectors):
    query = aliased_collection._construct_vector_query(
        [1.0, 2.0, 3.0], VectorSearchOptions(include_vectors=include_vectors)
    )

    expected = {"vector_distance", "id", "doc_content"} | ({"doc_vector"} if include_vectors else set())
    assert set(query._return_fields) == expected


@mark.parametrize("aliased_collection", [RedisHashsetCollection], indirect=True)
async def test_hash_search_returns_aliased_fields(aliased_collection):
    stored = {
        "doc_content": "hello",
        "doc_vector": np.array([1.0, 2.0, 3.0], dtype=np.float32).tobytes(),
        "vector_distance": "0.25",
    }
    returned: list[str] = []

    async def fake_search(query, query_params=None):
        # Like RediSearch, return only the attributes named in RETURN.
        args = query.get_args()
        start = args.index("RETURN")
        returned.extend(args[start + 2 : start + 2 + args[start + 1]])
        doc = {"id": "key1"} | {name: stored[name] for name in returned if name in stored}
        return SimpleNamespace(docs=[SimpleNamespace(**doc)], total=1)

    async def fake_process(results, query, collection_name, redis_database, collection_type):
        return [dict(doc.__dict__) for doc in results.docs]

    with (
        patch(f"{BASE_PATH_FT}.search", new=AsyncMock(side_effect=fake_search)),
        patch.object(redis_module, "_process_search_results", new=fake_process),
    ):
        results = await aliased_collection.search(vector=[1.0, 2.0, 3.0], top=3, include_vectors=True)
        records = [result.record async for result in results.results]

    assert returned == ["vector_distance", "id", "doc_content", "doc_vector"]
    assert records == [{"id": "key1", "content": "hello", "vector": [1.0, 2.0, 3.0]}]


@mark.parametrize("aliased_collection", [RedisHashsetCollection], indirect=True)
def test_hash_deserialization_decodes_aliased_vector(aliased_collection):
    vector = np.array([1.0, 2.0, 3.0], dtype=np.float32).tobytes()
    store_record = {"id": "key1", "doc_content": "hello", "doc_vector": vector}

    records = aliased_collection._deserialize_store_models_to_dicts([store_record])
    record = aliased_collection._deserialize_dict_to_data_model(records[0], include_vectors=True)

    assert record == {"id": "key1", "content": "hello", "vector": [1.0, 2.0, 3.0]}
