#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""delivery-self-check / verify.py — 交付前机械验证器。

用法：
  python verify.py <产物路径...> [--pass 1|2] [--run "cmd"] [--baseline PATH]
                   [--strict] [--max-files N] [--quiet]

退出码：0 = 全 PASS（允许 WARN）；1 = 有 FAIL；2 = 参数/环境错误。

设计原则：不信任产出者。只做「能被机器判定」的检查，判不了的交给语义自审。
依赖：只用标准库；有 PIL / node 时自动增强（没有不报错，只记 SKIP）。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# Windows 管道默认用 ANSI 代码页，中文会变乱码；强制 UTF-8 输出。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# ---------- 结果收集 ----------
RESULTS: list[tuple[str, str, str, str]] = []  # (level, path, check, detail)
MAX_DETAIL = 400


def add(level: str, path: str, check: str, detail: str = "") -> None:
    RESULTS.append((level, str(path), check, detail[:MAX_DETAIL]))


# ---------- 外部工具探测 ----------
def find_node() -> str | None:
    # 通用探测：显式环境变量 > PATH。开源包不绑定任何个人或工具安装路径。
    cands = [
        os.environ.get("DSC_NODE"),
        os.environ.get("NODE"),
    ]
    for c in cands:
        if c and Path(c).is_file():
            return c
    return shutil.which("node") or shutil.which("node.exe")


NODE = find_node()

try:
    from PIL import Image  # type: ignore

    HAVE_PIL = True
except Exception:
    HAVE_PIL = False


# ---------- 通用小工具 ----------
# 只保留明确的标记语法。裸词"占位符"曾在正常中文注释里误报
# （如皮肤 CSS 的 /* 占位符那一支… */），故移出裸词匹配。
PLACEHOLDER_MARKS = ("TODO", "FIXME", "Lorem ipsum", "[占位]", "XXX_PLACEHOLDER")


