"""API が返す protobuf のバイト列を分解して表示する、学習用のツール。

protobuf ライブラリは使わず、仕様どおりに1バイトずつ手で読む。使い方（API を起動した状態で）:

    python -m tools.inspect_protobuf              # DEMO 銘柄
    python -m tools.inspect_protobuf 7203.T       # 銘柄を指定

バイト列は「タグ + 中身」の繰り返しでできている。

    タグ = フィールド番号 × 8 + 種類（下位3ビット）
    種類 0: varint（可変長の整数。int32 や enum）
    種類 1: 固定 8 バイト（double）
    種類 2: 長さ + その長さ分のデータ（文字列、入れ子の message）
    種類 5: 固定 4 バイト（float。このアプリでは使っていない）
"""
import argparse
import gzip
import re
import struct
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

PROTO_FILE = Path(__file__).resolve().parents[2] / "proto" / "predict.proto"
MAX_REPEATED = 2  # 配列は最初の数件だけ表示する

VARINT, FIXED64, LENGTH_DELIMITED, FIXED32 = 0, 1, 2, 5


# --- バイト列を読む（ここが protobuf の本体。スキーマは要らない） ---

@dataclass(frozen=True)
class RawField:
    number: int
    wire_type: int
    tag: bytes      # フィールド番号と種類
    length: bytes   # 中身の長さ（種類 2 のときだけ）
    payload: bytes  # 中身

    @property
    def size(self) -> int:
        return len(self.tag) + len(self.length) + len(self.payload)


def read_varint(data: bytes, pos: int) -> tuple[int, int]:
    """可変長の整数を読み、(値, 次の位置) を返す。

    1バイトのうち下位7ビットが値で、最上位ビットが 1 なら「まだ続く」という意味。
    7ビットずつ、小さい桁から順に並んでいる。例: 300 → ac 02
    """
    value = shift = 0
    while True:
        if pos >= len(data):
            raise ValueError("varint の途中でデータが終わっています")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift >= 70:
            raise ValueError("varint が長すぎます（最大 10 バイト）")


def read_fields(data: bytes) -> Iterator[RawField]:
    pos = 0
    while pos < len(data):
        start = pos
        tag, pos = read_varint(data, pos)
        tag_bytes, length_bytes = data[start:pos], b""
        number, wire_type = tag >> 3, tag & 0b111
        body = pos
        if wire_type == VARINT:
            _, end = read_varint(data, pos)
        elif wire_type == FIXED64:
            end = pos + 8
        elif wire_type == LENGTH_DELIMITED:
            length, body = read_varint(data, pos)
            length_bytes = data[pos:body]
            end = body + length
        elif wire_type == FIXED32:
            end = pos + 4
        else:
            raise ValueError(f"未対応の種類です: {wire_type}")
        if end > len(data):
            raise ValueError("中身の途中でデータが終わっています")
        yield RawField(number, wire_type, tag_bytes, length_bytes, data[body:end])
        pos = end


# --- スキーマを読む（番号に名前と型を付けるためだけに使う） ---

@dataclass(frozen=True)
class FieldDef:
    name: str
    type: str


@dataclass(frozen=True)
class Schema:
    messages: dict[str, dict[int, FieldDef]]
    enums: dict[str, dict[int, str]]


def load_schema(text: str) -> Schema:
    """predict.proto で使っている書き方だけに対応した、簡易的な読み取り。"""
    text = re.sub(r"//.*", "", text)
    messages, enums = {}, {}
    for kind, name, body in re.findall(r"(message|enum)\s+(\w+)\s*\{([^}]*)\}", text):
        if kind == "message":
            found = re.findall(r"(?:optional\s+|repeated\s+)?(\w+)\s+(\w+)\s*=\s*(\d+)\s*;", body)
            messages[name] = {int(n): FieldDef(field, type_) for type_, field, n in found}
        else:
            enums[name] = {int(n): v for v, n in re.findall(r"(\w+)\s*=\s*(\d+)\s*;", body)}
    return Schema(messages, enums)


