"""Run a single read-only retrieval against the caller's private index socket."""

import argparse
import json
import socket
import sys
from pathlib import Path

# The runner uses isolated Python (-I) in an empty, per-call working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.guards import UnsafePrompt, validate_prompt


def search_queries(question: str, query: str) -> list[str]:
    """Keep the validated question even if the model proposes an unsafe rewrite."""
    queries = [validate_prompt(question)]
    try:
        refined = validate_prompt(query)
    except UnsafePrompt:
        return queries
    if len(refined) <= 512 and "\n" not in refined and refined != queries[0]:
        queries.insert(0, refined)
    return queries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", required=True, help="One-use index socket")
    args = parser.parse_args()
    with socket.socket(socket.AF_UNIX) as connection:
        connection.connect(args.socket)
        with connection.makefile("rb") as channel:
            inputs = json.loads(channel.readline())
            queries = search_queries(**inputs)
            command = {"method": "rag_retrieval", "queries": queries}
            connection.sendall(json.dumps(command).encode() + b"\n")
            result = json.loads(channel.readline())
            print(f"Retrieved {result['count']} passages.")


if __name__ == "__main__":
    main()
