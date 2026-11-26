#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SUSFS SELinux access seqno 修复

背景
----
SUSFS 的隐藏 SELinux access 路径使用自己的 susfs_security_compute_av_user()
(见 handle_sel_write_access -> susfs_sel_write_access)。该函数内部调用
avd_init(policy, avd) 时会把 avd->seqno 设为 policy->latest_granting，
从而向 /selinux/access 暴露真实的策略代数 —— 这在原生 Android 上恒为 1
(策略只加载一次)，被人为篡改后(任何 KSU/SUSFS 注入新的 SEPolicy 规则都会
让 latest_granting 递增)就会变成 >1，构成一个可直接读取的 SEL 检测点。

修法
----
在 avd_init() 之后固定 avd->seqno = 1，只改 SUSFS 隐藏查询的响应值，
不改内核本身的 avd_init()/真实策略计算，语义零副作用。

参考实现
--------
LingLuo17/OnePlus_KernelSU_SUSFS commit d1160776
"fix(susfs): stabilize SELinux access sequence"

用法
----
    python3 susfs_seqno_fix.py <file1> [<file2> ...]
在给定的内核源码文件里查找 susfs_security_compute_av_user() 并就地修复；
没找到（该文件不承载该函数）则静默跳过。幂等：已修过则无操作。
任何"找到了函数但结构不符合预期"的情况都返回非零，避免静默失败。
"""
import re
import sys

HELPER = "void susfs_security_compute_av_user("
NEEDLE = "\tavd_init(policy, avd);"
MARK = "avd->seqno = 1;"


def fix_file(path: str) -> int:
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            text = f.read()
    except FileNotFoundError:
        print(f"{path}: 文件不存在，跳过")
        return 0

    match = re.search(re.escape(HELPER), text)
    if not match:
        print(f"{path}: 未找到 susfs_security_compute_av_user()，跳过")
        return 0

    end = text.find("\n}\n", match.start())
    if end < 0:
        print(f"::error::{path}: susfs_security_compute_av_user() 函数体不完整", file=sys.stderr)
        return 1

    body = text[match.start():end]

    if MARK in body:
        print(f"{path}: 已修复过（seqno 已固定），跳过")
        return 0

    count = body.count(NEEDLE)
    if count != 1:
        print(
            f"::error::{path}: avd_init() 调用次数异常 (期望 1, 实际 {count})，拒绝盲改",
            file=sys.stderr,
        )
        return 1

    body = body.replace(NEEDLE, NEEDLE + "\n" + MARK, 1)
    text = text[:match.start()] + body + text[end:]

    with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)

    print(f"{path}: SUSFS access 查询现在报告 SELinux 序号 1")
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print("::error::用法: susfs_seqno_fix.py <file> [...]", file=sys.stderr)
        return 2

    rc = 0
    for path in sys.argv[1:]:
        r = fix_file(path)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    sys.exit(main())
