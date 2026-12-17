#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apk_runtime_verify.py — APK 交付时的「真机交互验证」器。

流程（可用 --stage 控制）：
  1. static   : zip 完整性 + AndroidManifest 存在 + 签名块存在（纯离线，靠 aapt2）
  2. install  : 启动桌面的 ApkStart 运行器（把 apk 路径作为命令行参数传入，它会自动装机）
  3. interact : 通过 adb 做交互冒烟：启动首页 → 点击 → 返回 → 截图 → 抓 logcat 崩溃
  4. cleanup  : adb uninstall <package> 自动卸载测试包

默认 run = static + install + interact + cleanup（全跑）。
所有外部工具路径都能用 --xxx 或环境变量覆盖，缺省用环境变量 + PATH 探测
（APKSTART_EXE / APKSTART_DATA / ADB / ANDROID_SDK_ROOT），不绑定固定安装路径。

安全约束：
  - 只做只读 UI 交互 + 卸载自己刚装的包，绝不提交表单/写入用户数据。
  - 卸载严格按解析出的 package 名，且只在本脚本 install 成功时才做。

退出码：0 = 全部通过；1 = 有 FAIL；2 = 参数/环境错误。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

RESULTS: list[tuple[str, str, str]] = []


def add(level: str, check: str, detail: str = "") -> None:
    RESULTS.append((level, check, detail))
    mark = {"PASS": "[OK  ]", "FAIL": "[FAIL]", "WARN": "[WARN]"}.get(level, "[    ]")
    line = f"{mark} {check}"
    if detail:
        line += f"  —  {detail}"
    print(line)


# ---------- 工具定位 ----------
# 开源版不绑定任何个人路径。用环境变量或命令行参数覆盖：
#   APKSTART_EXE / APKSTART_DATA / ANDROID_SDK_ROOT（或 ANDROID_HOME）
# 找不到 ApkStart 时可用 --apkstart 指定任意能"带 apk 参数自动装机"的运行器。
import os as _os

DEFAULT_APKSTART_EXE = _os.environ.get("APKSTART_EXE", "")
DEFAULT_APKSTART_DATA = _os.environ.get("APKSTART_DATA", "")
DEFAULT_APKSTART_ARGS = (
    "--no-sandbox --in-process-gpu --disable-gpu "
    + (f"--user-data-dir={DEFAULT_APKSTART_DATA}" if DEFAULT_APKSTART_DATA else "")
).strip()
DEFAULT_SDK = _os.environ.get("ANDROID_SDK_ROOT") or _os.environ.get("ANDROID_HOME") or ""
DEFAULT_ADB_FALLBACKS = [
    _os.environ.get("ADB", ""),
    (str(Path(DEFAULT_APKSTART_DATA) / "runtime" / "platform-tools" / "adb.exe")
     if DEFAULT_APKSTART_DATA else ""),
    (str(Path(DEFAULT_SDK) / "platform-tools" / "adb.exe") if DEFAULT_SDK else ""),
]
DEFAULT_ADB_FALLBACKS = [p for p in DEFAULT_ADB_FALLBACKS if p]


def which(exe: str, extra_dirs: list[str] | None = None) -> str | None:
    found = shutil.which(exe)
    if found:
        return found
    for d in extra_dirs or []:
        if not d:
            continue
        candidate = os.path.join(d, exe if os.path.isabs(exe) is False else exe)
        if os.path.isfile(candidate):
            return candidate
    return None


def resolve_adb(explicit: str | None) -> str | None:
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    for c in DEFAULT_ADB_FALLBACKS:
        if os.path.isfile(c):
            return c
    return which("adb.exe") or which("adb")


def find_sdk_tool(name: str, sdk: str, build_tools: str | None) -> str | None:
    if build_tools:
        p = os.path.join(build_tools, name)
        if os.path.isfile(p):
            return p
    roots = [os.path.join(sdk, "build-tools")] if sdk and os.path.isdir(sdk) else []
    for root in roots:
        for ver in sorted(os.listdir(root), reverse=True):
            p = os.path.join(root, ver, name)
            if os.path.isfile(p):
                return p
    return None


