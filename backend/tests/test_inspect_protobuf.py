"""手書きの読み取りが、公式ライブラリの書き出したバイト列を正しく読めることを確かめる。"""
import struct

import pytest

from app.presentation.api.generated import predict_pb2 as pb
from tools.inspect_protobuf import PROTO_FILE, describe, load_schema, read_fields, read_varint

SCHEMA = load_schema(PROTO_FILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("data, value", [("00", 0), ("7f", 127), ("8001", 128), ("ac02", 300)])
def test_read_varint(data, value):
    raw = bytes.fromhex(data)
    assert read_varint(raw, 0) == (value, len(raw))


def test_string_field_bytes():
    data = pb.PredictResponse(ticker="DEMO").SerializeToString()
    assert data.hex(" ") == "0a 04 44 45 4d 4f"
    (f,) = read_fields(data)
    assert (f.number, f.wire_type, f.payload) == (1, 2, b"DEMO")


def test_double_is_eight_little_endian_bytes():
    (f,) = read_fields(pb.PredictResponse(latest_close=2850.5).SerializeToString())
    assert (f.number, f.wire_type, struct.unpack("<d", f.payload)[0]) == (4, 1, 2850.5)


def test_default_values_are_not_sent_but_optional_ones_are():
    assert pb.Metrics(trades=0).SerializeToString() == b""
    assert pb.Metrics(retrain_every=0).SerializeToString().hex(" ") == "68 00"


def test_field_number_16_needs_two_tag_bytes():
    (f,) = read_fields(pb.Metrics(feature_count=11).SerializeToString())
    assert (f.number, len(f.tag)) == (16, 2)


def test_schema_matches_generated_code():
    """.proto を変えて generate.sh を忘れたときに気づけるようにする。"""
    generated = pb.DESCRIPTOR.message_types_by_name
    assert {n: {k: f.name for k, f in fs.items()} for n, fs in SCHEMA.messages.items()} == {
        n: {f.number: f.name for f in d.fields} for n, d in generated.items()
    }
    assert SCHEMA.enums == {
        n: {v.number: v.name for v in d.values} for n, d in pb.DESCRIPTOR.enum_types_by_name.items()
    }


def test_describe_shows_nested_enum_and_omits_long_arrays():
    data = pb.PredictResponse(
        metrics=pb.Metrics(validation=pb.VALIDATION_HOLDOUT, trades=-1),
        prices=[pb.PricePoint(date=f"2026-01-0{i}", close=i) for i in range(1, 6)],
    ).SerializeToString()
    text = "\n".join(describe(data, SCHEMA, "PredictResponse"))
    assert "2 = VALIDATION_HOLDOUT" in text
    assert "→ -1" in text
    assert '"2026-01-02"' in text and '"2026-01-03"' not in text
    assert "番号 7 が、ほかに 3 件" in text


@pytest.mark.parametrize("broken", ["0a", "0a0444", "80", "2100"])
def test_truncated_data_is_an_error(broken):
    with pytest.raises(ValueError):
        list(read_fields(bytes.fromhex(broken)))
