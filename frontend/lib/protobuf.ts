// protobuf のバイト列を、画面で使う PredictResponse 型に変換する。
// 構造は proto/predict.proto で定義し、generated/predict_pb.ts はそこから自動生成したもの。
import { fromBinary } from "@bufbuild/protobuf";
import {
  FeatureSet as PbFeatureSet,
  PredictResponseSchema,
  Validation as PbValidation,
  type DateRange,
  type Metrics as PbMetrics,
} from "@/lib/generated/predict_pb";
import type { FeatureSet, Metrics, PredictResponse, Validation } from "@/types/predict";

export const PROTOBUF_MEDIA_TYPE = "application/x-protobuf";

export function decodePrediction(bytes: Uint8Array): PredictResponse {
  // 生成されたコードでは latest_date → latestDate のように名前が変わる
  const p = fromBinary(PredictResponseSchema, bytes);
  if (!p.metrics) throw new Error("予測結果に metrics が含まれていません");
  return {
    ticker: p.ticker,
    name: p.name ?? null, // optional の項目は、値がなければ undefined になる
    latest_date: p.latestDate,
    latest_close: p.latestClose,
    next_up_probability: p.nextUpProbability,
    metrics: toMetrics(p.metrics),
    prices: p.prices.map(({ date, close, open }) => ({ date, close, open })),
    equity: p.equity.map(({ date, strategy, buyHold }) => ({ date, strategy, buy_hold: buyHold })),
  };
}

function toMetrics(m: PbMetrics): Metrics {
  return {
    train_period: toPeriod(m.trainPeriod),
    test_period: toPeriod(m.testPeriod),
    test_days: m.testDays,
    accuracy: m.accuracy,
    baseline_accuracy: m.baselineAccuracy,
    strategy_return: m.strategyReturn,
    buy_hold_return: m.buyHoldReturn,
    strategy_max_drawdown: m.strategyMaxDrawdown,
    buy_hold_max_drawdown: m.buyHoldMaxDrawdown,
    trades: m.trades,
    cost_per_trade: m.costPerTrade,
    validation: toValidation(m.validation),
    retrain_every: m.retrainEvery ?? null,
    folds: m.folds,
    feature_set: toFeatureSet(m.featureSet),
    feature_count: m.featureCount,
    benchmark: m.benchmark ?? null,
  };
}

function toPeriod(range: DateRange | undefined): [string, string] {
  if (!range) throw new Error("予測結果に期間が含まれていません");
  return [range.start, range.end];
}

function toValidation(v: PbValidation): Validation {
  switch (v) {
    case PbValidation.WALK_FORWARD:
      return "walk_forward";
    case PbValidation.HOLDOUT:
      return "holdout";
    default:
      throw new Error(`未知の検証方法です: ${v}`);
  }
}

function toFeatureSet(f: PbFeatureSet): FeatureSet {
  switch (f) {
    case PbFeatureSet.BASIC:
      return "basic";
    case PbFeatureSet.EXTENDED:
      return "extended";
    default:
      throw new Error(`未知の特徴量セットです: ${f}`);
  }
}
