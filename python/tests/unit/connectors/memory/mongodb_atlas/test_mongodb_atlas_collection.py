# Copyright (c) Microsoft. All rights reserved.

from dataclasses import dataclass
from typing import Annotated, Any
from unittest.mock import AsyncMock, MagicMock, patch

from pydantic import BaseModel
from pymongo import AsyncMongoClient
from pymongo.asynchronous.cursor import AsyncCursor
from pymongo.results import UpdateResult
from pytest import mark, raises

from semantic_kernel.connectors.mongodb import DEFAULT_DB_NAME, DEFAULT_SEARCH_INDEX_NAME, MongoDBAtlasCollection
from semantic_kernel.data.vector import VectorStoreCollectionDefinition, VectorStoreField, vectorstoremodel
from semantic_kernel.exceptions.vector_store_exceptions import VectorStoreInitializationException


def test_mongodb_atlas_collection_initialization(mongodb_atlas_unit_test_env, definition, mock_mongo_client):
    collection = MongoDBAtlasCollection(
        record_type=dict,
        definition=definition,
        collection_name="test_collection",
        mongo_client=mock_mongo_client,
    )
    assert collection.mongo_client is not None
    assert isinstance(collection.mongo_client, AsyncMongoClient)


@mark.parametrize("exclude_list", [["MONGODB_ATLAS_CONNECTION_STRING"]], indirect=True)
def test_mongodb_atlas_collection_initialization_fail(mongodb_atlas_unit_test_env, definition):
    with raises(VectorStoreInitializationException):
        MongoDBAtlasCollection(
            collection_name="test_collection",
            record_type=dict,
            definition=definition,
        )


@mark.parametrize("exclude_list", [["MONGODB_ATLAS_DATABASE_NAME", "MONGODB_ATLAS_INDEX_NAME"]], indirect=True)
def test_mongodb_atlas_collection_initialization_defaults(mongodb_atlas_unit_test_env, definition):
    collection = MongoDBAtlasCollection(
        collection_name="test_collection",
        record_type=dict,
        definition=definition,
    )
    assert collection.database_name == DEFAULT_DB_NAME
    assert collection.index_name == DEFAULT_SEARCH_INDEX_NAME


async def test_mongodb_atlas_collection_upsert(mongodb_atlas_unit_test_env, definition, mock_get_collection):
    collection = MongoDBAtlasCollection(
        record_type=dict,
        definition=definition,
        collection_name="test_collection",
    )
    with patch.object(collection, "_get_collection", new=mock_get_collection) as mock_get:
        result_mock = AsyncMock(spec=UpdateResult)
        result_mock.upserted_ids = {0: "test_id"}
        mock_get.return_value.bulk_write.return_value = result_mock
        result = await collection._inner_upsert([{"_id": "test_id", "data": "test_data"}])
        assert result == ["test_id"]


async def test_mongodb_atlas_collection_get(mongodb_atlas_unit_test_env, definition, mock_get_collection):
    collection = MongoDBAtlasCollection(
        record_type=dict,
        definition=definition,
        collection_name="test_collection",
    )
    with patch.object(collection, "_get_collection", new=mock_get_collection) as mock_get:
        result_mock = AsyncMock(spec=AsyncCursor)
        result_mock.to_list.return_value = [{"_id": "test_id", "data": "test_data"}]
        mock_get.return_value.find.return_value = result_mock
        result = await collection._inner_get(["test_id"])
        assert result == [{"_id": "test_id", "data": "test_data"}]


async def test_mongodb_atlas_collection_delete(mongodb_atlas_unit_test_env, definition, mock_get_collection):
    collection = MongoDBAtlasCollection(
        record_type=dict,
        definition=definition,
        collection_name="test_collection",
    )
    with patch.object(collection, "_get_collection", new=mock_get_collection) as mock_get:
        await collection._inner_delete(["test_id"])
        mock_get.return_value.delete_many.assert_called_with({"_id": {"$in": ["test_id"]}})


async def test_mongodb_atlas_collection_collection_exists(mongodb_atlas_unit_test_env, definition, mock_get_database):
    collection = MongoDBAtlasCollection(
        record_type=dict,
        definition=definition,
        collection_name="test_collection",
    )
    with patch.object(collection, "_get_database", new=mock_get_database) as mock_get:
        mock_get.return_value.list_collection_names.return_value = ["test_collection"]
        assert await collection.collection_exists()


# region Key storage_name (#15017)


def _aliased_fields(key_storage_name: str | None) -> list[VectorStoreField]:
    return [
        VectorStoreField("key", name="id", storage_name=key_storage_name, type="str"),
        VectorStoreField("data", name="title", storage_name="doc_title", type="str"),
    ]


@vectorstoremodel(collection_name="unused")
@dataclass
class _AliasedDataclassRecord:
    id: Annotated[str, VectorStoreField("key", storage_name="doc_id")]
    title: Annotated[str, VectorStoreField("data", storage_name="doc_title")]


