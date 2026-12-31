"""protobuf 版のレスポンスのテスト。JSON 版と同じ内容が届くことを確かめる。"""
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_predict_stock_use_case
from app.main import create_app
from app.presentation.api.generated import predict_pb2 as pb
from tests.fakes import InMemoryPriceRepository, NotFoundPriceRepository, demo_history

PROTOBUF = "application/x-protobuf"
FAST = {"feature_set": "basic", "validation": "holdout"}


def _get(repo=None, accept=PROTOBUF, **params):
    settings = Settings()
    client = TestClient(create_app(settings, build_predict_stock_use_case(settings, repo=repo)))
    return client.get("/api/predict", params=params, headers={"Accept": accept})


def _optional(message, field):
    return getattr(message, field) if message.HasField(field) else None


def _to_json_shape(p: pb.PredictResponse) -> dict:
    """protobuf を JSON 版と同じ形の dict に直す（比較用）。"""
    m = p.metrics
    metrics = {f.name: getattr(m, f.name) for f in m.DESCRIPTOR.fields}
    metrics |= {
        "train_period": [m.train_period.start, m.train_period.end],
        "test_period": [m.test_period.start, m.test_period.end],
        "validation": pb.Validation.Name(m.validation).removeprefix("VALIDATION_").lower(),
        "feature_set": pb.FeatureSet.Name(m.feature_set).removeprefix("FEATURE_SET_").lower(),
        "retrain_every": _optional(m, "retrain_every"),
        "benchmark": _optional(m, "benchmark"),
    }
    return {
        "ticker": p.ticker,
        "name": _optional(p, "name"),
        "latest_date": p.latest_date,
        "latest_close": p.latest_close,
        "next_up_probability": p.next_up_probability,
        "metrics": metrics,
        "prices": [{"date": x.date, "close": x.close, "open": x.open} for x in p.prices],
        "equity": [{"date": x.date, "strategy": x.strategy, "buy_hold": x.buy_hold} for x in p.equity],
    }


@pytest.mark.parametrize("params", [{}, FAST], ids=["default", "basic_holdout"])
def test_protobuf_has_same_content_as_json(params):
    res = _get(ticker="DEMO", **params)
    assert res.status_code == 200
    assert res.headers["content-type"] == PROTOBUF
    as_json = _get(ticker="DEMO", accept="application/json", **params)
    assert _to_json_shape(pb.PredictResponse.FromString(res.content)) == as_json.json()
    assert len(res.content) < len(as_json.content)


def test_missing_name_is_distinguishable_from_empty():
    res = _get(InMemoryPriceRepository(demo_history(400), name=None), ticker="7203.T", **FAST)
    assert not pb.PredictResponse.FromString(res.content).HasField("name")


@pytest.mark.parametrize("accept", ["*/*", "application/json", "text/html,*/*;q=0.8"])
def test_json_is_still_the_default(accept):
    res = _get(ticker="DEMO", accept=accept, **FAST)
    assert res.headers["content-type"] == "application/json"
    assert res.json()["ticker"] == "DEMO"


@pytest.mark.parametrize("accept", [PROTOBUF, "application/json"])
def test_caches_are_told_that_accept_matters(accept):
    assert "accept" in _get(ticker="DEMO", accept=accept, **FAST).headers["vary"].lower()


def test_errors_stay_json():
    res = _get(NotFoundPriceRepository(), ticker="XXXX")
    assert res.status_code == 404
    assert "XXXX" in res.json()["detail"]