# --- 表示する ---

def describe(data: bytes, schema: Schema, message: str, depth: int = 0) -> list[str]:
    lines: list[str] = []
    seen: dict[int, int] = {}
    fields = list(read_fields(data))
    totals: dict[int, int] = {}
    for f in fields:
        totals[f.number] = totals.get(f.number, 0) + 1

    indent = "    " * depth
    for f in fields:
        seen[f.number] = seen.get(f.number, 0) + 1
        if seen[f.number] > MAX_REPEATED:
            if seen[f.number] == totals[f.number]:
                lines.append(f"{indent}… 番号 {f.number} が、ほかに {totals[f.number] - MAX_REPEATED} 件")
            continue

        definition = schema.messages[message].get(f.number)
        name = f"{definition.name}（{definition.type}）" if definition else "スキーマにない番号"
        lines.append(f"{indent}■ {name}  {f.size} バイト")
        lines.append(f"{indent}  {_hex(f.tag):<12}→ 番号 {f.number}、種類 {f.wire_type}")
        if f.wire_type == LENGTH_DELIMITED:
            lines.append(f"{indent}  {_hex(f.length):<12}→ 長さ {len(f.payload)} バイト")
        if definition and definition.type in schema.messages:
            lines.append(f"{indent}  中身は {definition.type}:")
            lines += describe(f.payload, schema, definition.type, depth + 1)
        else:
            type_ = definition.type if definition else None
            lines.append(f"{indent}  {_hex(f.payload)} → {_value(f, type_, schema)}")
    return lines


def _value(f: RawField, type_: str | None, schema: Schema) -> str:
    if f.wire_type == VARINT:
        value, _ = read_varint(f.payload, 0)
        if type_ in schema.enums:
            return f"{value} = {schema.enums[type_].get(value, '不明')}"
        # 負の int32 は 64 ビットの補数で送られる（なので必ず 10 バイトになる）
        return str(value - (1 << 64) if value >= 1 << 63 else value)
    if f.wire_type == FIXED64 and type_ == "double":
        return repr(struct.unpack("<d", f.payload)[0])  # 小さい桁のバイトから並ぶ
    if f.wire_type == LENGTH_DELIMITED and type_ == "string":
        return f'"{f.payload.decode("utf-8")}"'
    return "型が分からないので解釈できない"


def _hex(data: bytes) -> str:
    return data.hex(" ")


def size_table(json_bytes: bytes, proto_bytes: bytes) -> list[str]:
    rows = [
        ("JSON", json_bytes),
        ("protobuf", proto_bytes),
        ("JSON + gzip", gzip.compress(json_bytes)),
        ("protobuf + gzip", gzip.compress(proto_bytes)),
    ]
    return [f"  {label:<16}{len(body):>8,} バイト" for label, body in rows]


def _fetch(url: str, accept: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": accept})) as res:
        return res.read()


def main() -> None:
    parser = argparse.ArgumentParser(description="API が返す protobuf のバイト列を分解して表示する")
    parser.add_argument("ticker", nargs="?", default="DEMO")
    parser.add_argument("--api", default="http://localhost:8000", help="API の URL")
    args = parser.parse_args()

    url = f"{args.api}/api/predict?{urllib.parse.urlencode({'ticker': args.ticker})}"
    try:
        proto_bytes = _fetch(url, "application/x-protobuf")
        json_bytes = _fetch(url, "application/json")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API がエラーを返しました（{e.code}）: {e.read().decode('utf-8', 'replace')}")
    except urllib.error.URLError as e:
        raise SystemExit(f"API に接続できません（{args.api}）。起動しているか確認してください: {e.reason}")

    schema = load_schema(PROTO_FILE.read_text(encoding="utf-8"))
    print("\n".join(describe(proto_bytes, schema, "PredictResponse")))
    print("\nサイズの比較（同じ内容）")
    print("\n".join(size_table(json_bytes, proto_bytes)))


if __name__ == "__main__":
    main()
