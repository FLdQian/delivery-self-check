# 全局教训正文库（跨场景通用）

> 最新教训速查：G13 compress range 锚定失败（ref 被宿主原生压缩作废）——压缩前必跑 acp_status 取活 ref，别用旧编号。命中标签：压缩失败 / cannot be anchored / DEAD ref / host-native compaction。索引表见下方 G13 正文。

用途：存放**跨所有任务类型都适用**的踩坑教训。每次开工由 agent 扫下方「索引/速查」判断相关性，命中标签后用 read 工具读对应 G 编号的正文；不相关不读。

本文件是 delivery-self-check 技能包的一部分（见 `../SKILL.md`）。场景专属教训（APK/真机/交付/某插件专属）不进本文件，留在 `<SKILL_DIR>/references/lessons-learned.md`。

新增教训时，先判定全局还是场景专属：
- **全局**：任何任务类型都可能踩、与具体工具/场景无关 → 追加到本文件，并在文件顶部的速查行补一个标签。
- **场景专属**：只在某技能/某类产物/某工具链里成立 → 追加到场景文件，不动本文件。

追加格式（每条以 `## G<编号> <标题>` 开头，编号递增不复用）：
```
## Gxx 标题
- 症状：<具体现象/报错原文>
- 根因：<为什么>
- 下次做：<可执行动作，不是"注意一下">
- 适用：<什么类型的任务会命中>
```

---

## G01 写文件/命令前先确认目标存在且是文本，尤其别把产物路径当 baseline 输出
- 症状：把现有产物（如 `node.exe`、`state.json`）当 `--baseline` 传给 verify 脚本，结果该文件被 JSON 覆盖；`node.exe` 从 93MB 变 660 字节，DSH 全部 node 功能瘫痪；或 `state.json` 被写成别的清单，账号配置全丢。
- 根因：`--baseline` 这类参数是**输出路径**，脚本会直接写文件、覆盖已存在内容；误当"标签/只读输入"传了现有产物。
- 下次做：凡是"输出/基线/缓存/日志"类参数，永远传一个临时目录下的新 `.json` 路径（`Join-Path $env:TEMP '专用名.json'`），传前打印确认是全新路径；绝不指向任何要保留的产物或可执行文件。误覆盖后从备份/官方发行包恢复并校验哈希。
- 适用：任何调用带 `--baseline`/输出文件路径的工具脚本时。

## G02 改了运行中进程的代码文件不等于已生效，必须核对进程启动时间
- 症状：热修插件/服务代码后让用户"重启试试"，用户反复重启仍报同一错误；实际是主进程早于文件修改时间启动，一直跑旧代码。
- 根因：Electron/Node 等进程启动时把模块加载进内存，磁盘后续改动不会自动生效；关窗口不等于退进程（托盘仍在）。
- 下次做：改完运行时代码后，用 `Get-CimInstance Win32_Process | Where-Object Name -match '...'` 对比进程 `CreationDate` 与文件 `LastWriteTime`，只有"进程晚于文件修改"才算加载新代码。指导用户重启要"托盘右键完全退出"而非关窗口。必要时加出站 body 落盘探针作为"代码到底有没有生效"的铁证。
- 适用：修改任何常驻进程/服务/插件的代码并期待其生效时。

## G03 PowerShell 的 `$Args` 是保留变量；管道后 `$LASTEXITCODE` 不可信
- 症状：`function X { param([string[]]$Args); & $exe @Args }` → 外部命令收到空参数、打印帮助、假成功；`& $exe ... | Select-Object -First 1` 后 `if ($LASTEXITCODE -ne 0)` → `$LASTEXITCODE` 为 `$null`，`$null -ne 0` 为真，误 throw。
- 根因：`$Args` 是 PowerShell 自动变量，不能当自定义参数名 splat；`$LASTEXITCODE` 只在无管道的原生命令调用后可靠设置，管道状态下为 `$null`。
- 下次做：函数参数改名（如 `$CmdArgs`）；用管道的命令判失败改判输出是否为空（`[string]::IsNullOrEmpty($s)`），别用 `$LASTEXITCODE`；只读"设置类"命令走宽容函数，关键"收集类"命令才校验输出非空；验证时回读真实状态，不信脚本自报成功。
- 适用：任何 PowerShell 调外部命令的辅助函数/脚本。

