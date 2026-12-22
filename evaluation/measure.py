"""Measures the matcher against hand-labelled pairs: python -m evaluation.measure

devices.csv   made-up entries for real equipment, in the uneven style of a hospital list
labels.csv    for each device, up to 12 recalls and whether each one covers it
recalls.json.gz  the FDA recalls as downloaded when the labels were made
"""

import csv
import gzip
import json
import sys
from pathlib import Path

from recall_tracker.db import Device, Recall
from recall_tracker.matching import LIKELY, POSSIBLE, Matcher

HERE = Path(__file__).parent


def load(name: str) -> list[dict]:
    with open(HERE / name, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def main() -> None:
    show_mistakes = "--mistakes" in sys.argv
    records = json.loads(gzip.decompress((HERE / "recalls.json.gz").read_bytes()))
    recalls = {r["number"]: Recall(**({"codes": ""} | r)) for r in records}
    labels = [label for label in load("labels.csv") if label["covered"] != "unclear"]

    for group in ("tuning", "test"):
        devices = {
            row["device"]: Device(
                manufacturer=row["manufacturer"], name=row["name"], model=row["model"], serial=""
            )
            for row in load("devices.csv")
            if row["set"] == group
        }
        matcher = Matcher(list(recalls.values()), list(devices.values()))
        scores = {
            (key, result.recall.number): result.score
            for key, device in devices.items()
            for result in matcher.find(device)
        }
        pairs = [label for label in labels if label["device"] in devices]
        covered = sum(pair["covered"] == "yes" for pair in pairs)
        print(f"\n{group}: {len(devices)} devices, {len(pairs)} pairs, {covered} truly covered")
        for name, threshold in (("likely", LIKELY), ("likely or possible", POSSIBLE)):
            hits = misses = false_alarms = 0
            for pair in pairs:
                score = scores.get((pair["device"], pair["recall"]), 0)
                truth, guess = pair["covered"] == "yes", score >= threshold
                hits += truth and guess
                misses += truth and not guess
                false_alarms += guess and not truth
                if show_mistakes and truth != guess:
                    product = " ".join(recalls[pair["recall"]].product.split())[:90]
                    kind = "missed" if truth else "false alarm"
                    print(f"  {kind} {pair['device']} {pair['recall']} {score} {product}")
            if covered:
                print(
                    f"  {name}: precision {hits / max(hits + false_alarms, 1):.0%} "
                    f"({hits} of {hits + false_alarms}), "
                    f"recall {hits / covered:.0%} ({hits} of {covered})"
                )


if __name__ == "__main__":
    main()
