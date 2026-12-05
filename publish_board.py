"""Safely publish a board's downloaded JSON after another commit may have landed."""
import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path


def git(*args, check=True):
    p = subprocess.run(["git", *args], text=True, capture_output=True)
    if check and p.returncode:
        raise RuntimeError("git " + " ".join(args) + ": " + p.stderr)
    return p


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--watchlist", required=True)
    args = parser.parse_args()
    data_path = Path(args.data)
    watchlist_path = Path(args.watchlist)
    downloaded = json.loads(data_path.read_text(encoding="utf-8"))
    watchlist = watchlist_path.read_bytes()
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    for attempt in range(5):
        git("fetch", "origin", "main")
        git("reset", "--hard", "origin/main")
        # Preserve any latest watchlist edits and merge results by symbol/exchange.
        import csv
        import io
        original_rows = list(csv.DictReader(io.StringIO(watchlist_path.read_text(encoding="utf-8-sig"))))
        generated_rows = list(csv.DictReader(io.StringIO(watchlist.decode("utf-8-sig"))))
        original_keys = {(r["symbol"].upper(), r["exchange"].upper()) for r in original_rows}
        for row in generated_rows:
            key = (row["symbol"].upper(), row["exchange"].upper())
            if key not in original_keys:
                original_rows.append(row)
                original_keys.add(key)
        latest = json.loads(data_path.read_text(encoding="utf-8"))
        generated_prices = {(r["symbol"].upper(), r["exchange"].upper()): r
                            for r in downloaded.get("stocks", [])}
        existing_prices = {(r["symbol"].upper(), r["exchange"].upper()): r
                           for r in latest.get("stocks", [])}
        result = []
        for r in original_rows:
            key = (r["symbol"].upper(), r["exchange"].upper())
            new = generated_prices.get(key)
            old = existing_prices.get(key)
            if new and new.get("status") == "ok" and (
                not old or str(new.get("price_date") or "") >= str(old.get("price_date") or "")
            ):
                chosen = new
            else:
                chosen = old or new
            if chosen is None:
                chosen = {**r, "price": None, "lows": {}, "status": "pending"}
            result.append({**chosen, **r})
        updated = {
            "updated_at": downloaded.get("updated_at"),
            "total": len(result),
            "success": sum(x.get("status") == "ok" for x in result),
            "stocks": result,
        }
        data_path.write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8")
        with watchlist_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=["symbol", "isin", "exchange", "name"])
            writer.writeheader()
            writer.writerows(original_rows)
        git("add", args.data, args.watchlist)
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return
        git("commit", "-m", "Refresh usual stock screener data")
        pushed = git("push", "origin", "HEAD:main", check=False)
        if pushed.returncode == 0:
            print("Published " + str(len(result)) + " usual stock rows")
            return
        time.sleep(attempt + 1)
    raise RuntimeError("Could not publish latest Usual stock screener data")


if __name__ == "__main__":
    main()
