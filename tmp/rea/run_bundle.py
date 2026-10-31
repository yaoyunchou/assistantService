# -*- coding: utf-8 -*-
"""用 REA 分析 ERP 前端 bundle（通过 Python 调用，正确传数组参数）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\yao\Desktop\work\2026\assistantService")
REA = Path.home() / "AppData/Local/npm-cache/_npx/da7caeae9db9c589/node_modules/.bin/rea.cmd"
OUT = ROOT / "tmp" / "rea"
OUT.mkdir(parents=True, exist_ok=True)

ENDPOINT = "http://127.0.0.1:9333"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "1F243910D730284DDB78B3467054B128"


def main() -> None:
    cmd = [
        str(REA), "analyze-web-bundle", ENDPOINT, TARGET,
        "--allowed-origins", "https://mms.pinduoduo.com",
        "--allowed-origins", "https://mms-static.pddpic.com",
        "--observation-ms", "3000",
        "--total-analysis-timeout-ms", "900000",
        "--max-heap-mb", "4096",
        "--format", "json",
    ]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200)
    print("exit:", r.returncode)
    text = r.stdout or ""
    (OUT / "bundle_raw.json").write_text(text, encoding="utf-8")
    if r.stderr:
        print("STDERR:", r.stderr[:1500])

    if not text.strip():
        print("no output")
        return

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        print("json parse fail:", e)
        print(text[:1500])
        return

    if "error" in data:
        print(json.dumps(data, ensure_ascii=False, indent=2)[:2500])
        return

    cap = data.get("capture", {})
    print(f"\nsources: {cap.get('scripts_observed')} analyzed: {cap.get('scripts_analyzed')}")
    obs = data.get("observations", {})
    print(f"chunks: {len(obs.get('chunks', {}).get('nodes', []))}")
    print(f"endpoints: {len(obs.get('endpoints', []))}")
    print(f"routes: {len(obs.get('routes', []))}")
    comp = data.get("completeness", {})
    print(f"completeness: {comp}")


if __name__ == "__main__":
    main()
