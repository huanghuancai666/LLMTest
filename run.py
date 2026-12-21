"""LLMTest console launcher.

Usage:
  python run.py                 # http://127.0.0.1:8790
  python run.py --host 0.0.0.0 --port 9000
"""
import argparse
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("LLMTEST_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("LLMTEST_PORT", "8790")))
    args = ap.parse_args()
    import uvicorn
    print(f"LLMTest console -> http://{args.host}:{args.port}")
    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    sys.exit(main())