def sha256_of(p: Path, limit: int = 32 << 20) -> str:
    h = hashlib.sha256()
    read = 0
    with p.open("rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
            read += len(b)
            if read >= limit:
                break
    return h.hexdigest()


def read_text(p: Path) -> str | None:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


BALANCE_PAIRS = {"(": ")", "[": "]", "{": "}"}


def strip_strings(code: str, kind: str = "") -> str:
    """粗略去掉字符串与注释，避免把字符串里的括号算进配平。

    注释语法必须按文件类型区分，否则会把合法内容吃掉、造成假 FAIL：
      - YAML/JSON/lockfile：'#' 才是注释；'//' 是 URL/base64 的普通字符
        （pnpm lockfile 的 sha512-...//... integrity 就含 '//'）。
      - CSS：'#' 是 ID 选择器（如 `#app {}`），只有 /* */ 是注释。
      - JS/TS/PY：'#'(py) 或 '//'(js) 才是行注释。
    """
    hash_comment = kind in ("YAML", "JSON", "PY", "JS", "PS1", "PSM1", "PSD1")
    slash_comment = kind in ("JS", "CSS", "PY")
    is_ps = kind in ("PS1", "PSM1", "PSD1")
    # PowerShell 的反引号 ` 是转义符（"`" 转义双引号、"``" 转义反引号），
    # 与 JS 模板字符串里 ` 当引号完全不同；单独处理，互不干扰。
    # 注意：该转义只在 PS 双引号/裸 token 生效，PS 单引号字符串里反引号是
    # 字面量（见下方 is_ps and state == "'" 分支），别把 escape 套过去。
    escape = "`" if is_ps else "\\"
    out = []
    i, n = 0, len(code)
    state = None  # None | "'" | '"' | "`" | "/*" | "//" | "#" | '@"' | "@'"
    while i < n:
        c = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if state is None:
            # PowerShell here-string：@\n 必须用换行结尾，终止标记独占行首 "@ / '@
            if is_ps and c == "@" and nxt in ("'", '"'):
                rest = code[i + 2:]
                if "\n" in rest:
                    marker = nxt
                    close = ("\n" + marker + "@")
                    end = code.find(close, i + 2)
                    if end != -1:
                        i = end + len(close) - 1  # 跳过整段字面量内容
                        out.append("\n")
                        i += 1
                        continue
            if c in "\"'`":
                state = c
            elif c == "/" and nxt == "*":
                state = "/*"
                i += 1
            elif c == "/" and nxt == "/" and slash_comment:
                state = "//"
                i += 1
            elif c == "#" and hash_comment:
                state = "#"
            else:
                out.append(c)
        else:
            if state in "\"'`":
                if is_ps and state == "'":
                    # PS 单引号字符串：反引号是字面量，只有 '' 才表示一个字面 '
                    if c == "'" and nxt == "'":
                        i += 1
                    elif c == "'":
                        state = None
                elif c == escape:
                    i += 1  # 吃掉转义符后的下一个字符（含换行续行）
                elif c == state:
                    state = None
            elif state == "/*":
                if c == "*" and nxt == "/":
                    state = None
                    i += 1
            elif state in ("//", "#"):
                if c == "\n":
                    state = None
                    out.append("\n")
        i += 1
    return "".join(out)


def check_balance(path: Path, text: str, kind: str) -> None:
    code = strip_strings(text, kind)

    # YAML 块标量（key: | 或 key: >）之后的缩进行是纯文本，里面的括号/引号
    # 不参与 YAML 结构配平。release.yml 里嵌的 shell 代码就属于这种情况。
    if kind == "YAML":
        kept = []
        block_indent = None
        for ln in code.splitlines(keepends=True):
            stripped = ln.lstrip(" ")
            indent = len(ln) - len(stripped)
            if block_indent is not None:
                if stripped.strip() == "" or indent > block_indent:
                    kept.append("\n" if ln.endswith("\n") else "")
                    continue
                block_indent = None
            if stripped.startswith("|") or stripped.startswith(">"):
                # 形如 "run: |" / "script: >-"
                block_indent = indent
                kept.append("\n" if ln.endswith("\n") else "")
                continue
            kept.append(ln)
        code = "".join(kept)

    # shell 的 case 标签以 ')' 结尾（如 "*beta*|*alpha*) ..."），它不是括号配对；
    # 若在栈空时遇到 ')'，且该行是 case 分支标签，就跳过它，不报"多出 )。
    skip_case_close = kind in ("SH", "BASH")
    stack = []
    line = 1
    line_has_case_close = False
    # 预先标出每一行是否为 case 分支标签行（去掉前导空白后含 ') ' 或 ')' 结尾）
    lines_arr = code.split("\n")
    case_close_lines = set()
    if skip_case_close:
        for idx, ln in enumerate(lines_arr, 1):
            s = ln.strip()
            # case 模式：以 ')' 结束模式部分，或 '...) ' 后跟命令
            if re.search(r"\)\s*(#.*)?$", s) and ("|" in s or s.endswith(")")):
                # 排除函数定义 f() 与算术 $(...) / $(( )) 场景
                if not re.search(r"\$\(?\(|\w+\(\)\s*\{", s):
                    case_close_lines.add(idx)

    # 括号配平只是「粗略启发式」：shell case 的 ')'、PowerShell 的 $()/ @{},
    # YAML 块标量里的代码片段、第三方源码的 DSL 都会误报。按本工具设计原则
    # （只把能确定判定的记为 FAIL），配平失败降级为 WARN，留给语义自审。
    def _bal_fail(detail: str) -> None:
        add("WARN", path, f"{kind} 配平(启发式)", detail)

    for ch in code:
        if ch == "\n":
            line += 1
        elif ch in BALANCE_PAIRS:
            stack.append((ch, line))
        elif ch in BALANCE_PAIRS.values():
            if ch == ")" and line in case_close_lines and not stack:
                continue
            if not stack:
                _bal_fail(f"第 {line} 行多出 '{ch}'")
                return
            open_ch, open_line = stack.pop()
            if BALANCE_PAIRS[open_ch] != ch:
                _bal_fail(f"第 {open_line} 行 '{open_ch}' 与第 {line} 行 '{ch}' 不匹配")
                return
    if stack:
        open_ch, open_line = stack[-1]
        _bal_fail(f"第 {open_line} 行 '{open_ch}' 未闭合（共 {len(stack)} 处未闭合）")
        return
    add("PASS", path, f"{kind} 配平")


# ---------- 分类型检查 ----------
def chk_json(path: Path, text: str) -> None:
    try:
        json.loads(text)
    except json.JSONDecodeError as e:
        add("FAIL", path, "JSON 解析", f"{e.msg} @ line {e.lineno} col {e.colno}")
        return
    add("PASS", path, "JSON 解析")


def chk_python(path: Path, text: str) -> None:
    try:
        ast.parse(text, filename=str(path))
    except SyntaxError as e:
        add("FAIL", path, "Python 语法", f"{e.msg} @ line {e.lineno}")
        return
    add("PASS", path, "Python 语法")


def chk_js(path: Path, text: str) -> None:
    if not NODE:
        add("SKIP", path, "JS 语法", "找不到 node，仅做配平")
        check_balance(path, text, "JS")
        return
    try:
        r = subprocess.run(
            [NODE, "--check", str(path)], capture_output=True, text=True, timeout=60
        )
    except Exception as e:  # noqa: BLE001
        add("WARN", path, "JS 语法", f"node --check 调用失败: {e}")
        check_balance(path, text, "JS")
        return
    if r.returncode != 0:
        lines = [x.strip() for x in (r.stderr or r.stdout).strip().splitlines() if x.strip()]
        # node 输出顺序：源码位置 → SyntaxError: 说明 → 堆栈 → "Node.js vX"。
        # 取第一条含 Error 的行；都没有才退回最后一条。
        msg = next((x for x in lines if "Error" in x), lines[-1] if lines else f"exit {r.returncode}")
        add("FAIL", path, "JS 语法", msg)
        return
    add("PASS", path, "JS 语法")


def chk_yaml(path: Path, text: str) -> None:
    """无 PyYAML 时的保守检查：tab 缩进、行内冒号、引号/括号配平。"""
    problems = []
    for i, ln in enumerate(text.splitlines(), 1):
        if "\t" in ln[: len(ln) - len(ln.lstrip())]:
            problems.append(f"第 {i} 行用 tab 缩进")
            break
        # 英文缩写里的撇号（user's / don't / it's）不是 YAML 引号，先剔除再数。
        clean = re.sub(r"\b\w+'\w+", "", ln)
        if clean.count('"') % 2 or clean.count("'") % 2:
            if not ln.lstrip().startswith("#"):
                problems.append(f"第 {i} 行引号不成对")
                break
    if problems:
        # 引号/缩进是启发式：密钥值、base64、中文注释都会误报，降级为 WARN。
        add("WARN", path, "YAML 结构(启发式)", problems[0])
        return
    check_balance(path, text, "YAML")
    try:
        import yaml  # type: ignore

        # DSH agent-preset 用 `!!js <expr>` 表达条件 disabled（如 !!js process.platform === 'win32'）。
        # 标准 SafeLoader 不认识该标签；局部注册构造器把它当普通字符串，避免误报解析失败。
        class _DshSafeLoader(yaml.SafeLoader):
            pass

        _DshSafeLoader.add_constructor(
            "tag:yaml.org,2002:js",
            lambda loader, node: loader.construct_scalar(node),
        )
        yaml.load(text, Loader=_DshSafeLoader)
        add("PASS", path, "YAML 解析")
    except ImportError:
        add("PASS", path, "YAML 结构", "无 PyYAML，已做缩进/引号/配平检查")
    except Exception as e:  # noqa: BLE001
        add("FAIL", path, "YAML 解析", str(e).splitlines()[0])


def chk_frontmatter(path: Path, text: str) -> None:
    if not text.startswith("---"):
        add("WARN", path, "frontmatter", "技能/文档无 frontmatter")
        return
    parts = text.split("---", 2)
    if len(parts) < 3:
        add("FAIL", path, "frontmatter", "只有开头 --- 没有结束 ---")
        return
    body = parts[1]
    keys = {}
    for ln in body.splitlines():
        if not ln.strip() or ln.startswith(" ") or ":" not in ln:
            continue
        k, v = ln.split(":", 1)
        keys[k.strip()] = v.strip()
    missing = [k for k in ("name", "description") if not keys.get(k)]
    if missing:
        add("FAIL", path, "frontmatter", f"缺少必需键: {', '.join(missing)}")
        return
    if path.name == "SKILL.md":
        dirname = path.parent.name
        # 发布包目录常带后缀（delivery-self-check-oss / -release / -src），
        # 技能 name 必须保持规范名，比较时剥离这些后缀再比。
        import re as _re
        base_dir = _re.sub(r"-(oss|release|src|dist|pub)$", "", dirname)
        if keys["name"] != base_dir:
            add("WARN", path, "frontmatter", f"name={keys['name']} 与目录名 {dirname} 不一致")
    if len(keys["description"]) < 20:
        add("WARN", path, "frontmatter", "description 太短，触发词不足")
        return
    add("PASS", path, "frontmatter")


def chk_zip(path: Path, _text: str | None) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad:
                add("FAIL", path, "ZIP 完整性", f"损坏成员: {bad}")
                return
            names = set(z.namelist())
    except Exception as e:  # noqa: BLE001
        add("FAIL", path, "ZIP 完整性", str(e).splitlines()[0])
        return
    if path.suffix.lower() in (".docx", ".xlsx", ".pptx"):
        need = ["[Content_Types].xml"]
        main = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}[
            path.suffix.lower()
        ]
        miss = [n for n in need + [main] if n not in names]
        if miss:
            add("FAIL", path, "Office 结构", f"缺少部件: {', '.join(miss)}")
            return
    add("PASS", path, "ZIP 完整性", f"{len(names)} 个成员")


