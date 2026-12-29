# Copyright (c) Microsoft. All rights reserved.

import faiss
import numpy as np
from pytest import fixture, mark, raises

from semantic_kernel.connectors.faiss import FaissCollection, FaissStore
from semantic_kernel.data.vector import DistanceFunction, VectorStoreCollectionDefinition, VectorStoreField
from semantic_kernel.exceptions import VectorStoreInitializationException


@fixture(scope="function")
def data_model_def() -> VectorStoreCollectionDefinition:
    return VectorStoreCollectionDefinition(
        fields=[
            VectorStoreField("key", name="id"),
            VectorStoreField("data", name="content"),
            VectorStoreField(
                "vector",
                name="vector",
                dimensions=5,
                index_kind="flat",
                distance_function="dot_prod",
                type="float",
            ),
        ]
    )


@fixture(scope="function")
def store() -> FaissStore:
    return FaissStore()


@fixture(scope="function")
def faiss_collection(data_model_def):
    return FaissCollection(record_type=dict, definition=data_model_def, collection_name="test")


async def test_store_get_collection(store, data_model_def):
    collection = store.get_collection(dict, definition=data_model_def, collection_name="test")
    assert collection.collection_name == "test"
    assert collection.record_type is dict
    assert collection.definition == data_model_def
    assert collection.inner_storage == {}


@mark.parametrize(
    "dist",
    [
        DistanceFunction.EUCLIDEAN_SQUARED_DISTANCE,
        DistanceFunction.DOT_PROD,
    ],
)
async def test_ensure_collection_exists(store, data_model_def, dist):
    for field in data_model_def.fields:
        if field.name == "vector":
            field.distance_function = dist
    collection = store.get_collection(collection_name="test", record_type=dict, definition=data_model_def)
    await collection.ensure_collection_exists()
    assert collection.inner_storage == {}
    assert collection.indexes
    assert collection.indexes["vector"] is not None


async def test_ensure_collection_exists_incompatible_dist(store, data_model_def):
    for field in data_model_def.fields:
        if field.name == "vector":
            field.distance_function = "cosine_distance"
    collection = store.get_collection(collection_name="test", record_type=dict, definition=data_model_def)
    with raises(VectorStoreInitializationException):
        await collection.ensure_collection_exists()


async def test_ensure_collection_exists_custom(store, data_model_def):
    index = faiss.IndexFlat(5)
    collection = store.get_collection(collection_name="test", record_type=dict, definition=data_model_def)
    await collection.ensure_collection_exists(index=index)
    assert collection.inner_storage == {}
    assert collection.indexes
    assert collection.indexes["vector"] is not None
    assert collection.indexes["vector"] == index
    assert collection.indexes["vector"].is_trained is True
    await collection.ensure_collection_deleted()


async def test_ensure_collection_exists_custom_untrained(store, data_model_def):
    index = faiss.IndexIVFFlat(faiss.IndexFlat(5), 5, 10)
    collection = store.get_collection(collection_name="test", record_type=dict, definition=data_model_def)
    with raises(VectorStoreInitializationException):
        await collection.ensure_collection_exists(index=index)
    del index


async def test_ensure_collection_exists_custom_dict(store, data_model_def):
    index = faiss.IndexFlat(5)
    collection = store.get_collection(collection_name="test", record_type=dict, definition=data_model_def)
    await collection.ensure_collection_exists(indexes={"vector": index})
    assert collection.inner_storage == {}
    assert collection.indexes
    assert collection.indexes["vector"] is not None
    assert collection.indexes["vector"] == index
    await collection.ensure_collection_deleted()


@mark.parametrize("use_index_dict", [False, True], ids=["single-index", "index-dict"])
@mark.parametrize("index_kind", ["flat-l2", "flat-ip", "hnsw"])
async def test_custom_index_upsert_and_search(store, data_model_def, use_index_dict, index_kind):
    collection = store.get_collection(collection_name="test", record_type=dict, definition=data_model_def)
    records = [
        {"id": "first", "content": "first record", "vector": [1.0, 0.0, 0.0, 0.0, 0.0]},
        {"id": "second", "content": "second record", "vector": [-1.0, 0.0, 0.0, 0.0, 0.0]},
    ]

    for _ in range(2):
        if index_kind == "flat-l2":
            index = faiss.IndexFlatL2(5)
        elif index_kind == "flat-ip":
            index = faiss.IndexFlatIP(5)
        else:
            index = faiss.IndexHNSWFlat(5, 4)
        kwargs = {"indexes": {"vector": index}} if use_index_dict else {"index": index}
        await collection.ensure_collection_exists(**kwargs)
        assert collection.indexes["vector"] is index

        assert await collection.upsert(records[0]) == "first"
        key_map = collection.indexes_key_map["vector"]
        await collection.ensure_collection_exists(**kwargs)
        assert collection.indexes_key_map["vector"] is key_map
        assert key_map == {"first": 0}
        assert await collection.upsert(records[1:]) == ["second"]
        assert key_map == {"first": 0, "second": 1}

        results = await collection.search(
            vector=records[0]["vector"], top=2, include_total_count=True, include_vectors=True
        )
        assert results.total_count == 2
        assert [result.record async for result in results.results] == records
        assert await collection.get("first", include_vectors=True) == records[0]
        assert index.ntotal == 2

        await collection.ensure_collection_deleted()
        assert collection.indexes == {}
        assert collection.indexes_key_map == {}
        assert collection.inner_storage == {}


