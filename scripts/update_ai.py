#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 blackmatrix7 的 OpenAI / Gemini / Claude 三个规则集合并成一个 rule/AI.yaml + rule/AI.list。

- 依次拉取上游（jsDelivr 主源，raw.githubusercontent.com 兜底）
- 按原顺序合并、按规则文本去重
- 只有内容变化时才 commit + push（--no-push 只写文件）
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) guizhe-ai-builder/1.0"}
SOURCES = [
    ("OpenAI", "OpenAI/OpenAI.yaml", [
        "https://cdn.jsdelivr.net/gh/blackmatrix7/ios_rule_script@master/rule/Clash/OpenAI/OpenAI.yaml",
        "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/OpenAI/OpenAI.yaml",
    ]),
    ("Gemini", "Gemini/Gemini.yaml", [
        "https://cdn.jsdelivr.net/gh/blackmatrix7/ios_rule_script@master/rule/Clash/Gemini/Gemini.yaml",
        "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Gemini/Gemini.yaml",
    ]),
    ("Claude", "Claude/Claude.yaml", [
        "https://cdn.jsdelivr.net/gh/blackmatrix7/ios_rule_script@master/rule/Clash/Claude/Claude.yaml",
        "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Claude/Claude.yaml",
    ]),
]
OUT_YAML = REPO / "rule/AI.yaml"
OUT_LIST = REPO / "rule/AI.list"


def fetch_text(urls: list[str]) -> str:
    last_err = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8-sig", "replace")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    raise RuntimeError(f"全部地址失败: {last_err}")


def parse_payload(text: str) -> list[str]:
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("payload"), list):
        raise ValueError("缺少 payload 列表")
    out = []
    for item in doc["payload"]:
        if not isinstance(item, str):
            continue
        rule = item.strip()
        if rule and not rule.startswith("#"):
            out.append(rule)
    return out


def build_outputs(sections: list[tuple[str, list[str]]], counts: dict[str, int]) -> tuple[str, str]:
    merged = [r for _label, rules in sections for r in rules]
    header = [
        "# 由 scripts/update_ai.py 自动生成：合并 blackmatrix7 的 OpenAI / Gemini / Claude",
        "# 来源: " + " / ".join(f"{k} {v}" for k, v in counts.items()),
        "# 规则数: " + str(len(merged)),
    ]
    yaml_lines = header + ["payload:"]
    list_lines = list(header)
    for label, rules in sections:
        if not rules:
            continue
        yaml_lines.append(f"  # {label}")
        yaml_lines.extend(f"  - {r}" for r in rules)
        list_lines.append(f"# {label}")
        list_lines.extend(rules)
    yaml_text = "\n".join(yaml_lines) + "\n"
    list_text = "\n".join(list_lines) + "\n"
    return yaml_text, list_text


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true", help="只写文件，不 commit/push")
    args = ap.parse_args()

    if not git("status", "--porcelain").strip():
        try:
            git("pull", "--rebase", "--quiet", "origin", "main")
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] git pull 失败，继续用当前工作树: {exc}")

    sections: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    counts: dict[str, int] = {}
    for label, _path, urls in SOURCES:
        try:
            rules = parse_payload(fetch_text(urls))
        except Exception as exc:  # noqa: BLE001
            print(f"[错误] 拉取/解析 {label} 失败: {exc}")
            return 1
        added: list[str] = []
        for rule in rules:
            if rule not in seen:
                seen.add(rule)
                added.append(rule)
        sections.append((label, added))
        counts[label] = len(rules)
        print(f"[源] {label}: {len(rules)} 条，新增去重后 {len(added)} 条")

    merged = [r for _label, rules in sections for r in rules]
    if not merged:
        print("[错误] 合并结果为空，保留现有文件")
        return 1

    yaml_text, list_text = build_outputs(sections, counts)
    changed = []
    for path, text in ((OUT_YAML, yaml_text), (OUT_LIST, list_text)):
        old = path.read_text(encoding="utf-8") if path.exists() else None
        if old != text:
            path.write_text(text, encoding="utf-8", newline="\n")
            changed.append(path.relative_to(REPO).as_posix())
    print(f"[写入] 合并后共 {len(merged)} 条，变化文件: {changed or '无'}")

    if args.no_push or not changed:
        return 0

    git("add", "rule/AI.yaml", "rule/AI.list")
    msg = f"chore(ai): 更新合并 AI 规则（{len(merged)} 条）"
    git("-c", "user.name=Hasuki360", "-c", "user.email=hasuki360@gmail.com", "commit", "-q", "-m", msg)
    git("push", "--quiet", "origin", "main")
    print(f"[推送] {msg} -> {git('rev-parse', '--short', 'HEAD').strip()}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"[错误] {type(exc).__name__}: {exc}")
        raise SystemExit(1)