def chk_apk(path: Path, _text: str | None) -> None:
    """APK 专项静态检查：清单、签名、DEX、资源表。真机交互另见 apk_runtime_verify.py。"""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
    except Exception as e:  # noqa: BLE001
        add("FAIL", path, "APK 结构", str(e).splitlines()[0])
        return
    if "AndroidManifest.xml" not in names:
        add("FAIL", path, "APK 清单", "缺少 AndroidManifest.xml（可能是 apks/xapk 拆分包）")
        return
    add("PASS", path, "APK 清单", "AndroidManifest.xml 存在")
    sigs = [n for n in names if n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC"))]
    if sigs:
        add("PASS", path, "APK 签名", ", ".join(sorted(sigs)[:3]))
    else:
        add("WARN", path, "APK 签名", "未发现 v1 签名块 META-INF/*.RSA|DSA|EC（可能仅 v2 签名）")
    dex = [n for n in names if n == "classes.dex" or (n.startswith("classes") and n.endswith(".dex"))]
    if dex:
        add("PASS", path, "APK DEX", f"{len(dex)} 个: {', '.join(sorted(dex)[:4])}")
    else:
        add("FAIL", path, "APK DEX", "没有任何 classes*.dex")
    if "resources.arsc" in names:
        add("PASS", path, "APK 资源表", "resources.arsc 存在")
    else:
        add("WARN", path, "APK 资源表", "无 resources.arsc（纯代码 APK，可能正常）")


def chk_image(path: Path, _text: str | None) -> None:
    if not HAVE_PIL:
        add("SKIP", path, "图片可解码", "无 PIL")
        return
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
    except Exception as e:  # noqa: BLE001
        add("FAIL", path, "图片可解码", str(e).splitlines()[0])
        return
    if w < 2 or h < 2:
        add("FAIL", path, "图片可解码", f"尺寸异常 {w}x{h}")
        return
    add("PASS", path, "图片可解码", f"{w}x{h}")


def chk_pdf(path: Path, _text: str | None) -> None:
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF"):
        add("FAIL", path, "PDF 结构", "缺 %PDF 头")
        return
    if b"%%EOF" not in raw[-2048:]:
        add("WARN", path, "PDF 结构", "尾部无 %%EOF，可能被截断")
        return
    add("PASS", path, "PDF 结构")


def chk_csv(path: Path, text: str) -> None:
    import csv
    import io

    rows = list(csv.reader(io.StringIO(text)))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        add("FAIL", path, "CSV 内容", "文件为空表")
        return
    width = len(rows[0])
    bad = [i for i, r in enumerate(rows, 1) if len(r) != width]
    if bad:
        add("FAIL", path, "CSV 列数", f"第 {bad[0]} 行有 {len(rows[bad[0] - 1])} 列，表头 {width} 列")
        return
    add("PASS", path, "CSV 列数", f"{len(rows)} 行 x {width} 列")


def chk_text_common(path: Path, text: str) -> None:
    if not text.strip():
        add("FAIL", path, "非空", "内容为空或只有空白")
        return
    add("PASS", path, "非空", f"{len(text)} 字符")
    # 本技能自身的文档/脚本会把标记词当例子写出来，不能自证其罪。
    # 识别 delivery-self-check 及其发布后缀目录（-oss/-release/-src…）。
    import re as _re
    self_doc = any(
        p == "delivery-self-check" or _re.match(r"delivery-self-check-(oss|release|src|dist|pub)$", p)
        for p in path.parts
    ) or "dsc-fixtures" in path.parts
    hits = [] if self_doc else [m for m in PLACEHOLDER_MARKS if m in text]
    if hits:
        add("WARN", path, "占位残留", ", ".join(hits[:5]))
    if "\ufffd" in text:
        # 代码文件（我产出的脚本）含 U+FFFD 是硬错误；
        # 备份的原样数据文件（.md/.json/.yaml）自带乱码是源数据历史遗留，保真优先，降 WARN。
        code_exts = {".ps1", ".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".psm1", ".psd1"}
        if path.suffix.lower() in code_exts or path.name == "SKILL.md":
            add("FAIL", path, "编码", "含替换字符 U+FFFD，疑似乱码")
        else:
            add("WARN", path, "编码(数据保真)", "含 U+FFFD，源数据历史遗留，未修改")


def chk_refs(path: Path, text: str) -> None:
    """Markdown 里引用的相对路径必须真实存在（只查带路径分隔符的，避免误判普通词）。"""
    if path.suffix.lower() not in (".md", ".markdown"):
        return
    import re

    missing = []
    for m in re.finditer(r"`([^`\n]{3,200})`", text):
        ref = m.group(1).strip()
        if not ref or any(ch in ref for ch in "*<>|$ "):
            continue
        if "/" not in ref and "\\" not in ref:
            continue  # 裸文件名/裸词不当作路径引用
        if re.search(r"\.[a-z0-9]+/\.", ref):
            continue  # ".html/.css/.ps1" 这类扩展名清单，不是路径
        if not re.search(r"\.(md|markdown|py|js|mjs|json|yml|yaml|ps1|sh|ts)$", ref):
            continue
        segs = [s for s in re.split(r"[\\/]", ref) if s and s != "."]
        if any(len(s.split(".")[0]) <= 1 for s in segs):
            continue  # "./x.js" 这类示意用占位名
        if not (path.parent / ref.replace("\\", "/")).exists():
            missing.append(ref)
    if missing:
        add("WARN", path, "引用路径", "不存在: " + ", ".join(sorted(set(missing))[:4]))
    else:
        add("PASS", path, "引用路径")


# ---------- 调度 ----------
ZIP_EXTS = {".zip", ".docx", ".xlsx", ".pptx", ".apk", ".jar", ".whl", ".epub",
            ".cuix"}  # AutoCAD/GstarCAD 自定义界面文件，实质为 ZIP 容器
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
JS_EXTS = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}
# 明确的二进制资源：只验证存在与非空，不做文本解码/编码检查
BIN_EXTS = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".mp3", ".wav", ".ogg",
            ".ico", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".db", ".sqlite",
            ".db-wal", ".db-shm", ".exe", ".dll", ".so", ".bin", ".pyc", ".asar",
            ".node", ".wasm", ".pyd", ".dylib",
            ".lnk", ".url"}  # Windows Shell 快捷方式/Internet 快捷方式，二进制格式}