async def test_upsert(faiss_collection):
    await faiss_collection.ensure_collection_exists()
    record = {"id": "testid", "content": "test content", "vector": [0.1, 0.2, 0.3, 0.4, 0.5]}
    key = await faiss_collection.upsert(record)
    assert key == "testid"
    assert faiss_collection.inner_storage == {"testid": record}
    await faiss_collection.ensure_collection_deleted()


async def test_get(faiss_collection):
    await faiss_collection.ensure_collection_exists()
    record = {"id": "testid", "content": "test content", "vector": [0.1, 0.2, 0.3, 0.4, 0.5]}
    await faiss_collection.upsert(record)
    result = await faiss_collection.get("testid")
    assert result["id"] == record["id"]
    assert result["content"] == record["content"]
    await faiss_collection.ensure_collection_deleted()


async def test_get_missing(faiss_collection):
    await faiss_collection.ensure_collection_exists()
    result = await faiss_collection.get("testid")
    assert result is None
    await faiss_collection.ensure_collection_deleted()


async def test_delete(faiss_collection):
    await faiss_collection.ensure_collection_exists()
    record = {"id": "testid", "content": "test content", "vector": [0.1, 0.2, 0.3, 0.4, 0.5]}
    await faiss_collection.upsert(record)
    await faiss_collection.delete("testid")
    assert faiss_collection.inner_storage == {}
    await faiss_collection.ensure_collection_deleted()


async def test_collection_exists(faiss_collection):
    assert await faiss_collection.collection_exists() is False
    await faiss_collection.ensure_collection_exists()
    assert await faiss_collection.collection_exists() is True
    await faiss_collection.ensure_collection_deleted()


async def test_ensure_collection_deleted(faiss_collection):
    await faiss_collection.ensure_collection_exists()
    record = {"id": "testid", "content": "test content", "vector": [0.1, 0.2, 0.3, 0.4, 0.5]}
    await faiss_collection.upsert(record)
    assert faiss_collection.inner_storage == {"testid": record}
    await faiss_collection.ensure_collection_deleted()
    assert faiss_collection.inner_storage == {}


@mark.parametrize("dist", [DistanceFunction.EUCLIDEAN_SQUARED_DISTANCE, DistanceFunction.DOT_PROD])
async def test_ensure_collection_exists_and_search(faiss_collection, dist):
    for field in faiss_collection.definition.fields:
        if field.name == "vector":
            field.distance_function = dist
    await faiss_collection.ensure_collection_exists()
    record1 = {"id": "testid1", "content": "test content", "vector": [1.0, 1.0, 1.0, 1.0, 1.0]}
    record2 = {"id": "testid2", "content": "test content", "vector": [-1.0, -1.0, -1.0, -1.0, -1.0]}
    await faiss_collection.upsert([record1, record2])
    results = await faiss_collection.search(
        vector=[0.9, 0.9, 0.9, 0.9, 0.9],
        vector_property_name="vector",
        include_total_count=True,
        include_vectors=True,
    )
    assert results.total_count == 2
    idx = 0
    async for res in results.results:
        assert res.record == record1 if idx == 0 else record2
        idx += 1
    await faiss_collection.ensure_collection_deleted()


def _ranked_records(count: int) -> list[dict]:
    """Each record is further from [1, 0, 0, 0, 0] than the one before and only the last one has content "match"."""
    return [
        {
            "id": f"id{i}",
            "content": "match" if i == count - 1 else "other",
            "vector": [1.0 - i / count, 0.0, 0.0, 0.0, 0.0],
        }
        for i in range(count)
    ]


async def _search_ids(collection, **kwargs) -> list[str]:
    results = await collection.search(vector=[1.0, 0.0, 0.0, 0.0, 0.0], vector_property_name="vector", **kwargs)
    return [result.record["id"] async for result in results.results]


@mark.parametrize(
    "index",
    [faiss.IndexFlatIP(5), faiss.IndexFlatL2(5), faiss.IndexHNSWFlat(5, 4, faiss.METRIC_INNER_PRODUCT)],
    ids=["flat-ip", "flat-l2", "hnsw"],
)
async def test_search_filter_finds_match_behind_closer_records(faiss_collection, index):
    index = faiss.clone_index(index)
    await faiss_collection.ensure_collection_exists(index=index)
    await faiss_collection.upsert(_ranked_records(6))

    assert await _search_ids(faiss_collection, top=3, filter=lambda x: x.content == "match") == ["id5"]
    assert await _search_ids(faiss_collection, top=2, filter=lambda x: x.content == "other") == ["id0", "id1"]
    assert await _search_ids(faiss_collection, top=2, filter=lambda x: x.content == "missing") == []


