#!/usr/bin/env python3
"""Analyze network pre/post check snapshots via an OpenAI-compatible LLM API."""

import difflib
import json
import os
import sys
import urllib.error
import urllib.request


def read_if_exists(path: str) -> str:
    if path and os.path.isfile(path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    return ""


def build_prompt(host: str, pre: str, post: str, impact: str) -> tuple[str, str]:
    if pre and post:
        diff = "".join(
            difflib.unified_diff(
                pre.splitlines(keepends=True),
                post.splitlines(keepends=True),
                fromfile="pre_check.txt",
                tofile="post_check.txt",
                n=2,
            )
        )
        mode = "POST-CHANGE DIFF"
        body = diff[:24000] if diff else "No textual differences between pre_check.txt and post_check.txt."
        instruction = (
            f"Review this pre/post CLI diff for Cisco device '{host}'. "
            "Respond concisely with:\n"
            "STATUS: PASS | WARN | CRITICAL\n"
            "FINDINGS:\n- <bullet points on interface/BGP/OSPF/route/environment/log changes>"
        )
    else:
        mode = "PRE-UPGRADE GO/NO-GO"
        combined = ""
        if impact:
            combined += f"=== PRE-UPGRADE CHECKS ===\n{impact[:12000]}\n\n"
        if pre:
            combined += f"=== PRE-CHECK SNAPSHOT ===\n{pre[:12000]}\n"
        body = combined or "No pre-check or impact files found."
        instruction = (
            f"Perform a pre-upgrade Go/No-Go review for Cisco device '{host}'. "
            "Check CPU/memory, PSU/fans, BGP/OSPF state, critical logs, and install impact. "
            "Respond concisely with:\n"
            "STATUS: GO | WARN | NO-GO\n"
            "FINDINGS:\n- <bullet points>"
        )
    return mode, f"{instruction}\n\n{body}"


def call_llm(api_url: str, api_key: str, model: str, prompt: str) -> str:
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a senior Cisco network engineer reviewing switch/router operational outputs.",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(api_url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: ai_analyze.py <host> <host_report_dir>", file=sys.stderr)
        return 1

    host = sys.argv[1]
    report_dir = sys.argv[2]

    api_url = os.environ.get("AI_API_URL", "").strip()
    if not api_url:
        print(f"{host}: SKIPPED (AI_API_URL not set)")
        return 0

    api_key = (
        os.environ.get("AI_API_KEY")
        or os.environ.get("AI_API_TOKEN")
        or os.environ.get("AI_TOKEN")
        or ""
    ).strip()
    model = os.environ.get("AI_MODEL", "gpt-4o-mini").strip()

    pre = read_if_exists(os.path.join(report_dir, "pre_check.txt"))
    post = read_if_exists(os.path.join(report_dir, "post_check.txt"))
    impact = read_if_exists(os.path.join(report_dir, "nxos_pre_upgrade_checks.txt")) or read_if_exists(
        os.path.join(report_dir, "ios_pre_upgrade_checks.txt")
    )

    if not any([pre, post, impact]):
        print(f"{host}: SKIPPED (no snapshot files found in {report_dir})")
        return 0

    mode, prompt = build_prompt(host, pre, post, impact)
    try:
        result = call_llm(api_url, api_key, model, prompt)
    except (urllib.error.URLError, KeyError, ValueError) as exc:
        print(f"{host}: AI_ERROR ({exc})")
        return 0

    out_path = os.path.join(report_dir, "ai_review.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"=== {mode}: {host} ===\n{result}\n")

    first_line = result.splitlines()[0] if result else "DONE"
    print(f"{host} [{mode}]: {first_line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