def verify_file(path: Path, pass_no: int) -> None:
    if not path.exists():
        add("FAIL", path, "存在", "文件不存在")
        return
    if path.is_dir():
        add("SKIP", path, "存在", "是目录，已展开")
        return
    size = path.stat().st_size
    if size == 0:
        add("FAIL", path, "存在", "0 字节")
        return
    add("PASS", path, "存在", f"{size} 字节")

    ext = path.suffix.lower()
    text = None
    if ext == ".apk":
        chk_zip(path, None)   # ZIP 完整性
        chk_apk(path, None)   # AndroidManifest / 签名 / DEX 专项
    elif ext in ZIP_EXTS:
        chk_zip(path, None)
    elif ext in IMG_EXTS:
        chk_image(path, None)
    elif ext == ".pdf":
        chk_pdf(path, None)
    elif ext in BIN_EXTS:
        add("PASS", path, "二进制资源", f"{size} 字节，跳过文本解码")
        return
    else:
        text = read_text(path)
        if text is None:
            add("FAIL", path, "编码", "不是 UTF-8/GBK 可解码文本，也未识别为二进制类型")
            return
        chk_text_common(path, text)

    if text is None:
        return
    if ext == ".json":
        chk_json(path, text)
    elif ext == ".py":
        chk_python(path, text)
    elif ext in JS_EXTS:
        # node --check 只认 .js/.mjs/.cjs；.ts/.tsx/.jsx 需转译，
        # 直接喂给 node 会报 ERR_UNKNOWN_FILE_EXTENSION（验证器自身的错）。
        if ext in (".ts", ".tsx", ".jsx"):
            check_balance(path, text, "TS")
        else:
            chk_js(path, text)
    elif ext in (".yml", ".yaml"):
        chk_yaml(path, text)
    elif ext == ".csv":
        chk_csv(path, text)
    elif ext in (".html", ".htm", ".css", ".ps1", ".sh", ".xml", ".svg"):
        check_balance(path, text, ext.lstrip(".").upper())
    if ext in (".md", ".markdown"):
        if path.name == "SKILL.md":
            chk_frontmatter(path, text)
        chk_refs(path, text)


