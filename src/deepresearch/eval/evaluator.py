from __future__ import annotations

import json
import os
import random
import statistics
import time
from typing import Any

from ..orchestrator.react_orchestrator import ReactOrchestrator


class Evaluator:
    def __init__(self, orchestrator: ReactOrchestrator, output_dir: str) -> None:
        self.orchestrator = orchestrator
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def load_dataset(self, path: str) -> list[dict[str, Any]]:
        rows = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rows.append(json.loads(line))
        return rows

    async def run_dataset(
        self,
        path: str,
        sample_size: int | None = None,
        sample_seed: int = 42,
        ids: list[int] | None = None,
    ) -> dict[str, Any]:
        rows = self.load_dataset(path)
        if ids:
            id_set = set(ids)
            rows = [x for x in rows if int(x.get("id", -1)) in id_set]
        elif sample_size and sample_size < len(rows):
            rng = random.Random(sample_seed)
            rows = rng.sample(rows, sample_size)

        preds = []
        latencies = []
        for row in rows:
            qid = int(row.get("id", -1))
            question = str(row.get("question", ""))
            gold = str(row.get("answer", "")).strip()
            t0 = time.time()
            out = await self.orchestrator.run(question)
            latency = time.time() - t0
            latencies.append(latency)
            pred = str(out.get("answer", "")).strip()
            preds.append(
                {
                    "id": qid,
                    "question": question,
                    "gold": gold,
                    "pred": pred,
                    "correct": pred == gold,
                    "latency_s": latency,
                    "forced": bool(out.get("forced", False)),
                    "trace_id": out.get("trace_id", ""),
                }
            )

        metrics = self._metrics(preds, latencies)
        self._dump(preds, metrics)
        return {"predictions": preds, "metrics": metrics}

    def _metrics(self, preds: list[dict[str, Any]], latencies: list[float]) -> dict[str, Any]:
        n = len(preds) or 1
        correct = sum(1 for p in preds if p["correct"])
        forced = sum(1 for p in preds if p["forced"])
        sorted_l = sorted(latencies) if latencies else [0.0]
        p95_idx = min(len(sorted_l) - 1, int(0.95 * (len(sorted_l) - 1)))
        return {
            "count": len(preds),
            "accuracy": correct / n,
            "forced_rate": forced / n,
            "avg_latency_s": statistics.mean(latencies) if latencies else 0.0,
            "p95_latency_s": sorted_l[p95_idx],
        }

    def _dump(self, preds: list[dict[str, Any]], metrics: dict[str, Any]) -> None:
        pred_path = os.path.join(self.output_dir, "predictions.json")
        met_path = os.path.join(self.output_dir, "metrics.json")
        with open(pred_path, "w", encoding="utf-8") as f:
            json.dump(preds, f, ensure_ascii=False, indent=2)
        with open(met_path, "w", encoding="utf-8") as f:
            json.dump(metrics, f, ensure_ascii=False, indent=2)
