#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从树莓派把项目源码拉到本机（Windows / Linux / macOS 通用）。

用法：
    python tools/pull_from_pi.py 192.168.1.23
    python tools/pull_from_pi.py 192.168.1.23 -u xhl -p 22 -d /home/xhl
    python tools/pull_from_pi.py 192.168.1.23 --only-source

拉完解压到 pulled/<host>/，再自己 diff / 覆盖仓库里的 zjat1.py。
"""
import argparse
import os
import subprocess
import sys
import tarfile

EXCLUDES = [
    "--exclude=.cache",
    "--exclude=__pycache__",
    "--exclude=venv",
    "--exclude=.venv",
    "--exclude=node_modules",
    "--exclude=*.log",
    "--exclude=*.tar.gz",
]
SOURCE_PATTERNS = ["*.py", "*.sh", "*.service", "*.json", "*.md", "*.txt"]


def run(cmd, **kw):
    return subprocess.run(cmd, **kw)


def main():
    ap = argparse.ArgumentParser(description="从树莓派拉取项目源码")
    ap.add_argument("target", help="树莓派的 IP 或域名，例如 192.168.1.23")
    ap.add_argument("-u", "--user", default="xhl", help="登录用户名（默认 xhl）")
    ap.add_argument("-p", "--port", type=int, default=22, help="SSH 端口（默认 22）")
    ap.add_argument("-d", "--remote-dir", default="/home/xhl", help="远程项目目录")
    ap.add_argument("-o", "--out", default="radar_pull.tar.gz", help="本地临时归档名")
    ap.add_argument("--only-source", action="store_true", help="只拉源码相关文件")
    ap.add_argument("--keep-archive", action="store_true", help="保留临时归档")
    args = ap.parse_args()

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    host_part = "".join(c if (c.isalnum() or c in ".-_") else "_" for c in args.target)
    dest = os.path.join(repo, "pulled", host_part)
    archive = os.path.join(repo, args.out)
    ssh_base = ["ssh", "-p", str(args.port), f"{args.user}@{args.target}"]

    # 1. 连通性
    print(f"[1/4] 测试 SSH 连通性 {args.user}@{args.target}:{args.port} ...")
    probe = run(ssh_base + ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "echo READY"],
                capture_output=True, text=True)
    if probe.returncode != 0 or "READY" not in (probe.stdout or ""):
        print("连不上。按顺序排：")
        print(f"  1) 树莓派在线吗：ping {args.target}")
        print("  2) 在同一个局域网吗？公网 IP 需要路由器端口映射，运营商多半封了 22")
        print("  3) 树莓派开了 ssh 吗：sudo systemctl enable --now ssh")
        print(f"  4) 配免密了吗：ssh-keygen -t ed25519 然后 ssh-copy-id {args.user}@{args.target}")
        print("原始输出：")
        print((probe.stdout or "") + (probe.stderr or ""))
        return 1

    # 2. 远程打包并回传（二进制直写文件，不经任何文本层）
    if args.only_source:
        patterns = " ".join(f"'{p}'" for p in SOURCE_PATTERNS)
        remote = (f"tar -czf - -C {args.remote_dir} {' '.join(EXCLUDES)} "
                  f"--wildcards {patterns} 2>/dev/null")
    else:
        remote = f"tar -czf - -C {args.remote_dir} {' '.join(EXCLUDES)} . 2>/dev/null"

    print(f"[2/4] 打包回传（远程 {args.remote_dir}）...")
    with open(archive, "wb") as fh:
        rc = run(ssh_base + [remote], stdout=fh, stderr=subprocess.PIPE).returncode
    if rc != 0 or not os.path.exists(archive) or os.path.getsize(archive) < 100:
        print("回传失败。先确认目录存在：")
        print(f"  ssh -p {args.port} {args.user}@{args.target} 'ls -la {args.remote_dir}'")
        return 1
    print(f"    已保存 {os.path.getsize(archive) / 1024:.1f} KB  {archive}")

    # 3. 解压
    print(f"[3/4] 解压到 {dest} ...")
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(dest)

    # 4. 清单
    print("[4/4] 完成，文件清单：")
    shown = 0
    for root, _dirs, files in os.walk(dest):
        for name in files:
            path = os.path.join(root, name)
            rel = os.path.relpath(path, dest)
            print(f"    {rel:<44} {os.path.getsize(path):>8} B")
            shown += 1
            if shown >= 40:
                break
        if shown >= 40:
            break

    if not args.keep_archive:
        os.remove(archive)

    local_main = os.path.join(repo, "zjat1.py")
    pulled_main = os.path.join(dest, "zjat1.py")
    print("\n下一步（把真机版本并回仓库）：")
    print(f'  git diff --no-index "{pulled_main}" "{local_main}"')
    print(f'  copy "{pulled_main}" "{local_main}"     # Linux/macOS 用 cp')
    print('  git add -A && git commit -m "sync: pull latest from pi"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