def load_baseline(p: Path) -> dict:
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def run_baseline(paths: list[Path], baseline: Path, pass_no: int) -> None:
    prev = load_baseline(baseline)
    cur = {}
    for p in paths:
        if p.is_file():
            st = p.stat()
            cur[str(p)] = {"size": st.st_size, "sha256": sha256_of(p), "mtime": int(st.st_mtime)}
    if pass_no == 2 and prev:
        unchanged = [k for k in cur if k in prev and prev[k]["sha256"] == cur[k]["sha256"]]
        if unchanged and len(unchanged) == len(cur):
            add(
                "WARN",
                baseline,
                "回归对比",
                f"{len(unchanged)} 个文件与 Pass 1 基线完全相同——第二遍没有产生任何改动，确认是否真的复查过",
            )
        else:
            add("PASS", baseline, "回归对比", f"{len(cur) - len(unchanged)}/{len(cur)} 个文件已变化")
        gone = [k for k in prev if k not in cur]
        if gone:
            add("WARN", baseline, "回归对比", f"{len(gone)} 个基线文件本次未列入: {Path(gone[0]).name}")
    baseline.write_text(json.dumps(cur, ensure_ascii=False, indent=2), "utf-8")
    add("PASS", baseline, "基线写入", f"{len(cur)} 个文件")


