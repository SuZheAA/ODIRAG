"""Compare the paired deterministic and timed history records without a codec."""

import json
from math import ceil
from pathlib import Path

ROOT = Path(__file__).parent / "results"


def load(name):
    path = ROOT / f"20261229-zstd-{name}.jsonl"
    return list(map(json.loads, path.read_text().splitlines()))


def summarize():
    histories = load("history")
    profiles = load("profile")
    keys = {r["case"] for r in histories}
    expected = {
        f"{s}-{c}-{k}"
        for s in (9531, 9532, 9533)
        for c in ("near", "apart", "wide")
        for k in (2, 32)
    } | {"apprentice-0", "apprentice-1", "two-spells", "synthetic"}
    if keys != expected or len(keys) != len(histories):
        raise ValueError("missing or repeated histories")
    groups = {"2": [], "32": [], "prior": []}
    checked = 0
    for data, timing in zip(histories, profiles, strict=True):
        rows = data.pop("placements")
        (sample,) = timing.pop("placements")
        times = sample.pop("read_ns")
        peaks = sample.pop("python_peak_bytes")
        n = len(data["cuts"])
        if (
            data != timing
            or [r["budget"] for r in rows] != list(dict.fromkeys((0, 1, 2, 4, n - 1)))
            or sample != rows[2]
        ):
            raise ValueError("unpaired data")
        if len(set(rows[0]["bytes"].values())) != 1:
            raise ValueError("inconsistent full prices")
        for row in rows:
            allowed = {
                "rows": "FD",
                "tail": "FT",
                "whole": "FW",
                "dicts": "FTW",
                "joint": "FTWD",
            }
            if not (
                row["bytes"].keys()
                == row["tags"].keys()
                == times.keys()
                == peaks.keys()
                == allowed.keys()
            ):
                raise ValueError("missing codec")
            for m, tags in row["tags"].items():
                if (
                    not set(tags) <= set(allowed[m])
                    or len(tags) != n
                    or not tags.startswith("F")
                    or any(len(s) > row["budget"] for s in tags.split("F"))
                ):
                    raise ValueError("broken recovery bound")
                if len(times[m]) != 5 * n or peaks[m] <= 0:
                    raise ValueError("incomplete profile")
        checked += data["days_checked"]
        group = (
            data["case"].split("-")[-1] if data["case"].startswith("95") else "prior"
        )
        groups[group].append((rows, times, peaks))
    print("daily", checked)
    for group, runs in groups.items():
        costs = [r["bytes"] for rows, _, _ in runs for r in rows if r["budget"]]
        print(
            group,
            len(runs),
            len(costs),
            "whole < tail",
            sum(c["whole"] < c["tail"] for c in costs),
            "whole > tail",
            sum(c["whole"] > c["tail"] for c in costs),
            "joint < dicts",
            sum(c["joint"] < c["dicts"] for c in costs),
            "joint == whole",
            sum(c["joint"] == c["whole"] for c in costs),
        )
        for mode in ("rows", "tail", "whole", "dicts", "joint"):
            values = sorted(t for _, times, _ in runs for t in times[mode])
            print(
                mode,
                sum(rows[2]["bytes"][mode] for rows, _, _ in runs),
                sum(rows[2]["tags"][mode].count("F") for rows, _, _ in runs),
                len(values),
                [values[ceil(len(values) * p / 100) - 1] for p in (50, 95, 99)],
                max(peaks[mode] for _, _, peaks in runs),
            )


if __name__ == "__main__":
    summarize()
