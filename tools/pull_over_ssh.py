#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用密码登录树莓派，顺手装好本机公钥，然后把项目目录打包拉回本机。

第一次用密码：
    python tools/pull_over_ssh.py -H 192.168.10.13 -u xhl -w 你的密码

之后配好免密，就可以用 tools/pull_from_pi.py（纯 OpenSSH，不再需要密码）。
"""
import argparse
import os
import shutil
import sys

import paramiko

EXCLUDE = ("--exclude=.cache --exclude=__pycache__ --exclude=venv --exclude=.venv "
           "--exclude=node_modules --exclude=*.log --exclude=*.tar.gz")


def solve_password(host, user, password, keyfile):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(host, port=22, username=user, password=password,
                       timeout=12, banner_timeout=20, auth_timeout=20,
                       allow_agent=False, look_for_keys=False)
    except paramiko.AuthenticationException:
        print("认证失败：密码不对，或者用户名不是 %s" % user)
        return None
    except Exception as exc:
        print("连接失败：%s: %s" % (type(exc).__name__, exc))
        return None

    # 装公钥，后面就不用再输密码
    pub_path = os.path.expanduser(keyfile + ".pub")
    if os.path.exists(pub_path):
        pub = open(pub_path, encoding="utf-8").read().strip()
        cmd = ('mkdir -p ~/.ssh && chmod 700 ~/.ssh && '
               'touch ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && '
               'grep -qxF %r ~/.ssh/authorized_keys || echo %r >> ~/.ssh/authorized_keys'
               % (pub, pub))
        stdin, stdout, stderr = client.exec_command(cmd)
        rc = stdout.channel.recv_exit_status()
        print("[key] 公钥写入 %s" % ("成功" if rc == 0 else "失败"))
    return client


def shell(client, cmd, show=True):
    _in, out, err = client.exec_command(cmd)
    text = out.read().decode("utf-8", "replace")
    rc = out.channel.recv_exit_status()
    if show and text:
        print(text.rstrip())
    if rc != 0 and show:
        e = err.read().decode("utf-8", "replace").strip()
        if e:
            print("  [stderr] " + e)
    return rc, text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-H", "--host", required=True)
    ap.add_argument("-u", "--user", default="xhl")
    ap.add_argument("-w", "--password", required=True)
    ap.add_argument("-d", "--remote-dir", default="/home/xhl")
    ap.add_argument("-k", "--key", default=os.path.expanduser("~/.ssh/id_ed25519"))
    ap.add_argument("--out", default="radar_pull.tar.gz")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    client = solve_password(args.host, args.user, args.password, args.key)
    if client is None:
        return 2

    print("=== 远程环境 ===")
    shell(client, "whoami; hostname; uname -srm; cat /etc/os-release | head -2")

    print("\n=== %s 目录 ===" % args.remote_dir)
    shell(client, "ls -la %s" % args.remote_dir)

    print("\n=== 找源码 ===")
    shell(client, "find %s -maxdepth 2 -name '*.py' -printf '%%TY-%%Tm-%%Td %%TR  %%8s  %%p\\n' 2>/dev/null | sort" % args.remote_dir)

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    archive = os.path.join(repo, args.out)

    print("\n=== 打包回传 ===")
    chan = client.get_transport().open_session()
    chan.exec_command("tar -czf - -C %s %s . 2>/dev/null" % (args.remote_dir, EXCLUDE))
    with open(archive, "wb") as fh:
        shutil.copyfileobj(chan.makefile("rb"), fh)
    size = os.path.getsize(archive)
    print("    %s  %.1f KB" % (archive, size / 1024))

    if size < 200:
        print("    归档太小，远程目录可能不存在")
        client.close()
        return 1

    dest = os.path.join(repo, "pulled", args.host)
    print("\n=== 解压到 %s ===" % dest)
    import tarfile
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(dest)
    for root, _dirs, files in os.walk(dest):
        for name in sorted(files):
            p = os.path.join(root, name)
            rel = os.path.relpath(p, dest)
            if rel.count(os.sep) <= 1:
                print("    %-46s %8d B" % (rel, os.path.getsize(p)))

    if not args.keep:
        os.remove(archive)
    client.close()

    local_main = os.path.join(repo, "zjat1.py")
    pulled_main = os.path.join(dest, "zjat1.py")
    if os.path.exists(pulled_main):
        print("\n=== 与仓库版本的大小对比 ===")
        print("    真机 zjat1.py  %d B / %d 行" % (os.path.getsize(pulled_main),
                                                   sum(1 for _ in open(pulled_main, encoding="utf-8", errors="replace"))))
        if os.path.exists(local_main):
            print("    仓库 zjat1.py  %d B / %d 行" % (os.path.getsize(local_main),
                                                       sum(1 for _ in open(local_main, encoding="utf-8", errors="replace"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