def run_cmd(cmd: str) -> None:
    add("INFO", cmd, "真执行", "开始")
    try:
        # 必须显式指定 encoding：Windows 下 subprocess 默认按 locale(GBK) 解码，
        # 子进程输出 UTF-8 中文时 reader 线程抛 UnicodeDecodeError 并把输出吞成空。
        r = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=600, cwd=os.getcwd(),
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        add("FAIL", cmd, "真执行", "超时 600s")
        return
    except Exception as e:  # noqa: BLE001
        add("FAIL", cmd, "真执行", str(e).splitlines()[0])
        return
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    tail = " | ".join(out.splitlines()[-3:]) if out else "(无输出)"
    if r.returncode != 0:
        add("FAIL", cmd, "真执行", f"exit {r.returncode}: {tail}")
    else:
        add("PASS", cmd, "真执行", f"exit 0: {tail}")


def expand(paths: list[str], max_files: int) -> list[Path]:
    out: list[Path] = []
    for s in paths:
        p = Path(s).expanduser()
        if p.is_dir():
            for q in sorted(p.rglob("*")):
                if q.is_file() and not any(x in q.parts for x in ("__pycache__", ".git", "node_modules")):
                    out.append(q)
                    if len(out) >= max_files:
                        add("WARN", p, "目录展开", f"超过 {max_files} 个文件已截断")
                        return out
        else:
            out.append(p)
    return out


