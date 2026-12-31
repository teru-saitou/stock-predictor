"""実行環境ごとの設定値。"""
import os
from dataclasses import dataclass, field


def _cors_origins_from_env() -> list[str]:
    # 公開先では CORS_ORIGINS に画面の URL をカンマ区切りで入れる
    # 例: CORS_ORIGINS=https://stock-predictor.vercel.app
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:3000")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


@dataclass(frozen=True)
class Settings:
    cors_origins: list[str] = field(default_factory=_cors_origins_from_env)
    test_ratio: float = 0.3
    min_rows: int = 200
    chart_days: int = 500
    retrain_every: int = 20  # ウォークフォワードの再学習間隔（営業日）


settings = Settings()