@vectorstoremodel(collection_name="unused")
class _AliasedPydanticRecord(BaseModel):
    id: Annotated[str, VectorStoreField("key", storage_name="doc_id")]
    title: Annotated[str, VectorStoreField("data", storage_name="doc_title")]


class _FakeMongoCollection:
    """In-memory stand-in for a pymongo collection, keyed by ``_id``."""

    def __init__(self) -> None:
        self.docs: dict[Any, dict[str, Any]] = {}

    async def bulk_write(self, operations, ordered: bool = False):
        result = MagicMock()
        result.upserted_ids = {}
        for operation in operations:
            self.docs[operation._filter["_id"]] = dict(operation._doc)
        return result

    def find(self, query):
        cursor = MagicMock()
        keys = query["_id"]["$in"]
        cursor.to_list = AsyncMock(return_value=[dict(self.docs[key]) for key in keys if key in self.docs])
        return cursor


def _make_aliased_records(record_type, rows):
    if record_type is dict:
        return [{"id": i, "title": t} for i, t in rows]
    return [record_type(id=i, title=t) for i, t in rows]


def _as_plain(record) -> dict[str, Any]:
    if isinstance(record, dict):
        return dict(record)
    if isinstance(record, BaseModel):
        return record.model_dump()
    return {"id": record.id, "title": record.title}


@mark.parametrize("key_storage_name", ["doc_id", "_id", None], ids=["aliased_key", "id_storage_name", "plain_key"])
@mark.parametrize(
    "record_type", [dict, _AliasedDataclassRecord, _AliasedPydanticRecord], ids=["dict", "dataclass", "pydantic"]
)
async def test_mongodb_atlas_key_storage_name_round_trip(mongodb_atlas_unit_test_env, record_type, key_storage_name):
    # Pass the definition for every record type so the key storage_name parameter applies to all of them.
    collection = MongoDBAtlasCollection(
        record_type=record_type,
        definition=VectorStoreCollectionDefinition(fields=_aliased_fields(key_storage_name)),
        collection_name="test_collection",
    )
    fake = _FakeMongoCollection()
    with patch.object(collection, "_get_collection", return_value=fake):
        rows = [("a", "first"), ("b", "second"), ("c", "third")]
        await collection.upsert(_make_aliased_records(record_type, rows))

        assert len(fake.docs) == 3
        assert set(fake.docs) == {"a", "b", "c"}
        for doc in fake.docs.values():
            assert "doc_id" not in doc
            if key_storage_name == "_id":
                assert set(doc) <= {"_id", "doc_title", "title"}

        got = await collection.get(["a", "b", "c"])
        assert sorted((_as_plain(r) for r in got), key=lambda r: r["id"]) == [{"id": i, "title": t} for i, t in rows]


def test_mongodb_atlas_replace_and_reset_key_field_use_storage_name(mongodb_atlas_unit_test_env):
    collection = MongoDBAtlasCollection(
        record_type=dict,
        definition=VectorStoreCollectionDefinition(fields=_aliased_fields("doc_id")),
        collection_name="test_collection",
    )
    # dict/dataclass serialization: keyed by storage name
    assert collection._replace_key_field({"doc_id": "a", "doc_title": "first"}) == {"_id": "a", "doc_title": "first"}
    # pydantic serialization: keyed by field name
    assert collection._replace_key_field({"id": "a", "title": "first"}) == {"_id": "a", "title": "first"}
    assert collection._reset_key_field({"_id": "a", "doc_title": "first"}) == {"doc_id": "a", "doc_title": "first"}


# endregion


@vectorstoremodel(collection_name="unused")
@dataclass
class _CollidingDataclassRecord:
    id: Annotated[str, VectorStoreField("key", storage_name="title")]
    title: Annotated[str, VectorStoreField("data", storage_name="doc_title")]


@vectorstoremodel(collection_name="unused")
class _CollidingPydanticRecord(BaseModel):
    id: Annotated[str, VectorStoreField("key", storage_name="title")]
    title: Annotated[str, VectorStoreField("data", storage_name="doc_title")]


def _colliding_fields() -> list[VectorStoreField]:
    # The key's storage name equals the data field's name.
    return [
        VectorStoreField("key", name="id", storage_name="title", type="str"),
        VectorStoreField("data", name="title", storage_name="doc_title", type="str"),
    ]


@mark.parametrize(
    "record_type", [dict, _CollidingDataclassRecord, _CollidingPydanticRecord], ids=["dict", "dataclass", "pydantic"]
)
async def test_mongodb_atlas_key_storage_name_colliding_with_data_field_name(mongodb_atlas_unit_test_env, record_type):
    collection = MongoDBAtlasCollection(
        record_type=record_type,
        definition=VectorStoreCollectionDefinition(fields=_colliding_fields()),
        collection_name="test_collection",
    )
    fake = _FakeMongoCollection()
    rows = [("a", "same"), ("b", "same"), ("c", "other")]
    with patch.object(collection, "_get_collection", return_value=fake):
        await collection.upsert(_make_aliased_records(record_type, rows))

        # Each record keeps its own key as _id, even when records share a title.
        assert set(fake.docs) == {"a", "b", "c"}
        assert len(fake.docs) == 3
