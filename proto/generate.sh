#!/usr/bin/env bash
# predict.proto から Python と TypeScript のコードを作る。
# 事前に backend で `pip install -r requirements-dev.txt`、frontend で `npm install` をしておく。
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="backend/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

"$PYTHON" -m grpc_tools.protoc \
  --proto_path=proto \
  --python_out=backend/app/presentation/api/generated \
  --plugin=protoc-gen-es=frontend/node_modules/.bin/protoc-gen-es \
  --es_out=frontend/lib/generated \
  --es_opt=target=ts \
  predict.proto

echo "生成しました: backend/app/presentation/api/generated/predict_pb2.py, frontend/lib/generated/predict_pb.ts"
