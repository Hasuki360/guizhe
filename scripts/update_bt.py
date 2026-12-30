#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从多个公开 tracker 订阅源生成 BitComet tracker 列表与 Clash BT 规则。

流程:
1. 拉取 XIU2 all / ngosang all / NewTrackon live，合并去重
2. 本机实测存活: HTTP(S) 发 announce 请求、UDP 发 connect 请求（ws/wss 无法测，原样保留）
3. 写入:
     trackers/best.txt           存活 tracker 列表（BitComet 订阅地址）
     rule/BT.yaml / rule/BT.list Clash 规则：自动生成块 + 手工补充块
4. 有变化时 git commit + push（--no-push 只写文件不提交）

手工补充块放在两个标记之间，脚本原样保留；首次创建时写入默认私有/PT tracker 列表。
"""
from __future__ import annotations

import argparse
import ipaddress
import random
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BitComet/2.10"}
SOURCES = [
    ("XIU2 all", "https://cf.trackerslist.com/all.txt"),
    ("ngosang all", "https://raw.githubusercontent.com/ngosang/trackerslist/master/trackers_all.txt"),
    ("NewTrackon live", "https://newtrackon.com/api/live"),
]
TRACKERS_TXT = REPO / "trackers/best.txt"
RULE_YAML = REPO / "rule/BT.yaml"
RULE_LIST = REPO / "rule/BT.list"

YAML_START = "  # >>> tracker 自动生成（scripts/update_bt.py，勿手改）>>>"
YAML_END = "  # <<< tracker 自动生成 <<<"
YAML_MANUAL_START = "  # >>> 手工补充（私有/PT tracker，自动更新保留）>>>"
YAML_MANUAL_END = "  # <<< 手工补充 <<<"
LIST_START = "# >>> tracker 自动生成（scripts/update_bt.py，勿手改）>>>"
LIST_END = "# <<< tracker 自动生成 <<<"
LIST_MANUAL_START = "# >>> 手工补充（私有/PT tracker，自动更新保留）>>>"
LIST_MANUAL_END = "# <<< 手工补充 <<<"

# 首次生成时的默认手工补充规则（之后以文件里手工段为准，脚本不覆盖）
DEFAULT_MANUAL = [
    "DOMAIN-SUFFIX,abiir.top",
    "DOMAIN-SUFFIX,burnabyhighstar.com",
    "DOMAIN,tracker1.520.jp",
    "DOMAIN-SUFFIX,wareztorrent.com",
    "DOMAIN-SUFFIX,masters-tb.com",
    "DOMAIN-SUFFIX,anifilm.tv",
    "DOMAIN-SUFFIX,siambit.com",
    "DOMAIN-SUFFIX,letpo.com",
    "DOMAIN-SUFFIX,ready4.icu",
    "DOMAIN-SUFFIX,mixfiend.com",
    "DOMAIN-SUFFIX,big-boss-tracker.net",
    "DOMAIN-SUFFIX,bithq.org",
    "DOMAIN-SUFFIX,kinorun.com",
    "DOMAIN-SUFFIX,mediaclub.tv",
    "DOMAIN-SUFFIX,endpot.com",
    "DOMAIN,torrent-tracker.hama3.net",
    "DOMAIN-SUFFIX,acgnxtracker.com",
    "DOMAIN-SUFFIX,milliontorrent.pl",
    "DOMAIN-SUFFIX,liberbear.com",
    "DOMAIN-SUFFIX,proaudiotorrents.org",
    "DOMAIN-SUFFIX,datascene.net",
    "DOMAIN,tracker1.bt.moack.co.kr",
    "DOMAIN,vps02.net.orel.ru",
    "DOMAIN-SUFFIX,baibako.tv",
    "DOMAIN-SUFFIX,torrentzilla.org",
    "DOMAIN-SUFFIX,bt-club.ws",
    "DOMAIN,opentracker.i2p.rocks",
    "DOMAIN-SUFFIX,kamept.com",
    "DOMAIN-SUFFIX,mikanime.tv",
    "IP-CIDR,163.172.29.130/32,no-resolve",
    "IP-CIDR,95.107.48.115/32,no-resolve",
    "IP-CIDR,156.234.201.18/32,no-resolve",
    "IP-CIDR,45.154.253.6/32,no-resolve",
]

VALID_SCHEMES = {"http", "https", "udp", "ws", "wss"}


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8-sig", "replace")


def parse_urls(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            u = urllib.parse.urlsplit(line)
        except ValueError:
            continue
        if u.scheme.lower() in VALID_SCHEMES and u.hostname:
            out.append(line)
    return out


def rand_bytes(n: int) -> bytes:
    return bytes(random.getrandbits(8) for _ in range(n))


def test_one(url: str) -> dict:
    u = urllib.parse.urlsplit(url)
    scheme = u.scheme.lower()
    host = u.hostname
    t0 = time.time()
    if scheme in ("http", "https"):
        port = u.port or (443 if scheme == "https" else 80)
        try:
            ih = urllib.parse.quote_from_bytes(rand_bytes(20))
            pid = urllib.parse.quote_from_bytes(rand_bytes(20))
            q = f"info_hash={ih}&peer_id={pid}&port=6881&uploaded=0&downloaded=0&left=0&compact=1&event=started"
            target = f"{scheme}://{host}:{port}{u.path or '/announce'}?{q}"
            req = urllib.request.Request(target, headers=UA)
            with urllib.request.urlopen(req, timeout=10) as r:
                body = r.read(200)
                return {"url": url, "scheme": scheme, "ok": r.status == 200 and body[:1] == b"d",
                        "ms": int((time.time() - t0) * 1000)}
        except urllib.error.HTTPError as e:
            return {"url": url, "scheme": scheme, "ok": False, "status": e.code,
                    "ms": int((time.time() - t0) * 1000)}
        except Exception as e:  # noqa: BLE001
            return {"url": url, "scheme": scheme, "ok": False, "err": repr(e)[:80],
                    "ms": int((time.time() - t0) * 1000)}
    if scheme == "udp":
        port = u.port or 6969
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
        except Exception as e:  # noqa: BLE001
            return {"url": url, "scheme": "udp", "ok": False, "err": "dns:" + repr(e)[:60],
                    "ms": int((time.time() - t0) * 1000)}
        seen = set()
        for fam, _st, _pr, _cn, sa in infos:
            key = (fam, sa[0])
            if key in seen:
                continue
            seen.add(key)
            s = None
            try:
                s = socket.socket(fam, socket.SOCK_DGRAM)
                s.settimeout(5)
                txid = random.getrandbits(32)
                s.sendto(struct.pack(">QII", 0x41727101980, 0, txid), sa)
                data, _ = s.recvfrom(512)
                if (len(data) >= 16 and struct.unpack(">I", data[0:4])[0] == 0
                        and struct.unpack(">I", data[4:8])[0] == txid):
                    return {"url": url, "scheme": "udp", "ok": True, "ms": int((time.time() - t0) * 1000)}
            except Exception:  # noqa: BLE001
                pass
            finally:
                if s is not None:
                    s.close()
        return {"url": url, "scheme": "udp", "ok": False, "ms": int((time.time() - t0) * 1000)}
    # ws/wss 不做存活测试，原样保留
    return {"url": url, "scheme": scheme, "ok": True, "untested": True, "ms": 0}


def rule_for_url(url: str) -> str | None:
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").strip().lower()
    if not host:
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return f"DOMAIN,{host}"
    if ip.version == 4:
        return f"IP-CIDR,{ip}/32,no-resolve"
    return f"IP-CIDR6,{ip}/128,no-resolve"


def read_manual(existing_text: str, start: str, end: str) -> list[str] | None:
    if start not in existing_text or end not in existing_text:
        return None
    block = existing_text.split(start, 1)[1].split(end, 1)[0]
    out = []
    for line in block.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("- "):
            s = s[2:].strip()
        if s:
            out.append(s)
    return out


def yaml_block(rules: list[str]) -> str:
    return "\n".join(f"  - {r}" for r in rules)


def list_block(rules: list[str]) -> str:
    return "\n".join(rules)


def build_yaml(auto_rules: list[str], manual_rules: list[str]) -> str:
    return (
        "payload:\n"
        f"{YAML_START}\n{yaml_block(auto_rules)}\n{YAML_END}\n\n"
        f"{YAML_MANUAL_START}\n{yaml_block(manual_rules)}\n{YAML_MANUAL_END}\n"
    )


def build_list(auto_rules: list[str], manual_rules: list[str]) -> str:
    return (
        f"{LIST_START}\n{list_block(auto_rules)}\n{LIST_END}\n\n"
        f"{LIST_MANUAL_START}\n{list_block(manual_rules)}\n{LIST_MANUAL_END}\n"
    )


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true", help="只写文件，不 commit/push")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    # 干净时才自动 pull；有本地改动时跳过，避免 rebase 冲突
    status = git("status", "--porcelain")
    if not status.strip():
        try:
            git("pull", "--rebase", "--quiet", "origin", "main")
        except Exception as e:  # noqa: BLE001
            print(f"[warn] git pull 失败，继续用当前工作树: {e}")

    merged: dict[str, str] = {}
    for label, url in SOURCES:
        try:
            text = fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] 拉取失败 {label}: {e}")
            continue
        urls = parse_urls(text)
        print(f"[源] {label}: {len(urls)} 条")
        for u in urls:
            merged.setdefault(u, label)

    if not merged:
        print("[错误] 所有 tracker 源均拉取失败，保留现有文件")
        return 1

    all_urls = sorted(merged)
    print(f"[合并] 去重后 {len(all_urls)} 条，开始实测存活（{args.workers} 线程）...")
    results = {}
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(test_one, u): u for u in all_urls}
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            results[r["url"]] = r
            if i % 20 == 0 or i == len(all_urls):
                print(f"  进度 {i}/{len(all_urls)}")

    alive = [u for u in all_urls if results.get(u, {}).get("ok")]
    by_scheme = {}
    for u in alive:
        s = urllib.parse.urlsplit(u).scheme.lower()
        by_scheme[s] = by_scheme.get(s, 0) + 1
    print(f"[存活] {len(alive)}/{len(all_urls)} 条: {by_scheme}")
    if not alive:
        print("[错误] 存活结果为 0，保留现有文件")
        return 1

    auto_rules = sorted({r for u in alive if (r := rule_for_url(u))})

    old_yaml = RULE_YAML.read_text(encoding="utf-8") if RULE_YAML.exists() else ""
    old_list = RULE_LIST.read_text(encoding="utf-8") if RULE_LIST.exists() else ""
    manual = read_manual(old_yaml, YAML_MANUAL_START, YAML_MANUAL_END)
    if manual is None:
        manual = read_manual(old_list, LIST_MANUAL_START, LIST_MANUAL_END)
    if manual is None:
        manual = list(DEFAULT_MANUAL)
    auto_set = set(auto_rules)
    manual = [r for r in manual if r not in auto_set]

    new_yaml = build_yaml(auto_rules, manual)
    new_list = build_list(auto_rules, manual)
    new_txt = "\n".join(alive) + "\n"

    TRACKERS_TXT.parent.mkdir(parents=True, exist_ok=True)
    changed = []
    for path, new in ((TRACKERS_TXT, new_txt), (RULE_YAML, new_yaml), (RULE_LIST, new_list)):
        old = path.read_text(encoding="utf-8") if path.exists() else None
        if old != new:
            path.write_text(new, encoding="utf-8", newline="\n")
            changed.append(path.relative_to(REPO).as_posix())
    print(f"[写入] 自动规则 {len(auto_rules)} 条，手工补充 {len(manual)} 条，变化文件: {changed or '无'}")

    if args.no_push or not changed:
        return 0

    git("add", "trackers/best.txt", "rule/BT.yaml", "rule/BT.list")
    msg = f"chore(bt): 更新 tracker 列表与 BT 规则（{len(alive)} 条存活 / {len(auto_rules)} 条规则）"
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
