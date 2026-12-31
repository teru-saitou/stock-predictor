"""PredictResponse（JSON 版の型）を protobuf のバイト列に変換する。

構造は proto/predict.proto で定義し、generated/predict_pb2.py はそこから自動生成したもの。
"""
from datetime import date

from app.presentation.api.generated import predict_pb2 as pb
from app.presentation.api.schemas import MetricsOut, PredictResponse

PROTOBUF_MEDIA_TYPE = "application/x-protobuf"

_VALIDATION = {
    "walk_forward": pb.VALIDATION_WALK_FORWARD,
    "holdout": pb.VALIDATION_HOLDOUT,
}
_FEATURE_SET = {
    "basic": pb.FEATURE_SET_BASIC,
    "extended": pb.FEATURE_SET_EXTENDED,
}


def accepts_protobuf(accept: str | None) -> bool:
    """Accept ヘッダーで protobuf を名指しされたときだけ True（*/* は JSON のまま）。"""
    media_types = [part.split(";", 1)[0].strip().lower() for part in (accept or "").split(",")]
    return PROTOBUF_MEDIA_TYPE in media_types


def encode_predict_response(r: PredictResponse) -> bytes:
    message = pb.PredictResponse(
        ticker=r.ticker,
        name=r.name,  # optional の項目に None を渡すと「未設定」になり、バイト列に含まれない
        latest_date=r.latest_date.isoformat(),
        latest_close=r.latest_close,
        next_up_probability=r.next_up_probability,
        metrics=_metrics(r.metrics),
        prices=[
            pb.PricePoint(date=p.date.isoformat(), close=p.close, open=p.open) for p in r.prices
        ],
        equity=[
            pb.EquityPoint(date=e.date.isoformat(), strategy=e.strategy, buy_hold=e.buy_hold)
            for e in r.equity
        ],
    )
    return message.SerializeToString()


def _metrics(m: MetricsOut) -> pb.Metrics:
    # 形が違う4項目だけ変換し、残りは名前が同じなのでそのまま渡す
    converted = {"train_period", "test_period", "validation", "feature_set"}
    return pb.Metrics(
        train_period=_date_range(m.train_period),
        test_period=_date_range(m.test_period),
        validation=_VALIDATION[m.validation],
        feature_set=_FEATURE_SET[m.feature_set],
        **m.model_dump(exclude=converted),
    )


def _date_range(period: tuple[date, date]) -> pb.DateRange:
    start, end = period
    return pb.DateRange(start=start.isoformat(), end=end.isoformat())