# ---------- 进程工具 ----------
def run(cmd: list[str], timeout: float = 60, *, shell: bool = False, cwd: str | None = None):
    try:
        p = subprocess.run(
            cmd if not shell else " ".join(cmd),
            shell=shell,
            cwd=cwd,
            capture_output=True,
            timeout=timeout,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired as e:
        return -99, str(e.stdout or ""), str(e.stderr or "") + "\nTIMEOUT"
    except FileNotFoundError as e:
        return -2, "", str(e)


def adb(adb_exe: str, args: list[str], timeout: float = 60):
    return run([adb_exe] + args, timeout=timeout)


def wait_for_device(adb_exe: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        code, out, err = adb(adb_exe, ["devices"], timeout=10)
        lines = [l for l in out.splitlines() if l.strip() and not l.startswith("List")]
        for line in lines:
            if "\tdevice" in line:
                add("PASS", "adb 设备上线", line.strip())
                return True
            last = line.strip()
        time.sleep(2)
    add("FAIL", "adb 设备上线", f"等待 {timeout:.0f}s 仍无 device；最后状态={last or '(空)'}")
    return False


# ---------- 阶段 1：静态检查 ----------
def stage_static(apk: str, aapt2: str | None) -> str | None:
    """返回解析出的 package 名（尽力），失败返回 None。"""
    p = Path(apk)
    add("PASS", "APK 存在", f"{p} ({p.stat().st_size} 字节)")
    try:
        with zipfile.ZipFile(p) as z:
            bad = z.testzip()
            if bad:
                add("FAIL", "ZIP 完整性", f"损坏条目: {bad}")
                return None
            names = z.namelist()
            add("PASS", "ZIP 完整性")
            if "AndroidManifest.xml" not in names:
                add("FAIL", "AndroidManifest", "包内缺少 AndroidManifest.xml")
                return None
            add("PASS", "AndroidManifest", "存在")
            sigs = [n for n in names if n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC"))]
            if sigs:
                add("PASS", "签名块", ", ".join(sigs[:3]))
            else:
                add("WARN", "签名块", "未发现 META-INF/*.RSA|DSA|EC（可能是 v2 -only 签名）")
    except zipfile.BadZipFile as e:
        add("FAIL", "ZIP 完整性", str(e))
        return None

    package = None
    if aapt2 and os.path.isfile(aapt2):
        code, out, err = run([aapt2, "dump", "badging", apk], timeout=60)
        if code == 0:
            m = re.search(r"package:\s*name='([^']+)'", out)
            if m:
                package = m.group(1)
                add("PASS", "包名解析 (aapt2)", package)
            else:
                add("WARN", "包名解析 (aapt2)", "badging 输出无 package name")
        else:
            add("WARN", "包名解析 (aapt2)", (err or out).strip()[:200])
    else:
        add("WARN", "aapt2", "未找到，跳过静态包名解析")
    return package


# ---------- 阶段 2：启动 ApkStart ----------
def stage_install(apkstart: str, apkstart_args: str, apk: str, timeout: float) -> bool:
    if not os.path.isfile(apkstart):
        add("FAIL", "ApkStart 运行器", f"不存在: {apkstart}")
        return False
    args = apkstart_args.split() + [os.path.abspath(apk)]
    try:
        subprocess.Popen(
            [apkstart] + args,
            cwd=os.path.dirname(apkstart),
            env={**os.environ, "ELECTRON_RUN_AS_NODE": "", "ELECTRON_NO_ATTACH_CONSOLE": ""},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=0x00000008 | 0x00000200 if os.name == "nt" else 0,  # DETACHED_PROCESS | CREATE_NO_WINDOW
        )
        add("PASS", "ApkStart 启动", "已带 APK 参数启动运行器，等待其自动装机")
        return True
    except Exception as e:
        add("FAIL", "ApkStart 启动", str(e))
        return False


# ---------- 阶段 3：adb 交互冒烟 ----------
# 只认真正的崩溃/ANR 标志。
#
# 曾经这里裸写了 `AndroidRuntime`，结果每次交互点击都 FAIL：`adb shell input tap`
# 自己就是一个 Java 进程，logcat 里留下
#   D AndroidRuntime: Calling main entry com.android.commands.input.Input
#   D AndroidRuntime: Shutting down VM
# 被当成应用崩溃（实测应用侧 FATAL EXCEPTION / ANR in 计数恒为 0）。
# 因此这里必须锚定崩溃语义，而不是 tag 名。
CRASH_PATTERNS = re.compile(
    r"FATAL EXCEPTION"
    r"|ANR in "
    r"|Force finishing activity"
    r"|FATAL SIGNAL"
    r"|Process \S+ \(pid \d+\) has died",
    re.IGNORECASE,
)

# 这些进程是验证工具自己的手脚，它们打印的 AndroidRuntime 行不是应用崩溃。
TOOL_NOISE_PROCESSES = (
    "com.android.commands.input",
    "com.android.commands.uiautomator",
    "com.android.commands.am",
    "com.android.shell",
)


def _filter_tool_noise(text: str) -> str:
    """Drop logcat lines produced by the verification harness itself."""
    kept = []
    for line in (text or "").splitlines():
        if any(p in line for p in TOOL_NOISE_PROCESSES):
            continue
        kept.append(line)
    return "\n".join(kept)


def resolve_launcher(adb_exe: str, package: str) -> str | None:
    code, out, err = adb(adb_exe, ["shell", "cmd", "package", "resolve-activity", "--brief", package], timeout=30)
    text = (out or "").strip()
    if code == 0 and text and "not found" not in text.lower():
        # MIUI / HyperOS 会先打印一行 resolver 统计
        # （priority=0 preferredOrder=0 match=0x108000 ...），真正的组件在下一行。
        # 只认形如 pkg/Activity 的那一行，否则会把统计行当成组件名传给 am start。
        for line in text.splitlines():
            cand = line.strip()
            if not cand or " " in cand or "=" in cand:
                continue
            if re.match(r"^[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+$", cand):
                return cand
        add("WARN", "resolve-activity", f"无法解析 launcher: {text[:120]}")
        return None
    # 兜底：monkey 启动
    return None


def stage_interact(adb_exe: str, package: str | None, interact: bool, settle: float, shot: str | None) -> bool:
    if not package:
        # 兜底：找最近安装的第三方包（排除系统/ApkStart 自身）
        code, out, _ = adb(adb_exe, ["shell", "pm", "list", "packages", "-3"], timeout=30)
        pkgs = [l.replace("package:", "").strip() for l in out.splitlines() if l.startswith("package:")]
        pkgs = [p for p in pkgs if p and not p.startswith("com.android") and "apkstart" not in p.lower()]
        if len(pkgs) == 1:
            package = pkgs[0]
            add("WARN", "包名兜底", f"aapt2 未解析到包名，采用设备上唯一第三方包: {package}")
        else:
            add("FAIL", "交互测试", f"无法确定包名（候选 {len(pkgs)} 个），跳过交互。请用 --package 指定")
            return False

    add("PASS", "目标包名", package)
    launcher = resolve_launcher(adb_exe, package)
    code, out, err = adb(
        adb_exe,
        ["shell", "am", "start", "-n", launcher] if launcher else
        ["shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"],
        timeout=40,
    )
    if code != 0 or "Error" in out or "Error" in err:
        add("FAIL", "启动 Activity", (err or out).strip()[:200])
        return False
    add("PASS", "启动 Activity", launcher or "monkey launcher")
    time.sleep(settle)

    # 抓启动阶段 logcat（只要最近一段）
    code, logs, _ = adb(adb_exe, ["logcat", "-d", "-t", "300", "*:V"], timeout=30)
    crash = [l for l in _filter_tool_noise(logs).splitlines() if CRASH_PATTERNS.search(l)]
    if crash:
        add("FAIL", "崩溃日志", " | ".join(crash[-3:])[:400])
        return False
    add("PASS", "崩溃日志", "启动后未发现 FATAL/ANR 日志")

    if interact:
        # 交互冒烟：中点点击 → 返回 → 再点 → 回主页。失败只记 WARN（布局差异大）。
        code, out, _ = adb(adb_exe, ["shell", "wm", "size"], timeout=20)
        m = re.search(r"(\d+)x(\d+)", out or "")
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            cx, cy = w // 2, h // 2
            adb(adb_exe, ["shell", "input", "tap", str(cx), str(cy)], timeout=20)
            time.sleep(1)
            adb(adb_exe, ["shell", "input", "keyevent", "4"], timeout=20)  # BACK
            time.sleep(1)
            adb(adb_exe, ["shell", "input", "tap", str(cx), str(max(1, cy - 120))], timeout=20)
            time.sleep(1)
            add("PASS", "交互冒烟", f"点击({cx},{cy}) → 返回 → 点击({cx},{cy-120})")
        else:
            add("WARN", "交互冒烟", f"无法读取屏幕尺寸: {(out or '').strip()[:80]}")

        code, logs, _ = adb(adb_exe, ["logcat", "-d", "-t", "200", "*:V"], timeout=30)
        crash2 = [l for l in _filter_tool_noise(logs).splitlines() if CRASH_PATTERNS.search(l)]
        if crash2:
            add("FAIL", "交互后崩溃日志", " | ".join(crash2[-3:])[:400])
            return False
        add("PASS", "交互后崩溃日志", "交互后仍无 FATAL/ANR")

    if shot:
        out_path = Path(shot).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        remote = "/sdcard/_dsc_shot.png"
        adb(adb_exe, ["shell", "screencap", "-p", remote], timeout=30)
        code, _, err = adb(adb_exe, ["pull", remote, str(out_path)], timeout=60)
        adb(adb_exe, ["shell", "rm", remote], timeout=20)
        if code == 0 and out_path.is_file() and out_path.stat().st_size > 1000:
            add("PASS", "界面截图", f"{out_path} ({out_path.stat().st_size} 字节)")
        else:
            add("WARN", "界面截图", (err or "").strip()[:160] or "截图失败/过小")
    return True


# ---------- 阶段 4：自动卸载 ----------
def stage_cleanup(adb_exe: str, package: str | None, do_uninstall: bool) -> bool:
    if not do_uninstall:
        add("WARN", "自动卸载", "按 --no-uninstall 跳过")
        return True
    if not package:
        add("WARN", "自动卸载", "无包名，跳过")
        return False
    code, out, err = adb(adb_exe, ["uninstall", package], timeout=90)
    text = (out or err or "").strip()
    if code == 0 and "Success" in text:
        add("PASS", "自动卸载", f"{package} 已卸载")
        return True
    add("WARN", "自动卸载", f"卸载返回 {code}: {text[:160]}")
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="APK 交付交互验证（ApkStart + adb）")
    ap.add_argument("apk", help="APK 文件路径")
    ap.add_argument("--stage", default="all", choices=["all", "static", "install", "interact", "cleanup"])
    ap.add_argument("--apkstart", default=DEFAULT_APKSTART_EXE)
    ap.add_argument("--apkstart-args", default=DEFAULT_APKSTART_ARGS)
    ap.add_argument("--adb", default=None)
    ap.add_argument("--sdk", default=DEFAULT_SDK)
    ap.add_argument("--build-tools", default=None)
    ap.add_argument("--package", default=None, help="目标包名（静态解析失败时用）")
    ap.add_argument("--device-timeout", type=float, default=120)
    ap.add_argument("--settle", type=float, default=3.0)
    ap.add_argument("--no-interact", action="store_true", help="只启动不点击")
    ap.add_argument("--no-uninstall", action="store_true", help="验证后不卸载")
    ap.add_argument("--shot", default=None, help="截图输出路径")
    args = ap.parse_args()

    apk = os.path.abspath(args.apk)
    if not os.path.isfile(apk):
        print(f"ERROR: APK 不存在: {apk}")
        return 2

    aapt2 = find_sdk_tool("aapt2.exe", args.sdk, args.build_tools)
    adb_exe = resolve_adb(args.adb)
    if not adb_exe:
        add("WARN", "adb", "未找到 adb，交互阶段将跳过")

    stage = args.stage
    package = args.package
    ok = True

    if stage in ("all", "static"):
        package = stage_static(apk, aapt2) or package
        if stage == "static":
            return 1 if any(r[0] == "FAIL" for r in RESULTS) else 0

    if stage in ("all", "install", "interact", "cleanup"):
        if not adb_exe:
            add("FAIL", "adb", "交互/卸载阶段需要 adb")
            return 1
        if stage == "all" or stage == "install":
            if not stage_install(args.apkstart, args.apkstart_args, apk, args.device_timeout):
                return 1
            if not wait_for_device(adb_exe, args.device_timeout):
                return 1

        if stage in ("all", "interact"):
            if not stage_interact(adb_exe, package, not args.no_interact, args.settle, args.shot):
                ok = False

        if stage in ("all", "cleanup"):
            if not stage_cleanup(adb_exe, package, not args.no_uninstall):
                ok = False

    fails = [r for r in RESULTS if r[0] == "FAIL"]
    warns = [r for r in RESULTS if r[0] == "WARN"]
    print("-" * 60)
    print(f"合计: PASS {len([r for r in RESULTS if r[0]=='PASS'])} / WARN {len(warns)} / FAIL {len(fails)}")
    print("结论: " + ("FAIL——修掉再交付" if fails else "通过（WARN 需人工判断）"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