@mark.parametrize(
    "index",
    [faiss.IndexFlatIP(5), faiss.IndexFlatL2(5), faiss.IndexHNSWFlat(5, 16)],
    ids=["flat-ip", "flat-l2", "hnsw"],
)
async def test_search_common_filter_checks_few_records(faiss_collection, index):
    await faiss_collection.ensure_collection_exists(index=faiss.clone_index(index))
    await faiss_collection.upsert(_ranked_records(1000))
    checked = []

    def every_third(record) -> bool:
        checked.append(record.id)
        return int(record.id[2:]) % 3 == 2

    assert await _search_ids(faiss_collection, top=3, skip=1, filter=every_third) == ["id5", "id8", "id11"]
    assert len(checked) < 100
    text_filters = ["lambda x: x.content == 'other'", "lambda x: x.id != 'id1'"]
    assert await _search_ids(faiss_collection, top=3, filter=text_filters) == ["id0", "id2", "id3"]


@mark.parametrize("first", [500, 995, 1000], ids=["common-but-far", "rare", "no-match"])
@mark.parametrize("index", ["Flat", "HNSW16", "IVF2,Flat", "L2norm,Flat"])
async def test_search_filter_without_close_matches(faiss_collection, index, first):
    index = faiss.index_factory(5, index, faiss.METRIC_L2)
    index.train(np.eye(5, dtype=np.float32))
    await faiss_collection.ensure_collection_exists(index=index)
    records = _ranked_records(1000)
    for i, record in enumerate(records):
        record["vector"][1] = i / 1000
    await faiss_collection.upsert(records)

    expected = [f"id{i}" for i in range(first, 1000)][:3]
    assert await _search_ids(faiss_collection, top=3, filter=lambda x: int(x.id[2:]) >= first) == expected


async def test_search_filter_index_without_selector():
    """IndexFlat1D is a flat index, but it doesn't accept search parameters."""
    definition = VectorStoreCollectionDefinition(
        fields=[VectorStoreField("key", name="id"), VectorStoreField("vector", name="vector", dimensions=1)]
    )
    collection = FaissCollection(record_type=dict, definition=definition, collection_name="test")
    await collection.ensure_collection_exists(index=faiss.IndexFlat1D())
    await collection.upsert([{"id": f"id{i}", "vector": [float(i)]} for i in range(6)])

    results = await collection.search(vector=[1.0], top=2, filter=lambda x: x.id not in ("id0", "id1"))
    assert [result.record["id"] async for result in results.results] == ["id2", "id3"]


@mark.parametrize("skip", [0, 1, 5])
async def test_search_total_count(faiss_collection, skip):
    await faiss_collection.ensure_collection_exists()
    await faiss_collection.upsert(_ranked_records(6))
    search = {"vector": [1.0, 0.0, 0.0, 0.0, 0.0], "top": 2, "skip": skip, "include_total_count": True}

    assert (await faiss_collection.search(**search)).total_count == 6
    assert (await faiss_collection.search(**search, filter=lambda x: x.content == "other")).total_count == 5


async def test_search_skip(faiss_collection):
    await faiss_collection.ensure_collection_exists()
    await faiss_collection.upsert(_ranked_records(6))

    assert await _search_ids(faiss_collection, top=2) == ["id0", "id1"]
    assert await _search_ids(faiss_collection, top=2, skip=2) == ["id2", "id3"]
    assert await _search_ids(faiss_collection, top=2, skip=5) == ["id5"]
    assert await _search_ids(faiss_collection, top=2, skip=6) == []
    assert await _search_ids(faiss_collection, top=2, skip=3, filter=lambda x: x.content == "other") == ["id3", "id4"]


async def test_search_ignores_missing_results(faiss_collection):
    """An IVF index searches only the nearest cluster, so it returns -1 when that has fewer vectors than top."""
    index = faiss.IndexIVFFlat(faiss.IndexFlatIP(5), 5, 2, faiss.METRIC_INNER_PRODUCT)
    near, far = [1.0, 0.0, 0.0, 0.0, 0.0], [-1.0, 0.0, 0.0, 0.0, 0.0]
    index.train(np.array([near, far], dtype=np.float32))
    await faiss_collection.ensure_collection_exists(index=index)
    await faiss_collection.upsert([
        {"id": "near", "content": "near", "vector": near},
        {"id": "far", "content": "far", "vector": far},
    ])

    assert await _search_ids(faiss_collection, top=2) == ["near"]


async def test_search_empty_collection(faiss_collection):
    await faiss_collection.ensure_collection_exists()

    assert await _search_ids(faiss_collection, top=2) == []
