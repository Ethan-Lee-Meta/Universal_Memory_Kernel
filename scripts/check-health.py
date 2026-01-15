#!/usr/bin/env python3
import argparse
import time
import urllib.request
import urllib.error
import sys

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--path", default="/v1/health")
    ap.add_argument("--wait-sec", type=int, default=10)
    ap.add_argument("--timeout-sec", type=int, default=3)
    ap.add_argument("--sleep-sec", type=float, default=1.0)
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    url = f"{base}{args.path}"
    deadline = time.time() + max(0, args.wait_sec)

    last_err = None
    while True:
        try:
            req = urllib.request.Request(url=url, method="GET")
            with urllib.request.urlopen(req, timeout=args.timeout_sec) as resp:
                # Any 2xx is considered "up"
                if 200 <= resp.status < 300:
                    return 0
                last_err = RuntimeError(f"non-2xx status: {resp.status}")
        except Exception as e:
            last_err = e

        if time.time() >= deadline:
            sys.stderr.write(f"HEALTH_CHECK_FAILED url={url} err={last_err}\n")
            return 3

        time.sleep(args.sleep_sec)

if __name__ == "__main__":
    raise SystemExit(main())