ICON = {"PASS": "OK  ", "WARN": "WARN", "FAIL": "FAIL", "SKIP": "SKIP", "INFO": "INFO"}


def main() -> int:
    ap = argparse.ArgumentParser(description="交付前机械验证器")
    ap.add_argument("paths", nargs="*", help="产物路径（文件或目录）")
    ap.add_argument("--pass", dest="pass_no", type=int, default=1, choices=(1, 2))
    ap.add_argument("--run", action="append", default=[], help="要真执行的命令，可多次")
    ap.add_argument("--baseline", default="", help="基线 json 路径，用于两遍对比")
    ap.add_argument("--strict", action="store_true", help="WARN 也算失败")
    ap.add_argument("--max-files", type=int, default=400)
    ap.add_argument("--quiet", action="store_true", help="只打印 FAIL/WARN")
    a = ap.parse_args()

    if not a.paths and not a.run:
        ap.print_help()
        return 2

    print(f"== delivery-self-check verify.py / Pass {a.pass_no} ==")
    print(f"python {sys.version.split()[0]} | node {NODE or 'N/A'} | PIL {'yes' if HAVE_PIL else 'no'}")

    files = expand(a.paths, a.max_files)
    for f in files:
        try:
            verify_file(f, a.pass_no)
        except Exception as e:  # noqa: BLE001
            add("FAIL", f, "检查异常", f"{type(e).__name__}: {e}")

    for cmd in a.run:
        run_cmd(cmd)

    if a.baseline:
        try:
            run_baseline(files, Path(a.baseline), a.pass_no)
        except Exception as e:  # noqa: BLE001
            add("WARN", a.baseline, "基线写入", str(e).splitlines()[0])

    print("-" * 62)
    for level, path, check, detail in RESULTS:
        if a.quiet and level not in ("FAIL", "WARN"):
            continue
        line = f"[{ICON.get(level, level)}] {check:<12} {path}"
        if detail:
            line += f"  —  {detail}"
        print(line)
    print("-" * 62)

    n = {k: sum(1 for r in RESULTS if r[0] == k) for k in ("PASS", "WARN", "FAIL", "SKIP")}
    print(f"合计: PASS {n['PASS']} / WARN {n['WARN']} / FAIL {n['FAIL']} / SKIP {n['SKIP']}")
    if n["FAIL"]:
        print("结论: 有 FAIL，必须修完再交付。")
        return 1
    if n["WARN"] and a.strict:
        print("结论: strict 模式下 WARN 视为失败。")
        return 1
    print("结论: 机械检查通过（WARN 需人工判断）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
