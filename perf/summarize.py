#!/usr/bin/env python3
"""Condense k6 summary files (<setup>__<endpoint>.json) into a Markdown table on stdout."""
import json
import pathlib
import sys

SETUP_LABELS = {"a": "PostgreSQL (sin Redis)", "b": "MongoDB (sin Redis)", "c": "MongoDB + Redis"}


def main():
    results_dir = pathlib.Path(sys.argv[1])
    print("| Setup | Endpoint | Requests | req/s | avg (ms) | p95 (ms) | Error % |")
    print("|---|---|---:|---:|---:|---:|---:|")
    for path in sorted(results_dir.glob("*__*.json")):
        setup, endpoint = path.stem.split("__", 1)
        metrics = json.loads(path.read_text())["metrics"]
        dur = metrics["http_req_duration"]["values"]
        print(
            f"| {SETUP_LABELS.get(setup, setup)} | {endpoint} "
            f"| {int(metrics['http_reqs']['values']['count'])} "
            f"| {metrics['http_reqs']['values']['rate']:.1f} "
            f"| {dur['avg']:.2f} | {dur['p(95)']:.2f} "
            f"| {metrics['http_req_failed']['values']['rate'] * 100:.2f} |"
        )


if __name__ == "__main__":
    main()