## G04 PowerShell 的 `>` 重定向会把字节流写成 UTF-16LE+BOM，毁掉二进制和配置
- 症状：`adb shell ... > file` 写出 UTF-16LE+BOM（文件头是 NUL 字节），二进制 PNG 用 PowerShell `>` 重定向后被破坏、PIL 读不了；配置文件回灌设备后 App 读到乱码。
- 根因：PowerShell 的 `>` 走对象管道重定向，字符串按 UTF-16 落盘，和 `cmd` 的字节重定向不是一回事。
- 下次做：读文件一律用 read 工具或 `adb pull`；必须用 shell 输出时加 `| Out-File -Encoding utf8` 或 `[IO.File]::WriteAllBytes`；回灌前先检查文件头（如 `<?xml` 而非 NUL）。
- 适用：PowerShell 里重定向任何要保留/回灌/当二进制用的输出时。

## G05 Windows 控制台中文 GBK 乱码 ≠ 文件损坏；脚本输出统一 UTF-8
- 症状：Python/Node 脚本往 PowerShell 管线输出中文变 `锘`/`锛`/`锟斤拷`；断言中文字符串时全 MISS，误以为产物里没有。
- 根因：Windows 管道用 locale 编码（cp936/GBK），捕获端按另一套解码，两边不一致；反编译器输出中文还会转义成 `\uXXXX`。
- 下次做：脚本开头 `sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')`；判断文件内容用 read 工具读原始字节，不信控制台回显；验证"字符串是否进产物"走原始字节包含判断（如中文按 `utf-8`/`utf-16le` 编码后在 bytes 里搜），不依赖反编译器的转义输出。控制台打印用 `s.encode('unicode_escape')` 规避。
- 适用：任何 Windows 下的中文输出/中文字符串断言/脚本日志。

## G06 WriteAllText 默认 LF 会毁掉 Windows 的 .bat/.cmd；回写后核对 CRLF
- 症状：`[IO.File]::WriteAllText` 回写批处理文件后变成 bare LF-only，双击闪退，报 `'log"' is not recognized`、`| was unexpected at this time.`。
- 根因：Windows `cmd.exe` 按 CRLF 解析批处理，LF-only 会被错切。
- 下次做：回写 `.bat/.cmd` 后强制 CRLF：`$enc=[Text.Encoding]::GetEncoding('GB2312'); [IO.File]::WriteAllBytes($p,$enc.GetBytes(($enc.GetString([IO.File]::ReadAllBytes($p)) -replace "`r`n","`n" -replace "`n","`r`n")))`；用 `cmd /c ""...bat""` 真跑一次确认 exit 0、菜单无乱码；VS Code 状态栏或 `Format-Hex` 也能看换行。
- 适用：任何在 Windows 生成/回写批处理或需 CRLF 的配置文件时。

## G07 时间戳比较用 UTC 基准，别用 JVM 默认时区算跨时区断言
- 症状：单元测试里 `Calendar.set(y,m,d)` 算出的 UTC 时间偏 8 小时（测试机 Asia/Shanghai），"代码对、测试错"。
- 根因：`Calendar`/`Date` 按 JVM 默认时区解释 `set()`，跨时区断言必然偏。
- 下次做：显式 `Calendar.getInstance(TimeZone.getTimeZone("UTC"))`，或用纯算术（`days_from_civil`）；测试里出现硬编码 epoch 时先用独立工具算一遍（`python -c "import calendar,datetime;print(calendar.timegm(...))"`），不凭记忆写。
- 适用：任何日期时间/跨时区/epoch 相关的代码与测试。

## G08 纯 JS/Python 的同语言 parser 做语法检查，比正则可靠一个量级
- 症状：没有目标语言运行时（`php -l` 用不了）时靠肉眼数括号，漏掉语法错误；或正则做括号平衡被注释/字符串里的符号干扰。
- 根因：正则/手工平衡不理解语言语法，注释、字符串、嵌套泛型都会骗过它。
- 下次做：没有目标语言运行时，优先找纯 JS/纯 Python 的同语言 parser（如 `npm i php-parser` 的 `parseCode(src)` 抛异常即语法错）；"结构化校验"（括号）和"字面量断言"（找字符串）分两个变量，别复用同一份被处理过的文本；用"旧文件必然 FAIL 新方法"反向证明检查有鉴别力。
- 适用：任何缺少目标语言运行时的语法/结构检查场景。

## G09 交付物"是否更新"看 sha256/内容命中，不看文件大小或单一数字
- 症状：构建后文件字节数和上一版一模一样，差点以为补丁没生效；或同 hash 被误判成变化。
- 根因：大小/单一数字无法区分"真改了"和"碰巧一样"，也无法区分"口径不同"（如截断哈希 vs 全文件哈希）。
- 下次做：比对 sha256，或在产物里搜新增方法名/关键串做子串命中；跨时间点自比用同一算法（要么都用截断哈希、要么都用全文件哈希）；"两遍交付无改动"的 WARN 是机制提示，别为消除它去改产物字节。
- 适用：任何需要确认产物是否真的更新/两版是否一致的场合。

## G10 从展示图量坐标要换算回原图像素，别直接喂给点击脚本
- 症状：从 read_image 的降采样预览图目测坐标去点击，全部点空或点错控件；预览图比原图小一截。
- 根因：预览图是降采样副本，像素坐标 ≠ 原图坐标；点击脚本用原图坐标系。
- 下次做：先确认原图尺寸（`crop.py` 会打印），从展示图量的坐标按比例换算回原图，或直接用 1:1 裁图量坐标；点完立刻截图/回读确认页面真的变了，别假设点中。
- 适用：任何看图量坐标再操作 UI 的 GUI 自动化场景。

## G11 GUI 里验证 `<input>` 的 onChange 用剪贴板粘贴，别逐字发键
- 症状：win32api 逐字 `keybd_event` 输入文本，中文输入法处于 composition 态时只改了 IME 预编辑缓冲，没触发 React onChange；Esc 取消后值被清空，误判为过滤逻辑 bug。
- 根因：输入法 composition 吞掉了逐字按键，真实用户打字提交才触发 onChange。
- 下次做：用 `win32clipboard.SetClipboardText(text)` + Ctrl+V 一次提交，绕过 IME；逻辑正确性用 probe 脚本假数据覆盖，GUI 只验证"渲染+事件通路通"。
- 适用：任何 GUI 自动化里验证输入框/自动补全/搜索框的 onChange 逻辑时。

## G12 复杂逻辑用独立脚本文件跑，别内联在 `pwsh -c` / here-string 里
- 症状：`pwsh -c` 里内联 Python 代码含双引号/分号被破坏（SyntaxError/unterminated string）；PowerShell here-string `@"... "@` 把 Python 的 `""` 吃掉变 `"`，编译报"未结束的字符串文字"。
- 根因：多层 shell 转义 + here-string 对引号的处理，会篡改传给解释器的源码。
- 下次做：任何带引号/分号/非平凡逻辑的补丁或脚本，写成 `.py`/`.ps1` 文件再执行，别内联；报错后先看文件实际字节，别凭记忆重写整段。
- 适用：需要在 shell 命令里嵌入多行/带引号代码的任何时候。

---

## G13 compress 报 "range cannot be anchored"：ref 被宿主原生压缩作废，别拿旧编号压
- 症状：`compress` 报 `Requested range(s) cannot be anchored ... refs m00003, m00491 ... no longer back any visible or folded message ... recorded as DEAD ... host-native compaction ... Do not retry this range in any form`；换邻居范围重试照样失败，看起来像"压缩功能坏了"。
- 根因：dsh 客户端做了 host-native compaction，把对话历史整体重写，旧 `mNNNNN` 编号全部作废并标记 DEAD；bili 要等下一回合才 rebase 到新视图。拿旧消息/旧摘要里抄来的 ref 去压，锚定不到任何可见或已折叠的消息。ref 是稀疏分配的（编号有空洞），探测数字无效。
- 下次做：压缩前必跑 `acp_status`，只用它实时列出的 compressible ranges 里的 live refs；块头顶格零前缀、范围分隔符用 `–`（U+2013），content 是单个纯字符串、多块写进同一次调用；绝不复用历史消息或摘要里抄来的旧编号；宿主刚压缩完的那一回合别压，等下一回合同步后再压；一旦报 `DEAD` / `no longer back any visible or folded message`，立刻停手，换 live refs 重新组织范围，不要原样或换邻居重试（旧编号永久失效）。
- 适用：任何用 bili / billion-context `compress` 管理上下文的对话，尤其长会话、跨回合、模型或上游切换之后。

---

## 归类速查（新增教训时）

- **全局**（进本文件）：Windows 编码/路径/PowerShell 语法坑、时间戳/时区、通用校验方法（parser/哈希/字节搜索）、通用 GUI 自动化坐标与输入法坑、shell 内联转义坑——即**换个任务类型照样会踩**的。
- **场景专属**（留原 skill 文件）：APK/真机/adb/apk_verify 专属、Trae 部署专属、某个插件/某应用的业务逻辑坑——即**只在特定工具链或产物里成立**的。
- 判定口诀：**"这条教训拿到完全无关的另一类任务里，还成立吗？"** 成立=全局，不成立=场景。
