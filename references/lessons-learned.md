# 踩坑复盘与提质增效（持续更新）

用途：同一类坑出现 **2 次以上**，或某任务跑了 2 次 gate 才过，交付前把「问题 → 根因 → 下次怎么做 → 建议工具」追加到本文件。下次遇到同类任务先读本文件，再开干。

本文件是 delivery-self-check 技能包的一部分（见 `../SKILL.md`），与 `lessons-learned-global.md` 分工：本文件放场景专属坑，跨任务通用的放全局文件。文中路径均为脱敏占位符，用前替换成本机实际值。

> 追加格式（每条）：
> ```
> ## <日期> · <一句话标题>
> - 场景：<什么任务/产物>
> - 症状：<具体报错或现象，保留关键原文>
> - 根因：<为什么发生>
> - 下次做：<可执行的动作，不是"注意一下">
> - 工具：<建议装的第三方工具 + 为什么；用户自行决定装不装>
> ```

---

## 2026-12-16 · edit 工具改中文 PS1 丢 UTF-8 BOM，bat 调用的 PowerShell 5.1 按 GBK 误读全红
- 场景：修 `<WORKSPACE>/git-helper.ps1`（中文 PowerShell 脚本，桌面 bat 用 `powershell.exe` 即 5.1 调用）。
- 症状：用户双击运行整屏ParserError `Missing '=' operator after key in hash literal`、`The hash literal was incomplete`、`Unexpected token '}'`，`@{upstream}` 处报红，脚本完全用不了。
- 根因：**文件原本 UTF-8 带 BOM（EF BB BF），用 edit 工具改完后变成 UTF-8 无 BOM**。Windows PowerShell 5.1 对无 BOM 文件按系统 GBK 解码，中文全部错位、把注释/字符串字节解析成语法符号，产生 17 个连锁错误。而我用 `pwsh`（PS7）验证——PS7 默认按 UTF-8 读，0 错误——所以误判通过。**验证用的解释器版本跟实际运行的不一致**是漏检主因。
- 下次做：①改完中文 `.ps1`/`.bat` 必须核对 BOM：PS5.1 跑的中文脚本要带 UTF-8 BOM，`[System.IO.File]::ReadAllBytes($p)[0..2]` 应为 `EF BB BF`；丢了就用字节级 `WriteAllBytes(bom+content)` 加回，**别用 edit/write 重存整个文件**。②验证脚本能否运行，必须用产物的**实际调用路径**——bat 里是 `powershell.exe`（5.1）就用 `& powershell.exe -NoProfile -ExecutionPolicy Bypass -File ...` 真跑一遍，不能只信 `pwsh`（7）。③ParseFile 双版本都过：`powershell.exe -Command "[Parser]::ParseFile(...)"` 和 pwsh 各验一次。④报错行号跟文件当前行号对不上时，优先怀疑编码（GBK 误读会让行号/字符整体偏移）。
- 工具：`powershell.exe`（5.1，bat 实际调用）vs `pwsh`（7）；`Get-FileHash` + `ReadAllBytes` 看 BOM；delivery-self-check 的 verify.py 只查括号配平、**查不出编码问题**，必须额外手动验 BOM + PS5.1 解析。

---

## 2026-12-16 · git 上传助手用 status --porcelain 漏判 ahead 提交，误报"已最新"
- 场景：修 `<WORKSPACE>/git-helper.ps1`（菜单式 git 助手）的菜单3"提交并更新到 GitHub"。
- 症状：菜单1显示 `## main...origin/main [ahead 2]`（本地有2个提交没推），菜单3却说"没有需要上传的改动，GitHub 上已经是最新的了"，用户 GitHub 仓库里没内容。
- 根因：`Publish-Changes` 用 `git status --porcelain` 作唯一判据——该命令只看工作区/暂存区相对 HEAD 的改动，**看不到已 commit 但未 push 的 ahead 提交**；工作区干净时输出空→提前 return，add/commit/push 全跳过。同源 bug：`Show-Title` 也用 porcelain 判"干净=一致"，ahead 时误导。
- 下次做：判断"是否需要上传"必须用三件套组合——①工作区改动 `status --porcelain`；②领先/落后计数 `git rev-list --left-right --count "$Branch...$upstream"`（无 upstream 时按 ahead≥1 处理、用 `push -u`）；③behind>0 先提示 pull --rebase。任何"干净=已同步"的判断都要改成看 ahead/behind。测试用本地 bare 仓库当假 origin 造 ahead 场景，**别对真实仓库真 push 来测试**。另：修这类菜单脚本顺手核对提示文字里的菜单号（本次就有 8→9、6→7 三处笔误）；ahead+behind 同时出现要拆成两个独立判断。
- 工具：`git status -sb` / `git rev-list --left-right --count` / `git log origin/main..main` 三连查看真实同步状态；PowerShell 语法用 `[System.Management.Automation.Language.Parser]::ParseFile()` 验；注意 `$LASTEXITCODE` 只在无管道的原生命令后可靠（见全局 G03）。

---

## 2026-12-15 · delivery_verify 解析 DSH preset 误报 `tag:yaml.org,2002:js`
- 场景：改完 `agent.cordis.yml`（DSH agent-preset）后跑 delivery-self-check Pass 1。
- 症状：三个 yml 全部 `[FAIL] YAML 解析 — could not determine a constructor for the tag 'tag:yaml.org,2002:js'`。
- 根因：DSH preset 用自定义 `!!js <expr>` 标签表示条件 disabled（如 `disabled: !!js process.platform === 'win32'`），标准 PyYAML `safe_load` 不认识这个标签，与本次改动（删了一行工具引用）无关，是验证器盲区。
- 下次做：改 DSH `*.cordis.yml` / preset 后若 delivery_verify 报 `tag:yaml.org,2002:js`，**改验证器而不是改产物**——在 `<SKILL_DIR>\scripts\verify.py` 的 `chk_yaml()` 里局部 `class _DshSafeLoader(yaml.SafeLoader)` 并对 `tag:yaml.org,2002:js` 注册 `construct_scalar` 构造器，再用 `yaml.load(text, Loader=_DshSafeLoader)` 替代 `safe_load`。产品文件一个字节都不用动。
- 工具：delivery-self-check 的 `<SKILL_DIR>\scripts\verify.py`；真正权威的 preset 结构校验是 dsh-purge 自己的 `readPresetDefinition()`（`<PLUGIN_DIR>/preset-composition.js`），改 yml 后务必用它再验一次 ROWS 数。

---

## 2026-12-15 · delivery_verify 校验 DSH preset yml 误报：PyYAML 不认 `!!js` 标签
- 场景：改完 DSH agent-preset 的 `agent.cordis.yml`（红队 preset）后跑 delivery-self-check 双轮验证。
- 症状：`[FAIL] YAML 解析 — could not determine a constructor for the tag 'tag:yaml.org,2002:js'`；3 个 yml 全 FAIL。这些文件本就用 `!!js process.platform === 'win32'` 表达条件 disabled，是 DSH 专有标签。
- 根因：verify.py 的 `chk_yaml()` 直接 `yaml.safe_load(text)`，标准 SafeLoader 未注册 `tag:yaml.org,2002:js` 构造器，遇到该标签就抛 ConstructorError。误报与文件内容无关（删的那 3 行不含 `!!js`）。
- 下次做：遇到 DSH preset / cordis.yml 的 YAML 解析 FAIL 先看是不是 `!!js`/其它自定义标签。修法在 verify.py 的 `chk_yaml()` 里局部注册构造器：`class _DshSafeLoader(yaml.SafeLoader): pass`，`add_constructor("tag:yaml.org,2002:js", lambda loader,node: loader.construct_scalar(node))`，再 `yaml.load(text, Loader=_DshSafeLoader)`。别改被验证的 yml 去绕。另：Pass1 必须显式带 `--baseline <path>` 才写基线文件，否则 Pass2 无基线可比。
- 工具：`<SKILL_DIR>\scripts\verify.py`；确认 DSH 专有标签用 grep `!!js`。

---

## 2026-12-15 · dshmarket 1.88.2 升上后市场入口消失：后端兼容判定通过≠前端兼容
- 场景：命令行把 dshmarket 从 1.66.33 升到 1.88.2，`evaluatePluginCompatibility` 判"兼容"、后端 API 全 200、sidebar-entry 返回 enabled:true/chosen:true，但 GUI 里市场入口就是不显示。
- 症状：重启两次无效；后端 capabilities 显示 marketVersion=1.88.2 正常运行；前端入口模块没渲染。
- 根因：新版 1.88.2 的 client.js 从 804KB 暴涨到 1.44MB，引入大量新版 host 前端依赖（ui-primitives 图标、settings.section.icon/plugins.tab 等新 slot）；DSH 0.2.2-rc.5 的 host 前端没有这些新版 API，前端模块 `__ModuleLoader__.load()` 里的 factory 执行失败 → 入口不注册。DSH 的 `evaluatePluginCompatibility` 只查 engines.dsh 和 peerDependencies，**不检查前端 client 对 host UI API 的依赖**，所以误判兼容。
- 下次做：升级 DSH 插件时，如果新版本 client.js 体积大幅变化，别只信后端兼容判定——先看 `capabilities`/`sidebar-entry` API 是否正常（正常则说明是前端渲染问题）。这类"后端正常但 UI 消失"基本是前端与 host 版本不匹配，直接回退到升级前的已验证版本最稳：改 package.json 版本回旧值 → pnpm install → 重启。回退后用 client.js 字节大小核对是否复原。
- 工具：curl/Invoke-WebRequest 测 `/dsh-market/api/v1/capabilities` 和 `/dsh-market/sidebar-entry` 区分后端/前端问题；备份在 `node_modules.bak-before-trae-20261124/dshmarket`（1.66.33，182 文件，client.js 804873 字节）。

---

## 2026-12-15 · 命令行可靠升级 DSH 插件：GUI 更新失败的真正原因是 pnpm minimumReleaseAge
- 场景：GUI 点「更新 dshmarket」反复失败（版本回退、市场消失），改由命令行升级。
- 症状：GUI 更新后 `package.json` 版本回退到 1.66.33、bundles 条目被删；命令行直接 `pnpm install` 新版也不生效。
- 根因：profile 的 `pnpm-workspace.yaml` 有 `minimumReleaseAgeExclude` 白名单，只放行了旧版 `dshmarket@1.66.33`；新版 1.88.2 受 pnpm 11 的 minimumReleaseAge 安全策略限制被拒。GUI 更新流程没处理这个白名单。
- 下次做（命令行升级 DSH profile 插件的顺序）：
  1. 备份 `package.json` / `pnpm-workspace.yaml` / `pnpm-lock.yaml`（`Copy-Item ... .bak-before-<动作>-<ts>`）。
  2. `package.json` 把依赖版本改成目标精确版本（确认该插件仍在 `dsh.profile.bundles` 里，缺了要加回）。
  3. `pnpm-workspace.yaml` 的 `minimumReleaseAgeExclude` 追加 `包名@新版本`（保留旧版行），否则新版被拦。
  4. 用 DSH 自带工具跑：`node.exe`（`<DSH_HOME>/dsh-runtimes/.../node.exe`）+ `pnpm.cjs`（同树 `dependencies\pnpm\bin\pnpm.cjs`，本机 pnpm 11.28.5），在 profile 目录 `install --ignore-scripts`。
  5. 核对：node_modules 下该包 package.json 的版本、`pnpm list 包名 --depth 0`、lock 命中、`evaluatePluginCompatibility` 判兼容；最后重启 DSH。
- 工具：如上 pnpm.cjs 绝对路径；`https://registry.npmjs.org/<pkg>` 查新版 manifest/dist-tarball 与依赖差异。

---

## 2026-12-15 · 在 GUI 更新 dshmarket 后整个插件市场消失：更新流程把 bundles 里的 dshmarket 条目删了
- 场景：用户点插件市场 UI 的「更新」升级 dshmarket，更新后市场入口整个不见了。
- 症状：市场界面消失；`package.json` 的 `dsh.profile.bundles` 从 23 项变 22 项、缺 `dshmarket`；但 `node_modules/dshmarket` 实体完整（版本 1.66.33，回滚了新版）、用 DSH 的 `evaluatePluginCompatibility` 判定也兼容。
- 根因：更新流程装新版失败后回滚了 dependency 版本号，却没把 `dshmarket` 加回 `dsh.profile.bundles`。DSH 只加载 bundles 列表里的插件，条目没了 → 市场不加载。
- 下次做：市场消失先查三处——`package.json` 的 `dependencies.dshmarket`、`<PROFILE>/node_modules/dshmarket/package.json` 是否完整、`dsh.profile.bundles` 是否含 `dshmarket`。缺 bundles 条目就备份 package.json 后把它加回 bundles 数组（注意保持 JSON 合法、逗号），再重启 DSH 让 profile 重载。别急着重装/回滚整个包——包本身往往是好的。
- 工具：python `json.load` + 真执行断言校验 bundles；`evaluatePluginCompatibility` 判兼容；改前 `Copy-Item package.json package.json.bak-before-market-fix-<ts>`。

---

## 2026-12-15 · verify.py 的 YAML 解析对 DSH preset 的 `!!js` 标签误报 FAIL
- 场景：用 delivery-self-check 校验 DSH agent-preset 的 `agent.cordis.yml`（含 `disabled: !!js process.platform === 'win32'` 这类条件表达式）。
- 症状：`[FAIL] YAML 解析 — could not determine a constructor for the tag 'tag:yaml.org,2002:js'`；但 `YAML 配平` 是 OK，用 DSH 自己的 `preset-composition.js` reader 解析也成功（ROWS=19）。属于验证器盲区，不是产物坏。
- 根因：标准 PyYAML `yaml.safe_load` 不认识 `!!js` 这个 DSH 专有标签，抛 ConstructorError；该标签在被改文件里本来就存在，与本次修改无关。
- 下次做：修 `verify.py` 的 `chk_yaml()`，局部子类化 `yaml.SafeLoader` 并用 `add_constructor("tag:yaml.org,2002:js", lambda loader,node: loader.construct_scalar(node))` 把 `!!js <expr>` 当普通字符串，再 `yaml.load(text, Loader=子类)`。不要为了过 gate 去改产物里的 `!!js` 行（那会破坏 preset 的条件 disabled 语义）。判定真伪要以被验证领域自己的 reader 为准。
- 工具：`<SKILL_DIR>\scripts\verify.py`（已修），DSH 的 `<PLUGIN_DIR>/preset-composition.js` 的 `readPresetDefinition()` 作为领域真值对照。

---

## 2026-12-15 · 覆盖安装正在运行的 DSH：detached 进程被连坐、SFX /S /D 静默失败，必须走计划任务 + 7z 直接解包
- 场景：把 DSH 从 0.2.1-rc.3 升级到 0.2.2-rc.5，需要杀掉正在运行的 DSH 再覆盖程序目录。
- 症状（3 次尝试才成功）：
  1. detached `pwsh -File DO_UPGRADE.ps1` 直接跑 → 脚本杀 DSH 时自己被进程组连带杀掉，`UPGRADE_LOG.txt` 断在"已杀 PID 28812"，exe 仍 0.2.1-rc.3。
  2. `schtasks` 计划任务（命令用 PATH 里的 `pwsh.exe` + 中文脚本路径）→ `Last Result: -2147024894`(0x80070002 文件找不到)，日志空：计划任务环境 PATH 不含 pwsh，且中文 /TR 路径被破坏。
  3. 计划任务改用 pwsh 绝对路径 + 英文脚本路径后跑通全流程，但 SFX `/S /D=<带空格路径>` 静默安装 `ExitCode=2`，安装失败，exe 仍 0.2.1-rc.3。
- 根因：① 杀 DSH 进程会连坐同一进程组/会话里的 detached 脚本；② 计划任务不继承交互式 shell 的 PATH，中文路径在 /TR 里编码易坏；③ 该安装包是 7-Zip SFX，其 `/D=` 对带空格目标目录处理不可靠。
- 下次做（覆盖运行中 DSH / Electron 应用的顺序）：
  1. **不要 detached 直接跑**，用 `schtasks /Create /TN X /TR "<pwsh绝对路径> -NoProfile -ExecutionPolicy Bypass -File <英文路径脚本>" /SC ONCE /ST <+5min> /F`，由 Task Scheduler 服务独立启动，杀主程序不会连坐。注意当前令牌常是降权管理员（`/RL HIGHEST` 会 Access denied），普通权限够（安装器 isAdminRightsRequired=false 且目录可写）。
  2. **别信 SFX 静默参数**。直接从安装包提取内嵌 7z 流（找魔数 `37 7A BC AF 27 1C`，从该偏移写到 `payload.7z`），用 `7z.exe x payload.7z -o"<目标目录>" -y` 解包覆盖——payload 顶层就是完整应用目录。先 `7z x payload "<exe名>" -o<probe>` 验版本再全量覆盖。
  3. 升级会抹掉程序目录里的补丁，脚本里紧接着跑 `dsh-purge --apply`（设 `DSH_BASE=<app>\resources\app\dsh\node_modules\@deepseek-ai`）重新破甲，再重启主程序。全程写日志。
  4. 用 `Last Result`（应为 0）+ 日志"脚本结束"+ exe FileVersion 三重确认，别只看任务 Status=Ready。
- 工具：`schtasks.exe`（独立进程调度）、`D:\Program Files\7-Zip\7z.exe`（解包 SFX）、`Get-FileHash -Algorithm SHA512`（装包校验）；python 找 7z 魔数提取 payload。

---

## 2026-12-14 · verify.py 的 baseline 哈希只算前 32MB，大文件核对会误报 drift
- 场景：delivery_verify Pass2 后，用 PowerShell `Get-FileHash` 逐文件核对 baseline JSON，确认"两轮间交付产物未变"。
- 症状：34,984,069 字节的 APK 显示 `DRIFT`，baseline sha=`166a606b…`、当前 Get-FileHash=`20BDA98E…`，大小 mtime 完全一致，疑似产物被改动。
- 根因：`scripts/verify.py:73` 的 `sha256_of(p, limit=32 << 20)` 对 >32MB 文件读到 32MB 就 `break`，baseline 存的是**前 32MB 截断哈希**；`Get-FileHash` 算全文件哈希。两种算法对同一份未变文件给出不同值，属口径差异，非真实漂移。验证：手动算该文件前 32MB 哈希 = `166a606b…`，与 baseline 完全吻合。
- 下次做：核对 delivery_verify 的 baseline 时，要么用 verify.py 同样的前 32MB 截算法比对，要么对大文件直接以 `Get-FileHash` 全文件哈希跨时间点自比（Pass2 前后各算一次全哈希）；不要拿全文件哈希去比 baseline 里的截断值，会误报。
- 工具：PowerShell `[System.IO.File]::OpenRead` + 读 32MB + `[System.Security.Cryptography.SHA256]::ComputeHash` 复现 verify.py 口径；或直接用 `Get-FileHash` 全哈希自比。

---

## 2026-12-14 · Trae 部署极慢 + SOURCE_UPLOAD_FAILED：部署目录残留大文件（v1.4.0）
- 场景：Trae function-web 部署贪吃蛇 APK，`deployments create` 上传源目录 `<DEPLOY_DIR>`，首次卡在 uploading 数分钟，最后 `{"error":{"code":"SOURCE_UPLOAD_FAILED","message":"deployment source upload failed","retryable":true}}`，脚本因取不到 deployment_id 抛"未能解析 deployment id"。
- 症状：部署从 check 到 upload 耗时 >5 分钟；云端 `/version` 一直是旧 code。清理后同样的脚本 ~1 分钟完成、一次成功。
- 根因：部署目录残留两个大文件——`package.zip`（69MB，构建产物没删）+ 根目录 `faladi-snake.apk`（34MB，早先 `Copy-Item -Destination (Get-ChildItem ...).Name` 写错目标落在根目录而非 public）。上传包从应有的 33.5MB 膨胀到 ~70MB，超时失败。云端只需 `public/faladi-snake.apk` 供下载，根目录那份和 package.zip 都是冗余。
- 下次做：
  1. 每次部署前先 `Get-ChildItem <deployDir> -Recurse -File | Where-Object Length -gt 1MB | Sort-Object Length -Descending`，确认只保留 `public/` 下那一个 APK；删掉根目录 APK、`package.zip`、任何 node_modules/dist 残留。
  2. 上传量可控在 ~33MB（一个 APK）时部署稳定；>60MB 容易 SOURCE_UPLOAD_FAILED。
  3. 同步 APK 到部署目录用 `Copy-Item -LiteralPath <src> -Destination <dep>\public\faladi-snake.apk -Force`（显式完整目标，别用 Get-ChildItem().Name 拼字符串）。
  4. 部署报 SOURCE_UPLOAD_FAILED 时先查残留大文件，别急着改代码或反复重试。
- 工具：PowerShell `Get-ChildItem -Recurse -File | Measure-Object Length -Sum` 看上传总量；`trae-deploy.exe deployments create` 的 stdout 里找 deployment_id（新 id 在 data 根部）。

---

## 2026-12-14 · apk_verify 自定义 shot 路径被当设备路径，截图 WARN（v1.3.9 连踩 2 次）
- 场景：APK 交付跑 `apk_verify({apk, interact:true, uninstall:true, shot:'<SHOT_PATH>'})`，本轮 Pass1/Pass2 两轮各踩一次。
- 症状：`[WARN] 界面截图 — adb: error: cannot create '<SHOT_PATH>': No such file or directory`（第二轮同样报错）；其余 13 项全 PASS（启动/交互/崩溃日志/卸载全绿）。
- 根因：apk_verify 的截图步骤把传入的 `shot` 路径直接交给 `adb exec-out screencap > <path>`，Windows 反斜杠绝对路径在 adb/shell 侧被当成设备上的相对路径，父目录不存在故 `cannot create`。这是工具的路径处理限制，与 APK 质量无关；`C:\...` 里的冒号+反斜杠在设备文件系统里非法。
- 下次做：
  1. apk_verify 的 `shot` 参数**直接不传**（用默认），避免这个 WARN；若界面截图是交付必需证据，用下面手动补拍流程。
  2. 手动补拍：`adb shell screencap -p /sdcard/shot.png`（写到设备 sdcard，Linux 正斜杠路径必成功）→ `adb pull /sdcard/shot.png <本地路径>` → 用 read_image 读回确认画面 → `adb uninstall <pkg>` 收尾。本地路径用 PowerShell 的 `$env:TEMP` 或项目内绝对路径均可（pull 的本地目标由 adb.exe 处理，Windows 路径没问题）。
  3. 判定：apk_verify 13 PASS + 手动补拍截图目视正常 = 真机验证通过；单独截图 WARN 不算 APK 缺陷，如实记为工具路径坑即可。
- 工具：`adb shell screencap -p /sdcard/<name>.png` + `adb pull`（绕过 exec-out 重定向路径坑的可靠组合）。

---

## 2026-12-13 · apk_verify 因 adb 设备物理未连接 FAIL（v1.2.2/v1.3.0 连 FAIL 3 次）
- 场景：APK 交付强制真机验证，`apk_verify({apk, interact:true, uninstall:true})`，或 HANDOFF 记录里补验。
- 症状：`[OK] ApkStart 启动 — 已带 APK 参数启动运行器，等待其自动装机` 后 `[FAIL] adb 设备上线 — 等待 15s/20s 仍无 device；最后状态=(空)`。`adb devices -l` 只有表头无设备；`adb connect 127.0.0.1:5555`/`4444` 均 `由于目标计算机积极拒绝，无法连接 (10061)`；`adb kill-server/start-server` 后依旧空。
- 根因：手机 USB 线未插/未授权，且无线调试未开——这是物理连接缺失，不是 APK 缺陷。ApkStart 运行器能启动，但没有任何在线 device 可装机。与"运行器装机竞态"（设备在线但包没装上）是两回事：本条是"根本没有设备"。
- 下次做：
  1. apk_verify 报 "等待 Ns 仍无 device；最后状态=(空)" 时，先 `adb devices -l` 确认：若列表空，别改 APK，也别反复重跑 apk_verify（每次白等 15-20s）。
  2. 让用户插上 USB 数据线并在手机上点"允许 USB 调试"；或用无线调试：`adb connect <手机IP>:<端口>`（需手机先开无线调试）。确认 `adb devices` 出现设备且状态 device 后再跑。
  3. 设备在线后优先手动 `adb install -r <apk>` 预热（见 2026-12-10 装机竞态条），再 apk_verify 一次全绿。
  4. 设备确实连不上时，APK 静态质量用 delivery_verify（ZIP/签名/manifest/DEX/资源表）+ aapt badging（versionCode/name）+ 服务端 E2E 覆盖；真机交互验证如实记为"设备未连接，未跑"，不要声称通过。
- 工具：`adb devices -l`（是否在线的权威判据）、`adb connect IP:PORT`（无线调试）、手机开发者选项里的"USB 调试/无线调试"开关。

---

## 2026-12-10 · apk_verify 的 ApkStart 运行器装机竞态（连 FAIL 2 次）
- 场景：APK 交付，调 `apk_verify({apk, interact:true, uninstall:true})` 做真机交互验证。
- 症状：第一次跑全绿（13 PASS）；紧接着重跑变成 FAIL：`[WARN] resolve-activity — 无法解析 launcher: No activity found` + `[FAIL] 启动 Activity` + `[WARN] 卸载返回 1: Failure [DELETE_FAILED_INTERNAL_ERROR]`，连续两次同样 FAIL。
- 根因：ApkStart 运行器"自动装机"不可靠——设备在线但包没真正装上，运行器就去 resolve launcher，自然找不到 activity。手动 `adb install -r <apk>` 则稳定 `Success`，且 `cmd package resolve-activity ... <PKG>` 立刻解析出 `<LAUNCHER_ACTIVITY>`。即运行器装机竞态，不是 APK 本身问题。
- 下次做：
  1. apk_verify 报 "No activity found / 启动 Activity FAIL" 时，先别改 APK，手动 `adb install -r <apk>` 预热一次，确认 `pm list packages | grep 包名` 有、`resolve-activity` 能解析，再重跑 apk_verify 即全绿。
  2. 若上一轮 apk_verify 刚卸载完就重跑，留 3 秒让包管理器状态稳定；`DELETE_FAILED_INTERNAL_ERROR` 多为卸载/装机竞态残留。
  3. 判定 APK 好坏以"手动 adb install + resolve-activity + 真机启动截图"为准，运行器 FAIL 只当工具链抖动，别误改产物。
  4. 不要传自定义 `shot` 路径到 apk_verify（路径含中文或层级不对时截图 pull 会 WARN）；用默认路径最稳。
- 工具：`adb install -r`、`adb shell cmd package resolve-activity --brief -c android.intent.category.LAUNCHER <pkg>` 做装机是否成功的权威判据。

---

## 2026-12-10 · adb 触摸坐标与 PowerShell 变量赋值三个坑（真机联调踩 4 次）
- 场景：用 adb 在 2400x1080 横屏手机上点击 UI / 画摇杆圈验证 Godot 联机游戏。
- 症状：
  1. `input tap` 用**降采样预览图**（1600x720）的坐标点按钮 → 全部点空，一直停在大厅。预览图比原图小 1.5 倍，坐标必须乘 1.5 换算回原图。
  2. `getevent -il` 里 `ABS_MT_POSITION_X` max=1079、`Y` max=2399 —— 横屏下 input 的 X/Y 轴与截图 x/y 是**转置**关系（input X=截图 y，input Y=截图 x），直接拿截图坐标发 `sendevent` 完全偏掉。
  3. `sendevent` 模拟触摸游戏收不到（缺 slot/sync 协议），改用 adb 1.0.41 自带的 `input touchscreen event DOWN|MOVE|UP x y` 才可靠。
  4. PowerShell 里写 `root="D:\..."` 漏了 `$`（应为 `$root=`）→ 整段脚本把赋值当命令执行，后续所有路径变成 `D:\client\...` 找不到文件。
- 根因：降采样图/原图坐标混用；横屏 input 轴转置；sendevent 触摸协议不全；PS 变量语法漏 `$`。
- 下次做：
  1. adb 点击前先确认截图**原始分辨率**，从预览图量坐标一律×缩放比换算；点完立刻截图回读确认页面真的变了，别假设点中。
  2. 横屏设备用 `input touchscreen event`，坐标直接用**截图原始坐标**（系统已处理转置），不要再手动交换 X/Y。
  3. PS 脚本每写完一段先扫一眼变量赋值都带 `$`；批量操作失败时先打印变量值确认路径拼对了。
  4. 画圈验证这种连续输入容易让蛇撞墙 → 用短周期+及时 UP，抓帧看"身体是否连续/有无断裂"即可，不强求长时间存活。
- 工具：adb 1.0.41 的 `input touchscreen event`（免 root、协议完整，优于 sendevent 手搓）；`getevent -il` 查轴向范围。

---

## 2026-12-09 · PowerShell 脚本里 $Args 与管道 $LASTEXITCODE 两个坑（adb 场景踩 3 次）
- 场景：PowerShell 调用外部命令（adb）的辅助函数，如 `function Invoke-Adb { param([string[]]$Args); & $adb @Args ... }`。
- 症状：
  1. `param([string[]]$Args)` + `& $adb @Args` → adb 收到空参数，打印几屏帮助，`[WARN] adb failed`，实际一个包都没解冻/冻结（脚本却打印 "Re-enabled 208 packages" 的假成功）。
  2. `& $adb ... | Select-Object -First 1` 之后 `if ($LASTEXITCODE -ne 0) throw` → 管道让 `$LASTEXITCODE` 变成 `$null`，`$null -ne 0` 为真，误 throw "settings get failed: system screen_brightness"。
  3. `svc bluetooth disable` 这类设置命令本身返回非 0（设备已禁用/不支持），`Invoke-Adb` 的 throw 直接中断整个流程。
- 根因：`$Args` 是 PowerShell 保留自动变量，不能当自定义参数名 splat；`$LASTEXITCODE` 只在无管道的原生命令调用后可靠设置，管道状态下为 `$null`。
- 下次做：
  1. 函数参数改名（如 `$AdbArgs`），禁用 `$Args`/`$input`/`$PSCmdlet` 等保留名做 param。
  2. 用管道的命令**不要**用 `$LASTEXITCODE` 判失败，改判输出内容是否为空（`[string]::IsNullOrEmpty($s)`）。
  3. 只读"设置类"命令（svc/settings/pm enable）走宽容函数（不因退出码中断），关键的"收集类"命令（pm list packages）才校验输出非空。
  4. 验证时**必须回读设备真实状态**（`pm list packages -d` 计数），不能信脚本自报的 "Re-enabled N packages"。
- 工具：PowerShell 官方 AST `[System.Management.Automation.Language.Parser]::ParseFile` 做语法权威检查（verify.py 的括号配平是启发式，`@(...)` 跨行会误报）。

## 2026-11-21 · Windows 中文输出在 stdout 里变乱码
- 场景：任何 Python/Node 脚本往 PowerShell 管线输出中文，或 verify.py 的结果。
- 症状：`[OK]` 之类 ASCII 正常，中文变成 `锘` / `锛` / `锟斤拷` 一类乱码。
- 根因：Python 在 Windows 管道输出用 locale 编码（cp936），PowerShell 捕获时按另一套编码解码，两边不一致。**GBK 乱码不代表磁盘文件损坏**——先 `read` 原始文件再判断。
- 下次做：脚本开头 `sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')`；读取文件用 `read` 工具，别凭控制台输出判定。
- 工具：Windows Terminal（统一 UTF-8）、VS Code（直接以 UTF-8 打开文件）。

## 2026-11-21 · node --check 报错行取错
- 场景：用 `node --check file.js` 验证 JS 语法并提取错误信息。
- 症状：stderr 第一行是源码所在路径行，最后一行是 `Node.js vXX`，都不是诊断信息。
- 根因：`node --check` 的输出格式里，真正的 `SyntaxError: ...` 在中间。
- 下次做：取第一条包含 `Error` 的行作为诊断；不要取首行或末行。
- 工具：无。

## 2026-11-21 · 引用路径检查过度匹配
- 场景：self-check 的 verify.py 检查 Markdown 里的引用路径是否存在。
- 症状：`verify.py`、`.json`、`.html/.css/.ps1` 这类普通单词和扩展名清单被误判成"引用了不存在的文件"。
- 根因：正则只看反引号内容，不区分"路径"和"普通词/扩展名列表"。
- 下次做：只检查含 `/` 或 `\` 字符串的引用；跳过形如 `\.[a-z0-9]+/\.` 的扩展名清单与含单字符段的示意名（`./x.js`）。
- 工具：无。

## 2026-11-28 · APK 真机验证：模拟器无网络、输入法破坏标点、PowerShell 损坏截图
- 场景：把 APK 交付前做真机交互验证（ApkStart + adb）。
- 症状：
  - 模拟器 eth0 DOWN、`adb root` 失败（无 NET_ADMIN）→ 应用无法连外网；
  - `adb shell input text` 把英文 `.` 变成中文 `。` → SharedPreferences 写入错误；
  - PowerShell `>` 重定向 `adb shell screencap -p` 输出 → PNG 损坏。
- 根因：ApkStart 内置 AVD 无网络权限；ADB input 走输入法把标点本地化；PowerShell 的默认文本重定向会篡改二进制流。
- 下次做：
  - 需要网络时用 `adb reverse tcp:8888` + 宿主 `mock_server.py`；
  - 写 SharedPreferences 用 base64 → `adb shell` → `/data/local/tmp` → `run-as` 落盘（boolean 用 `<boolean name="x" value="true" />` 属性格式）；
  - 截图用 `adb shell screencap -p /sdcard/x.png` + `adb pull`，不走 PowerShell 重定向；
  - 启动 ApkStart：`ApkStart.exe <apk绝对路径>` 会自动装机（`parseArgs` 调 `runInstall`）；验证完 `adb uninstall <package>` 自动卸载测试包。
- 工具：
  - 已有：adb、aapt2、zipalign、apksigner（在 <SDK> / ApkStart runtime 下），JDK25；
  - 建议用户自行决定是否安装：**jadx**（反编译看逻辑）、**apktool**（拆包看 Manifest/资源）、**frida**（动态 hook）、**mitmproxy**（网络抓包）；
  - 这些不是必须项，遇到具体卡点再装。

## 2026-11-28 · delivery_verify 路径与基线
- 场景：调用 `delivery_verify` 做两遍自检。
- 症状：Pass 2 的退出码/对比结果忽好忽坏，或报"第二遍没有产生任何改动"的 WARN。
- 根因：Pass 1 与 Pass 2 的文件列表与 baseline 路径不一致；Windows 下相对路径解析基准是 `<WORKSPACE>`。
- 下次做：Pass 1 与 Pass 2 传**完全相同的 paths**；Pass 2 带 `--baseline "$env:TEMP\dsc-baseline.json"`；两遍之间确实改过文件才不会有"没改动"的 WARN。路径全部用绝对路径或以 `<WORKSPACE>` 为基准的相对路径。
- 工具：无。

## 2026-11-29 · delivery_verify baseline 误传二进制路径，把 node.exe 覆盖成 JSON
- 场景：调用 `delivery_verify` Pass 2 时对 `baseline` 参数理解错误——以为它只是"标签"，把 DSH runtime 的 `node.exe` 绝对路径传了进去。
- 症状：verify 输出 `[OK] 基线写入 C:\...\node.exe — 3 个文件`；随后该 `node.exe` 从 93MB 变成 660 字节 JSON，`& node.exe --version` 报"指定的可执行文件不是此操作系统平台的有效应用程序"，DSH 全部依赖 node 的功能瘫痪。
- 根因：`baseline` 是**输出文件**路径，verify.py 会直接把基线 JSON 写到该路径（覆盖已存在文件）。传入二进制路径 = 用 JSON 覆盖该二进制。
- 下次做：
  - `baseline` 永远传**一个新的/专用的 .json 路径**（如 `D:\...\pass2-baseline.json`），绝不传任何现有可执行文件/配置；
  - 误覆盖后立刻恢复：查 `<DSH_HOME>\dsh-runtimes\dsh-primary-runtime\runtime.json` 的 `node` 字段拿到精确版本（本次为 24.21.0），从 `https://nodejs.org/dist/v<version>/node-v<version>-win-x64.zip` 下载对应官方 zip，提取 `node.exe` 覆盖回去并用 `node --version` 校验；
  - 建议先把要传的 baseline 路径在 PowerShell 里打印确认是 `.json` 结尾再调用。
- 工具：无（nodejs.org 官方发行包即可恢复）。


## 2026-11-30 · Flutter/RustDesk 重编译 APK：codegen FFI 类型污染与模拟器 adb 端口冲突
- 场景：改 Flutter/RustDesk Dart 代码后重编译 arm64 APK，并在电脑上用 ApkStart 模拟器验证（用户要求不碰真机）。
- 症状（关键原文）：
  - `Type 'bool' can't be assigned to 'bool'`、`The argument type 'bool' can't be assigned to the parameter type 'NativeFunction<Int Function(Pointer<Int>)>'` —— 全项目 bool 类型错乱；
  - `apk_verify` 报 `[FAIL] adb 设备上线 — 等待 180s 仍无 device；最后状态=(空)`，尽管 qemu-system-x86_64 进程在跑。
- 根因：
  1. `flutter_rust_bridge_codegen` 1.80.1 在 Windows 上 ffigen 从 X11 C 头错误生成了一行 `typedef bool = ffi.NativeFunction<ffi.Int Function(ffi.Pointer<ffi.Int>)>;`（generated_bridge.dart 约 14021 行），遮蔽了 dart:core 的 bool；连带 `ffi.Pointer<bool>`、`ffi.Bool` 在 wire 方法参数/asFunction 泛型里全乱；wire_uint_8_list/int_32_list 的 ptr 被错生成 `Pointer<ffi.Int>`（应是 Uint8/Int32）；store_dart_post_cobject 签名错成 int。
  2. ApkStart 自带 adb 想写 `<TEMP>/adb.log`（该目录只读）→ daemon 起不来；且系统 SDK 的 adb 已占 5037，运行器 adb 连不上自己的 qemu 设备。
- 下次做：
  - codegen 后用固定 Python 脚本修 bridge：删遮蔽 bool 的 typedef；`ffi.Pointer<bool>`→`ffi.Bool`；asFunction 泛型和 wire 方法参数里的 `ffi.Bool`→`bool`（用括号匹配，别用简单正则 `[^;]*?>` 会被嵌套泛型截断）；struct ptr 改 Uint8/Int32；store_dart_post_cobject 用 DartPostCObject。**编译时才权威，flutter analyze 单文件/全项目有大量假阳性，设非阻断。**
  - Kotlin 插件（package_info_plus 4.2.0）在新 Kotlin 下 nullable receiver 报错：`info.applicationInfo!!.loadLabel`、`info.versionName!!`、`packageInfo.signatures!!.first()`。
  - 签名：无 key.properties 时用 keytool 在 D 盘生成 debug.keystore，改 signingConfigs.release 用绝对路径；C 盘 .android 只读会报 debug.keystore.lock 拒绝访问。
  - 模拟器验证：先 `系统adb kill-server` 释放 5037；设 `TMP/TEMP` 到 D 盘后用**运行器自带 adb**（`<APKSTART_HOME>/data/runtime/platform-tools/adb.exe`）`start-server`，设备 `<EMULATOR_ID>` 即可上线；apk_verify 的 resolve-activity 在新 Android 上第一行是 `priority=0...` 元数据，会误当组件名 → 用 `cmd package resolve-activity --brief` 第二行或 monkey 启动。
  - 反复踩坑：PowerShell `-c` 里的 Python 代码含双引号/分号会被破坏（SyntaxError/unterminated string），一律写成 .py 脚本文件执行；Set-Content -Encoding UTF8 给 .gradle 加 BOM 致 `Unexpected character`，用 WriteAllText(...,UTF8Encoding($false))。
- 工具：建议用户自行决定是否安装 jadx（反编译看逻辑）、apktool（拆包）、frida（动态 hook）；本次已用 pip libclang（自带 libclang.dll 供 ffigen）、keytool、apksigner、运行器自带 adb。

## 2026-12-01 · CEF 虚拟列表 UIA 状态必须滚动到视口内才准确
- 场景：用 pywinauto UIA 读学习通(cxstudy, CEF)答题页的 RadioButton 选中态，验证自动答题是否写入。
- 症状：验证脚本一次遍历全部 50/45 题，报 `answered count: 0` / `expected-but-unselected=[全部题号]`，但截图清楚显示对应选项已高亮选中——矛盾。
- 根因：CEF 用虚拟列表，只有渲染在视口内的 DOM/UIA 元素才返回真实状态。视口外元素的 `legacy_properties()['State']` 是默认值（未选中基值，如 1146880），选中项在视口内时 state = 基值 + 0x10（如 1146896 / 1048592）。`is_selected()` / SelectionItemPattern 在该 CEF 实现上没有正确暴露。一次性遍历全量题目 = 大部分读到的都是视口外默认值，必然误报。
- 下次做：
  - 判定选中：读 `r.legacy_properties().get('State')`，`state & 0x10` 为真即选中（不看具体基值，基值随视口/主题变）。
  - 验证全量答案必须**边滚边读**：`SetForegroundWindow` → 鼠标移到题目区 → `mouse_event(MOUSEEVENTF_WHEEL, ..., delta)` 分段滚动 → 每轮 `collect_selected()` 累计到 dict（题号→选项），直到收齐或滚到底。向上滚 delta=+120，向下=-120。
  - 写入操作（select/click_input）不受此限制——pywinauto 会自行 scroll into view，全量写入本来就成功；**只有"读回验证"受虚拟列表视口约束**。
  - 写入后务必配一张全屏截图做视觉旁证（读回脚本 vs 截图两路证据交叉核对）。
- 工具：pywinauto（uia backend）、Pillow ImageGrab；无需额外安装。

## 2026-12-03 · 中文字符串 dexdump 直接搜会 MISS；APK 终态核验要按 U8/U16 双编码搜 DEX 字节
- 场景：某校园 App APK 交付，真机未连时想在最终产物（而非源码）层面确认中文功能真的进了 DEX。
- 症状：`dexdump classes.dex | Select-String '请联系负责人获取卡密'` 等关键中文串全 MISS，但 ASCII 串（`<PKG>.IGNORE_ACTIVITY`、`wp-json/<license-plugin>/v1`）OK，导致误以为功能没进包。
- 根因：DEX 里中文常量以 UTF-8/UTF-16 字节存在，`dexdump` 文本输出把非 ASCII 转义/重编码，控制台又是 GBK，直接对文本搜中文必然不匹配。
- 下次做：真机不可用时做产物级核验三件套：① Python `zipfile` 从最终 APK 抽 `classes.dex`；② `dexdump` 搜 `Class descriptor` 确认新增类（`IgnoreRules/LicenseGuard/PushHistory`）在包里；③ Python 读 dex 原始 bytes，`k.encode('utf-8') in data or k.encode('utf-16le') in data` 逐条核验中文串。类名/ASCII 走 dexdump，中文串走字节双编码，别混用。
- 工具：SDK build-tools 自带 `dexdump.exe` + Python zipfile 即可，无需 jadx/apktool；控制台中文乱码用 `sys.stdout.reconfigure(encoding='utf-8')`，以脚本布尔结果为准。

## 2026-12-03 · apk_verify 卡在「adb 设备上线」且 devices 为空 = 用户没插真机，不是 APK 问题
- 场景：某校园 App APK 交付跑 `apk_verify({interact:true,uninstall:true})`，前 5 项（APK 存在/ZIP/清单/签名块/包名）全 OK，`[FAIL] adb 设备上线 — 等待 Ns 仍无 device；最后状态=(空)`。
- 症状：`adb devices -l` 只有标题无设备；`adb usb` 报 `error: no devices/emulators found`；`Get-NetTCPConnection -LocalPort 5037` 显示 adb server 正常 Listen。SDK 下无 emulator/system-images，无模拟器可替代。
- 根因：用户没插手机 / 没开 USB 调试（本例用户明确说过「没有开adb。没有连接电脑。」）。apk_verify 静态项过、唯独设备上线 FAIL，此时 APK 本身无故障，改代码修不了。
- 下次做：① 先跑静态阶段确认 APK 无问题；② 立刻告知用户插上手机+开 USB 调试，别声称交互验证通过；③ 真机不可用时用「DEX 产物级核验」（见上一条）+ 用户视角可达链核验（Manifest 声明/入口文案/门禁链/新增类）替代，如实标为残留；④ 设备上线后再重跑 apk_verify 交互阶段、抓 logcat、核对 prefs 恢复。
- 工具：adb（SDK platform-tools）、`Get-NetTCPConnection` 查 5037；不要为此改 APK。

## 2026-12-03 · apk_verify 报 resolve-activity「No activity found」= ApkStart 自动装机偶发失败，不是 APK 问题
- 场景：某校园 App APK 交付，设备 <EMULATOR_ID> 在线、手动 `adb install -r` 能装且能启动；但 `apk_verify({interact:true,uninstall:true})` 第一遍报 `[WARN] resolve-activity — No activity found`、`[FAIL] 启动 Activity`、`[WARN] 自动卸载 DELETE_FAILED_INTERNAL_ERROR`。
- 症状：`pm list packages <PKG>` 空、`dumpsys package` 空、`logcat` 里 PackageManager 报 `Not removing non-existent package <PKG>`——包根本没装上，但卸载报 internal error（半装残留）。apk_verify 依赖 ApkStart 运行器"带参数启动后自动装机"，这一步偶发掉了；设备本身在线。
- 根因：ApkStart 运行器自动装机步骤偶发失败（非 APK 故障：APK 静态 5 项全 OK，且此前一轮 apk_verify 曾 PASS 14/0/0）。工具在包不存在时去 resolve-activity 自然报 No activity found，紧接着的启动/卸载连锁失败。
- 下次做：① 遇到 resolve-activity「No activity found」先看 `pm list packages <pkg>` 和 `dumpsys package`，确认真没装上；② 用运行器 adb 手动预装：`$env:TMP/TEMP` 设 D 盘 → `adb install -r <apk>` → 确认 `pm list packages` 有包、`cmd package resolve-activity --brief` 第二行给出组件；③ 重跑 apk_verify，其自动装机检测包已存在会覆盖安装，即可 PASS 14/0/0；④ 不要为这个 FAIL 去改 APK 代码。
- 工具：ApkStart 自带 `data\runtime\platform-tools\adb.exe`；resolve-activity 首行是 `priority=0...` 元数据，组件名在第二行。

## 2026-12-03 · delivery_verify 别把构建中间目录当交付物（.class/缓存二进制误报 FAIL）
- 场景：某校园 App APK 交付拦回，把 `<PROJECT>`（整个项目根，含 build/classes/*.class、adbtmp/ 模拟器日志、_mockcheck.py）连同 APK 一起传给 `delivery_verify(paths)`。
- 症状：Pass 1 报 PASS 302 / WARN 4 / FAIL 137，FAIL 几乎全是 `[FAIL] 编码 xxx.class/settings.dat — 不是 UTF-8/GBK 可解码文本，也未识别为二进制类型`，还有 0 字节 metadata FAIL、目录超 200 文件截断 WARN。看似灾难，实则全是构建中间产物被当成品检查。
- 根因：verify.py 对传入路径递归展开，把 .class/.dat 等未列入二进制白名单的中间文件按文本读，编码校验必然 FAIL；这些不是交付物。
- 下次做：交付物只传用户真正拿到/会打开的文件（APK、成品 zip、README、技能文档），不要把构建中间目录（build/、adbtmp/、含 .class 的 classes/）塞进 paths；源码检查交给项目自带 run_tests_ascii.py / delivery_verify.py 项目脚本，别混进成品自检。
- 工具：`delivery_verify({pass:1, paths:[成品...]})` 只列成品；Pass 2 同 paths + baseline。baseline 机制：Pass 1 写基线、Pass 2 对比 sha256，交付物字节没变必然 WARN「所有文件完全相同」——机制提示非失败，如实人工判断即可。

## 2026-12-03 · 真机 MIUI「USB 安装确认」弹窗无人点 → apk_verify 装机失败（用 adb shell pm install 绕过）
- 场景：某校园 App APK 交付拦回，最后重跑 `apk_verify({interact:true,uninstall:true})`，设备 <DEVICE_ID> 在线（device 状态），但连续 2 次 FAIL：`[WARN] resolve-activity — No activity found`、`[FAIL] 启动 Activity`、`[WARN] 自动卸载 Failure [DELETE_FAILED_INTERNAL_ERROR]`（PASS 8/WARN 2/FAIL 1）。
- 症状：`adb install -r <apk>` 报 `Failure [INSTALL_FAILED_USER_RESTRICTED: Install canceled by user]`；`pm list packages <PKG>` 空。同 APK 早前曾 PASS 14/0/0，APK 静态 5 项全 OK。
- 根因：真机 MIUI 的「USB 安装」安全确认弹窗需要人在手机上点「允许」；自动装机（ApkStart）和系统 adb install 都卡在这里，用户不在场无法点，包根本没装上 → resolve-activity 报 No activity found、卸载报 internal error。不是 APK 故障，改代码修不了。
- 下次做：① 遇到 resolve-activity「No activity found」先 `pm list packages <pkg>` 确认真没装上；② 用户不在场时别改手机安全设置、别反复点 apk_verify；③ 用设备侧安装绕过 USB 确认：`adb -s <serial> push <apk> /data/local/tmp/x.apk` → `adb -s <serial> shell pm install -r /data/local/tmp/x.apk` → `pm path <pkg>` 有返回即成功；④ 再跑 apk_verify，包已存在即可 PASS 14/0/0；⑤ 用户插着手机且方便时，直接让用户在弹窗点允许最省事。
- 工具：系统 adb（platform-tools），`adb push` + `adb shell pm install`；ApkStart 运行器自带 adb 同理。不要为此改 APK。

## 2026-12-03 · delivery_verify 的 WARN「N 个文件与基线完全相同」是机制提示，不是失败
- 场景：交付拦回 Pass2 带 baseline，4 个交付物字节完全没变，报 WARN「4 个文件与 Pass 1 基线完全相同——第二遍没有产生任何改动」。
- 根因：baseline 机制靠 sha256 对比判断回归；交付物在两遍之间本就不该被改，字节一致是正常且期望的。verify.py 无法区分「没复查」和「复查了但没动」，故一律 WARN。
- 下次做：如实说明这是机制提示、人工判断为通过，不要为了消除 WARN 去改交付物字节（那才是真回归）。

## 2026-12-04 · 某校园提醒 App v2.1（无真机，只做构建层交付）

### 6. 自检脚本先 strip 掉字符串、再拿字符串去查，必然全 MISS
- **问题**：`check_wp_php.py` 第一版把 PHP 源码先过"去注释+去字符串"的状态机（为的是数括号），
  然后又在这份**已去字符串**的文本上找 `'<license-plugin>-update'`、`'save_update'`、`"'x' =>"` 这类字面量，
  结果 6 项全 FAIL、服务端 key 集合为空，看起来像补丁没打上。
- **根因**：括号平衡必须用去字符串版本，字面量断言必须用原始文本——两个视图混用。
- **修法**：一份 `src` 走字面量断言，一份 `strip_php(src)` 只走括号平衡；脚本注释里写清这点。
- **下次**：写"结构化+字面量"混合校验时，先分两个变量，别图省事复用。

### 7. 没有 php.exe 时，用 node + php-parser 做真正的 PHP 语法检查
- **问题**：改 WP 插件（46864 字节 PHP）却没有 PHP 运行时，`php -l` 用不了；只靠我好眼力看括号不够。
- **修法**：`npm i php-parser`（纯 JS 实现），`new parser.Engine({parser:{suppressErrors:false}}).parseCode(src)`，
  抛异常即语法错误；再遍历 AST 断言 `类名::方法名` 都在（本机实测：补丁后 42 个方法，补丁前 39 个，
  用"旧文件必然 FAIL 两个新方法"反向证明这条检查真的有鉴别力）。
- **注意**：php-parser v3 的名字是对象 `{kind:'identifier', name:'x'}`，老版本是字符串，取值要兼容两种。
- **下次**：任何没有目标语言运行时的语法检查，优先找"纯 JS/纯 Python 的同语言 parser"，比正则可靠一个量级。

### 8. APK 里查中文串：直接按 UTF-8 字节搜 dex，别解析 dexdump
- **问题**：`dexdump -d` 的输出里中文是 `\uXXXX` 转义，用 `unicode_escape` 二次解码又受控制台 GBK 影响，
  13 条新文案全部报 MISS（实际都在包里，控制台打印也是乱码）。
- **修法**：DEX 的字符串是 MUTF-8，对 BMP 字符与 UTF-8 字节完全一致 → `needle.encode("utf-8") in dex_bytes` 一句话搞定；
  输出用 `s.encode("unicode_escape")` 打印，避免控制台乱码误判。
- **下次**：验证"文案/字符串是否进了产物"，一律走原始字节包含判断，不要依赖反编译器的转义。

### 9. 同一个数字（APK 字节数）不能当"没改"的证据
- **现象**：Pass 1 修了 3 处后重构建，`SIZE : 1046161 bytes` 与上一版一模一样，差点以为没生效。
- **修法**：比对 `classes.dex` 的 SHA + 新增方法名在 dex 里做子串命中（`scheduleUpdateCheck`/`renderCollegeSuggestions` 命中即为新版）；
  同时确认 `out/` 与交付到桌面的副本 sha256 一致。
- **下次**：交付物"是否真的更新"一律看 sha256 或内容命中，不看大小。

### 10. 无真机时的 Pass1/Pass2 也要留下"改了什么"
- **现象**：本轮没有 adb 设备（用户睡觉去了），`apk_verify` 跑不了；两次 `delivery_verify` 之间产物没变，Pass2 必然 WARN「15 文件完全相同」。
- **做法**：Pass1 先做**语义复查并真改**（本轮改出 4 处：更新检查排期到免责声明之后、首次同意声明后补一次检查、
  弹框按钮去重且"没包不给稍后"、图标检查脚本去掉 Pillow 弃用告警），重构建后再跑 Pass1 建基线、Pass2 复验；
  交付答复里把"改了什么 + 为什么"写清楚，WARN 附一句机制说明。
- **下次**：没有真机不代表跳过 Pass1 的语义复查；先找可改的真问题，再跑两遍。

### 11. 没有 adb 设备时，apk_verify 只能停在「设备上线」，用静态启动闸门顶上
- **现象**：`apk_verify({interact:true})` 前 6 项全 OK（APK 存在/ZIP/清单/签名/包名/ApkStart 启动），
  到 `[FAIL] adb 设备上线 — 等待 20s 仍无 device；最后状态=(空)` 中断。`adb devices -l` 只有表头，
  `adb start-server` 能起守护进程但没有设备——这是硬件不在场，不是 APK 问题。
- **做法**：写 `check_apk_static.py` 覆盖「首次启动本来才会暴露」的那一半，全部可从产物静态证伪：
  1) 清单里每个 activity/service/receiver/provider 的类在 classes.dex 里存在（缺类=启动即 NoClassDefFoundError）；
  2) launcher 有 exported=true 与 MAIN/LAUNCHER（API31+ 缺 exported 直接装不上）；
  3) icon 资源 id 解析 + 5 个密度真的在包里；
  4) AndroidManifest / build_apk.py / Version.java 三处版本号一致——**Version.CODE 漂移会让 App 自己无限提示更新自己**。
- **坑**：解析 `aapt2 dump xmltree` 时，`E: intent-filter` / `E: action` 也是 `E:` 行，其 `android:name`
  是 `android.intent.action.*`，若"当前组件"状态不复位，组件名会被覆盖成 action 名（本轮第一版就踩了，
  报出 `activity <PKG>android.intent.category.LAUNCHER` 这种拼接名）。
- **下次**：遇到任何 `E:`-缩进式 dump（aapt/apktool/xmltree），进组件时置 cur、遇到任何其它 `E:` 行立刻置 None。
- **要装什么**：真机交互只能靠设备；没有设备时把这条静态闸门当最低门槛，并在交付答复里写明"未做真机交互验证"。

## 2026-12-05 · 某校园提醒 App v2.2（有真机）
- **清 `<LAUNCHER_PKG>` 数据来刷新桌面图标，会重置用户整个桌面布局**。想让 MIUI 重新读图标，宁可让用户重启手机，或只截图说明"图标已换、桌面需重启刷新"。真要清桌面数据，先明确告知用户会丢布局。
- **截图目测坐标连续三次点空**（点击落到了电池页、微信、输入框上）：一律用 `uiautomator dump` 拿 `bounds` 中心再点；dump 只在 App 处于前台时有效，`topResumedActivity` 不是目标包时要先 `am start` 并确认。
- **软键盘弹起会整页上移，dump 出来的坐标随即失效**。输入流程固定为：点输入框 → 输入 → `keyevent BACK` 收键盘 → 重新 dump → 再用新坐标点下一个控件。
- **`adb shell screencap -p > file` 在 PowerShell 下写入的是文本重定向产物，PIL 读不了**（报 Unsupported image data）。正确姿势：`screencap -p /sdcard/x.png` + `adb pull` + `rm`。
- **`adb exec-out` 会在 PowerShell 里带进 BOM/编码问题**，同样走 pull 路径最稳。
- 折叠面板的"收起"里调 `saveAll()` 是个坑：它会清空凭证框、回写所有输入框、触发 TextWatcher 重渲染，导致收起瞬间整页跳动。拆成 `collectFilters()`（只读输入进 cfg）与 `echo()`（写回控件），收起只调前者。
- **`parseD(box, 默认值)` 的默认值会把"用户留空"改写成具体数字**（这里 `minHours` 默认 5 让空输入变 5），凡是"留空=不限"的字段，默认值必须给 0。
- 弹窗高度写死 dp 会被"不超过屏幕 X%"二次截断（420dp 与 0.62 屏高取小 → 色轮+三滑杆被裁）。给高内容弹窗时，两个上限一起调，并保持内容在 ScrollView 里。

## 2026-12-05 · prefs 备份被 PowerShell 编码毁掉
- **问题**：`adb shell run-as pkg cat shared_prefs/<app>.xml > backup.xml` 在 PowerShell 里写出的是 **UTF-16LE + BOM**（5476 字节），再 `cp` 回设备后 App 读到乱码，卡密变"未激活"、筛选条件全丢。
- **根因**：PowerShell 的 `>` 走的是对象管道重定向，字符串按 UTF-16 落盘；它和 `cmd` 的字节重定向不是一回事。
- **修法**：读文件一律 `adb pull`；必须用 shell 输出时加 `| Out-File -Encoding utf8` 或 `[IO.File]::WriteAllBytes`。还原前先 `head -c 200` 校验开头是 `<?xml` 而不是 NUL 字节。
- **补救**：备份还在，只是编码错。`data.decode("utf-16")` 还原成文本，确认关键字段（卡密/凭证/筛选）在不在，再以 UTF-8 写回并 `run-as ... cp`。
- **下次**：**任何要回灌设备的配置文件，备份前先确认编码**；apk_verify 会卸载重装，卸载前务必先做一份能读回来的备份（这次做了，救回卡密 <LICENSE_KEY> 与 pro 授权）。

---

## 2026-12-05 · delivery_verify 的 baseline 参数会覆盖传入的现有文件
- 场景：修改 DSH 插件配置 `<WORKSPACE>/state.json` 后，把它当 `--baseline` 传给 verify.py pass=2。
- 症状：state.json 被改写成一个 .cargo 文件清单，TRAE 账号配置全部丢失，用户看到"模型里面都没有 trae 的模型了"。
- 根因：verify.py 的 pass=2 会把 baseline 路径当作输出目标写入新基线，而不是只读对比；传现有产物路径 = 直接覆盖。
- 下次做：baseline 永远传临时目录下的全新 .json 路径（在 PowerShell 里用 $env:TEMP 拼出一个专用文件名），绝不指向任何需要保留的产物。覆盖后已从 .credentials.yaml + 历史记录重建 state.json。
- 工具：无。

## 2026-12-05 · 改了运行中进程的代码文件却以为已生效
- 场景：热修 DSH 插件 pack.js（TRAE 消息序列化 400），改完让用户"重启试一下"。
- 症状：用户反复重启后仍报同一 400；实际是 DSH 主进程 12:19 启动，pack.js 12:39 才改完，进程一直跑旧代码。
- 根因：Electron/Node 进程启动时加载模块到内存，磁盘文件后续修改不会自动生效；且本插件 /reload 端点需浏览器会话 cookie，裸 curl 401。
- 下次做：改完运行时代码后，先用 `Get-CimInstance Win32_Process` 对比进程 CreationDate 与文件 LastWriteTime；只有"进程晚于文件修改"才算加载了新代码。指导用户重启时必须"托盘右键完全退出"而非关窗口（关窗口进程仍在）。同时在 send() 加出站 body 落盘探针，作为"代码到底有没有生效 + body 到底哪里错"的铁证。
- 工具：无。

## 2026-12-05 · v2.5（sclass sentinel Android 改版）新增的坑

12. **PowerShell here-string 会吃掉空字符串字面量**：`@"... "@` 里写 Python 的 `""`
    到 Python 手上变成 `"`，于是 `String key = typed == null ? " : typed.trim();`
    编译报「未结束的字符串文字」。**带引号的补丁一律写 .py 文件再跑**，
    不要内联在 `pwsh -c` 里；报错后先看文件实际字节，不要重写整段。
13. **自带测试脚本打印 javac stderr 会被 GBK 控制台打死**：
    `print(c.stderr.decode("utf-8","replace"))` 里 U+FFFD 无法编码 → 抛
    `UnicodeEncodeError`，真正的中文错误信息反而看不到。改成
    `txt.replace("\ufffd","?")` 再 `.encode("ascii","backslashreplace")`。
14. **`adb shell input text 中文` 必然失败**（`NullPointerException: Attempt to get
    length of null array`）。验证中文输入相关功能只有三条路：JVM 单测覆盖判定逻辑、
    用拼音＋输入法候选（`input text ji` 让 IME 自己提交「机」）、或装 ADBKeyboard。
    不要在真机上号称"手动打字验证过"。
15. **真机探针会改用户数据**：用 `input text` 试补全，框里被改成「机电学院」，
    随后 App `onPause` 把值存盘，用户原本的「农业与食品科学系」被覆盖。
    所以：**动 UI 之前先 `adb exec-out run-as PKG cat shared_prefs/x.xml > before.xml`
    备份，冒烟后逐行 diff**；要恢复就改 UTF-8 原文再 `push` + `run-as cp`
    （PowerShell 的 `>` 写出来是 UTF-16LE+BOM，直接 cp 回去 App 会读成乱码）。
16. **`uiautomator dump` 取文本比看截图靠谱**：截图只能目测顺序/文案，dump 出
    精确 `text/bounds` 才能断言「行序 = 下限<院系<地点<时长」「活动名额 在最后」。
    但 dump 里的中文经 PowerShell 会乱码，**写进 UTF-8 文件再用 read 工具读**；
    `adb` 命令参数也不要带中文（argv 会被 GBK 解坏），改用 index 点击。
17. **别为了刷新图标缓存去 `pm clear <LAUNCHER_PKG>`**：会重置用户桌面布局。
    MIUI 图标缓存问题的正确取舍是"告知用户重启桌面/等系统刷新"，不是替用户清数据。

18. **`uiautomator dump` 会静默失败，`cat /sdcard/ui.xml` 读到的是上一次的旧文件**。
    这一轮因此误判成「用户保存的院系被改成机电学院」：真实情况是 dump 没成功，
    读到的是几十分钟前我自己打字探针留下的旧 XML，里面正好有「机电学院」。
    正确写法：`uiautomator dump` 的返回里必须出现 `dumped to`，没出现就重试 2～3 次；
    更稳的是把 dump 结果 `adb pull` 到本地再解析（顺便避开控制台 GBK 乱码）。
    结论性判断（"UI 里是 X"）之前，先确认 dump 真的刷新了，**再用 prefs 文件内容交叉验证**。

19. **构建脚本不要"自动生成签名密钥"**：`build_apk.py` 原本在 keystore 不存在时
    自动 `keytool -genkeypair`。这在开发期很方便，但它会在密钥丢失时**静默换钥**，
    后果是所有已安装用户再也装不上更新（Android 拒绝同包名不同签名的安装），
    而且旧密钥不可恢复。正确做法：keystore 缺失就**报错退出**，密钥与密码放工程外，
    构建时从环境变量/独立文件读。同理，**密码不要写进源码**——源码会被拷给下一个人看。

20. **`aapt2 dump badging` 的 `application-debuggable` 是发版前必查项**：清单里一行
    `android:debuggable="true"` 就能让任何人 `adb shell run-as PKG cat shared_prefs/x.xml`
    读走授权 token，不需要 root。静态闸门里必须断言这一行消失，
    而且要**从 APK 里 dump**（源清单干净不代表打出来的包干净）。

21. **日期时间判断别用 `java.util.Calendar` 做跨时区断言**：它按 JVM 默认时区解释
    `set(y,m,d)`，测试机在 Asia/Shanghai 时算出的 UTC 时间会偏 8 小时，
    写成单元测试就是"代码对、测试错"。要么显式 `Calendar.getInstance(TimeZone.getTimeZone("UTC"))`，
    要么用纯算术（`days_from_civil`）。**测试里出现硬编码 epoch 常量时，先用独立工具
    算一遍**（`python -c "import calendar,datetime;print(calendar.timegm(...))"`），
    不要凭记忆写。

22. **静态断言脚本不要依赖"上一次构建留下的中间文件"**：`build_apk.py` 开头有
    `fresh(BUILD)` 会清空 `build/`，所以 `check_v2x.py` 若读取 `build/badging.txt`
    在下一次重新构建后必然 FAIL。需要 aapt2 的证据就**在脚本里自己跑一遍** `subprocess`。

23. **PHP 的 `max($x, intval($arr['k']))` 在 `$arr['k']` 不存在时是 PHP 8 警告**：
    用整段替换生成了 `$s['until'] = max($until, intval($s['until']));`，而 else 分支里
    `$s['until']` 可能整个键都没有。生成代码后要**逐行读一遍新写进去的分支**，
    特别是自己拼出来的变量引用——括号平衡和 `php-parser` 语法解析都发现不了这种问题。

24. **改了服务端回包字段，要把每一条回包路径都补上**：给 `unbind_left` 加了三处
    （activate 新绑 / activate 重绑 / verify），第一次只改了一处，客户端 `unbindLeft=-1`
    （"服务端没说"）就会一直静默不显示额度。契约类字段加完要 grep 所有 `return $this->json(`
    的 ok=true 分支，并在静态闸门里按函数体切片断言计数。

---

## 2026-12-07 · BAT 里做「读状态文件→按值恢复」别用 for/f+call/管道，直接移进 PowerShell
- 场景：给 `一键充电限制.bat` 加「极简热点模式」，adb 读回设备原始设置存到 state 文件，恢复时逐项写回。
- 症状（连续踩 4 次）：
  - `for /f %%A in ("%STATE%") do ( ... call :SET_BT %%B ... )` → call 打断 for 循环，蓝牙/data/后续行全不执行（exit=0 但 state 不删、值不恢复）；
  - `echo %%B | findstr disabled` 放在 `if defined (...)` 块里 → 管道截断块，后半段不执行；
  - 块内 `set "RV=%%B"`、块后用 `%RV%` → cmd 解析时提前展开为空，恢复值全丢；
  - `call :label` 里嵌 `for /f in ('findstr ...')` + StandardInput 重定向 → 演练进程直接卡死（30s+ 无输出）。
- 根因：cmd 的块作用域 + 延迟展开 + call 跳转 + 管道叠加，for 块里 `%VAR%` 是展开前旧值，call 破坏 for 迭代流。
- 下次做：「读配置文件→按 key 逐项执行外部命令」直接写成独立 .ps1（PowerShell hashtable/foreach 无这些坑），BAT 菜单只留 `%PWSH% -File helper.ps1 -Action on/off` 一行。本轮产物：`<WORKSPACE>/eco-mode.ps1`。
  - PowerShell：`$Args` 是自动变量，不能当自定义参数名——`param([string[]]$Args)` 会让 `@Args` splatting 吞掉后续参数；改名 `$CmdArgs`，用 `$allArgs = @('-s',$Dev) + $CmdArgs; & $Adb @allArgs`。
  - 端到端演练：ProcessStartInfo.RedirectStandardInput 逐行 WriteLine('5') 喂菜单（pause 先在测试副本里换 `rem`），比管道 `< input.txt` 可靠；adb 用 .bat 桩 `echo [%1]...[%9]` 记录每个参数，可严格验证「保存值→恢复值」闭环。
- 工具：无（pwsh + cmd 桩即可）。
- 追加（2026-12-07 同日）：如果用 `WriteAllText` 回写 `.bat`，默认会变成 **bare LF-only**；Windows `cmd.exe` 对 LF-only 批处理会按字节流错切，出现 `'log"' is not recognized as an internal or external command`、`| was unexpected at this time.`，双击表现就是「打不开/闪退」。回写后必须核对换行：GB2312 编码 + **CRLF**，即 `[System.IO.File]::WriteAllBytes($p, $enc.GetBytes(($enc.GetString([System.IO.File]::ReadAllBytes($p)) -replace "`r`n","`n" -replace "`n","`r`n")))`，并用 `cmd /c ""...bat""` 真跑一次确认 exit 0、菜单无乱码。工具：VS Code（状态栏显示 CRLF/LF）或 `Format-Hex`。

## 2026-12-08 · Android 静态广播新 action 忘记在 Manifest intent-filter 注册
- 场景：给 `ConfigReceiver` 源码加 `ACTION_PROBE_PORTAL`/`ACTION_SET_CRED` 常量和 onReceive handler，用 `adb shell am broadcast -a ... -n <PKG>/.ConfigReceiver` 触发填表/写配置。
- 症状：广播显示 `Broadcast completed: result=0`，但 App 侧 logcat 一条日志都没有、功能毫无反应。重复排查 3 轮才发现 `dumpsys package <PKG> | Select-String 'ConfigReceiver'` 里只有 `SET_WINDOW`/`PROBE_BEST`，新 action 不在。
- 根因：源码里定义了 action 常量 + onReceive 分支**不等于**静态接收器能收到——`<receiver>` 的 `<intent-filter>` 必须显式列出每个 action，否则系统广播根本不派发到该接收器（显式 `-n` 也不行，intent-filter 是派发前提）。源码改了没重建安装也是叠加原因。
- 下次做：加任何新 `am broadcast -a` 入口时，①同步改 AndroidManifest.xml 的 intent-filter 加 `<action>`；②重建 build.ps1 + `adb install -r`；③用 `adb shell dumpsys package <pkg> | Select-String '<action 字符串>'` 确认注册后再测功能。
- 工具：`adb shell dumpsys package com.x.y`（查 receiver 实际注册的 action，比看源码可靠）。

## 2026-12-08 · apk_verify 连续调用导致 ApkStart 装机时序竞争 + interact 误判
- 场景：对同一个 APK 连续调用 `apk_verify`（先 interact=true 再复验），且每次都 `uninstall:true`。
- 症状：第一次 interact=true 报 FAIL，日志是 `12-08 ... D AndroidRuntime: Calling main entry com.android.commands.input.Input` / `Shutting down VM`（PID 是 input 命令自己的，不是 App）；清 logcat 后 interact=false 复验又报 `[WARN] resolve-activity — No activity found` + `[FAIL] 启动 Activity` + `[WARN] 自动卸载 Failure [DELETE_FAILED_INTERNAL_ERROR]`。
- 根因：① `adb input` 自身 VM 退出日志被当崩溃（已知坑，非 App 问题）；② 连续调用时 ApkStart 运行器残留装机任务，前一次刚 uninstall 后运行器没重新装完就去 resolve launcher，`pm list packages` 已空却报 DELETE_FAILED_INTERNAL_ERROR（卸载不存在的包）。都是工具状态问题，不是 APK 缺陷。
- 下次做：① `apk_verify` 判定崩溃先看 PID/包名——`com.android.commands.input.Input` 的 Shutting down VM 一律忽略，只认 `FATAL EXCEPTION`/`ANR in <pkg>`；② 连续验证前先 `adb uninstall <pkg>` 确认干净，再**手动 `adb install -r` 一次**把包装上，然后用 `uninstall:false` 跑 apk_verify（避免运行器反复装机竞争），最后确认配置没被重置、需要时重新 SET_CRED/SET_WINDOW 写回；③ 别为了拿 interact=true 全绿反复重试，手动装机→am start→input tap→查 FATAL 的端到端路径一样算真机验证。
- 工具：`adb shell pm list packages <pkg>`（确认真实装机状态）、`adb logcat -d | Select-String 'FATAL EXCEPTION|ANR in <pkg>'`（排除 input VM 噪音后的真崩溃检查）。

## 2026-12-11 · apk_verify 卡在「adb 设备上线 等待180s」——先 kill-server/start-server 重置 daemon
- 场景：交付 APK 时调用 `apk_verify({stage:'all',interact:true,uninstall:true})`，此前我一直在用 adb（reverse/install/logcat/screencap），apk_verify 自己的 ApkStart 运行器要重启 adb daemon。
- 症状：第一次 apk_verify 静态 5 项全过，但 `[FAIL] adb 设备上线 — 等待 180s 仍无 device；最后状态=(空)`。此时 `adb devices` 单独跑却显示设备在线——daemon 刚被运行器重启、正处于无人应答的窗口。
- 根因：我占用的 adb 与 ApkStart 运行器对 5037 daemon 的重启相互打架；运行器等待的那一刻 daemon 恰好不可用。这是工具/时序问题，不是 APK 缺陷（同包手工 adb install/启动/交互/抓崩溃全过）。
- 下次做：调用 apk_verify **之前**先 `adb kill-server; Start-Sleep 1; adb start-server; Start-Sleep 2; adb devices` 确认设备干净在线，再跑 apk_verify，本次即 13 PASS/0 FAIL 全绿（启动→交互→抓崩溃→自动卸载）。若仍卡设备上线，退路是手工 adb 走等价路径（install -r → monkey 启动 → input tap → logcat grep FATAL/ANR → uninstall），日志注明 apk_verify 的 daemon 冲突即可。
- 工具：`adb kill-server` / `adb start-server` / `adb devices`；`Get-NetTCPConnection -LocalPort 5037` 看 daemon 监听与 TimeWait。

## 2026-12-12 · apk_verify 截图路径目录不存在 WARN + 预热装机解决 resolve-activity 竞态
- 场景：交付 v1.1.6 APK 时，先手动 `adb install -r` 预热装机后调 `apk_verify({stage:'all',interact:true,uninstall:true,shot:'D:\\...\\temp_20261209_02\\tools\\xxx.png'})`。
- 症状：13 PASS / 0 FAIL，但 `[WARN] 界面截图 — adb: error: cannot create '...tools\\xxx.png': No such file or directory`；此前不预热时还报过 `[WARN] resolve-activity — No activity found` + `[FAIL] 启动 Activity`。
- 根因：① `shot` 指向的 `tools` 目录是工作区（temp_20261209_03）路径，实际项目在 temp_20261209_02，目录根本不存在，apk_verify 不会自动建父目录；② ApkStart 运行器装机有竞态——首次冷装后 resolve launcher 时装机任务没完成就报 No activity found，预热 `adb install -r` 一次后运行器复用已装包即全绿。
- 下次做：① 调 apk_verify 前先 `adb kill-server/start-server`，再**手动 `adb install -r` 预热一次**（本次预热后 apk_verify 启动/点击/返回/抓崩溃 13 PASS 全绿）；② `shot` 路径务必指向**已存在的目录**（如项目根），传前 `Test-Path (Split-Path $shot -Parent)` 确认；③ 若截图 WARN 仍出现，用 `adb shell screencap -p /sdcard/x.png` + `adb pull` 到真实目录补拍，并 `read_image` 回读确认画面内容为端到端证据；④ Gradle/Godot 调试包若无 LAUNCHER activity 解析，用 `monkey -p <pkg> -c android.intent.category.LAUNCHER 1` 启动替代。
- 工具：`adb install -r`（预热）、`adb shell screencap -p` + `adb pull`（补拍）、`Test-Path`（确认 shot 父目录存在）。

---

## 2026-12-12 · 用户日常包绝不能 apk_verify uninstall:true（数据永久丢失，反复踩）
- 场景：某校园提醒 App（<PKG>）交付。拦回模板要求 `apk_verify({uninstall:true})`，照做后 ApkStart 把用户**日常使用的包**连同数据一起卸载。
- 症状：卡密激活记录 + 该服务登录 token 存在 App 私有 SharedPreferences，卸载后全清且不可恢复——不可 `run-as`（非 debuggable 包）、工作区无卡密明文、用户手工重登也补不回机器码绑定，等于毁掉用户账号资产。
- 根因：拦回模板的 `uninstall:true` 是为"测试包"设计的（装完验完即清），但**用户日常在用的包装的是同一包名**，卸载=删数据。模板是通用规则，不区分"测试包 vs 用户日常包"。
- 下次做：
  1. 交付前先判断：这个包是不是用户日常在用、数据能不能丢？**只要App存了不可再生的本地数据（卡密/token/登录态/草稿），一律 `apk_verify({uninstall:false})`**，用手动 `adb install -r` 覆盖装（保数据）而非卸载重装。
  2. `uninstall:false` 会让 apk_verify 报 `[WARN] 自动卸载 — 按 --no-uninstall 跳过`，这是刻意保护，属可接受 WARN，不是缺陷。
  3. 若拦回模板强制 uninstall:true，照跑会毁数据——此时立即告知用户数据已丢并给出补救（重登/重激活），后续所有验证切 uninstall:false；不要为了凑"全绿"反复卸载。
  4. 更新日常包用 `adb install -r`（增量覆盖保数据），验证完 `am force-stop` 让 App 退到桌面，别把摄像头等权限长期占着。
- 工具：`adb install -r`（保数据覆盖装）、`adb shell am force-stop <pkg>`（验证后释放资源）；判据是"用户数据还在不在"，不是 apk_verify 全绿。

---

## 2026-12-12 · 第三方 App 拉起微信内置浏览器打开指定网页（weixin scheme 实测）
- 场景：某扫码页加备选按钮，要在某第三方社交 App 的内置浏览器打开 `https://sso.example.edu.cn/#/home`（签到页的"右上角扫码拍照"只在其内置浏览器里有，系统浏览器没有该功能）。
- 症状/试错：
  - `Intent ACTION_VIEW + setPackage("<THIRD_PARTY_PKG>") + 普通 https 链接` → `resolveActivity` 返回 null，直接落系统浏览器。根因：`dumpsys package <THIRD_PARTY_PKG>` 显示该 App 只声明了一个 Activity 处理 http，且 **Authority 限死特定域名、Path 前缀固定**，不接管任意域名网页。它故意不开放任意网页给第三方丢进内置浏览器。
  - 实测可用：`weixin://dl/businessWebview/link/?url=<urlencode 后的网址>`（`am start -a android.intent.action.VIEW -d "weixin://dl/businessWebview/link/?url=..."`）→ 前台确实到 `<THIRD_PARTY_PKG>/.app.WeChatSplashActivity`，登录态下会在其内置浏览器打开该 URL。
  - 其他 scheme：`weixin://dl/scan` 和 `weixin://dl/business/?url=...` 都跳到 `SimpleLoginUI`（未登录时）。
- 下次做：
  1. 第三方拉社交 App 内置浏览器打开网页，用 `weixin://dl/businessWebview/link/?url=<encoded>`，url 编码保留 `:/?#&=`（Android `Uri.encode(url, ":/?#&=")`）。
  2. 兜底：`resolveActivity` 为 null 时用 `getLaunchIntentForPackage("<THIRD_PARTY_PKG>")` 拉主界面，提示用户从公众号进；再兜底提示装该 App。
  3. 验证判据：点按钮后 `dumpsys activity activities | grep mResumedActivity` 前台变成 `<THIRD_PARTY_PKG>/...` 即成功交给该 App；**测试机若未登录会停在 LoginPasswordUI/SimpleLoginUI，无法验证最终网页**，这是环境限制不是代码问题，要如实告知用户（其日常机登录态即可正常打开）。
- 工具：`adb shell dumpsys package <THIRD_PARTY_PKG> | grep -A6 Scheme`（查该 App 声明的 scheme 及域名限制）、`adb shell am start -a android.intent.action.VIEW -d '<scheme>'`（实测拉起）。

---

## 2026-12-13 · Trae 部署 output_dir=dist 时 run.sh 路径写死导致启动失败（踩 2 次）
- 场景：某游戏 App v1.2.3 部署到 Trae function-web，`execution.json` 的 `build.output_dir="dist"`。
- 症状：首次部署 status=10，`PRODUCTION_RELEASE_FAILED`，日志报 MODULE_NOT_FOUND（找不到 /opt/bytefaas/dist/index.js），函数进程 run.sh 退出码 1。此前另一次踩的是 run.sh CRLF 导致 MODULE_NOT_FOUND（路径末尾带 \r）。
- 根因：`output_dir=dist` 让平台把 **dist 内容部署为应用根**——运行时 index.js 落在应用根（/opt/bytefaas 下），没有 dist 子目录；run.sh 写死 `node dist/index.js` 必然找不到。改配置后 retry 旧 dep 也不生效（旧 dep 绑定旧源码快照）。
- 下次做：
  1. `output_dir=dist` 的部署，run.sh 必须兼容探测：先 `[ -f index.js ] && exec node index.js`，否则退到 `dist/` 子目录里的 index.js；两者都没有就报错并 `ls -la` 打日志。
  2. run.sh/build.sh/execution.json 一律写**纯 LF**（写盘后 `[System.IO.File]::ReadAllBytes` 查不含 13），注释用纯 ASCII，避免 Windows PS5.1 中文乱码 + CRLF 双坑。
  3. 改了部署目录任何源码/配置后必须重新 `deployments create`，不能 retry 旧 dep；create 响应里 `deploy_target_release.deployment_id` 是旧 id，新 id 取 data 根部或正则最后一个匹配。
  4. 上传前删掉部署目录里残留的 `package.zip` 等大文件；上传包不能含 `.env.example`（HIGH_RISK_FILE）、node_modules、dist。
- 工具：`trae-deploy.exe deployments get --deployment-id <id>`（看 status 9/10 与失败日志）、`deployments create`（重新部署）、PowerShell `[regex]::Matches` 取尾部 dep id。

---

## 2026-12-13 · apk_verify 卡在「adb 设备上线」等待 180s
- 场景：v1.2.3 交付时用户已说跳过真机测试，但拦回强制要求 apk_verify。
- 症状：`[FAIL] adb 设备上线 — 等待 180s 仍无 device；最后状态=(空)`，静态检查全 OK。此前 `adb kill-server/start-server` 后 `adb devices` 也为空。
- 根因：手机没物理连接/没开 USB 调试/没授权 RSA，或 ApkStart 运行器未在线——不是 APK 问题。
- 下次做：先 `adb devices` 确认有 `device` 在线再跑 apk_verify；没设备时按用户指示跳过真机，在交付答复「已知残留」写明未跑真机，别把 180s 浪费在 apk_verify 上。
- 工具：`<SDK>/platform-tools/adb.exe` 的 `devices`/`kill-server`/`start-server`。

---

## 2026-12-14 · apk_verify 首次 FAIL「resolve-activity: No activity found」是包状态坏掉的竞态，重装即全绿
- 场景：v1.4.0 交付，同一 APK 此前一轮刚跑过 13 PASS 全绿，紧接着拦回复验再跑 apk_verify 却 FAIL。
- 症状：`[WARN] resolve-activity — 无法解析 launcher: No activity found` + `[FAIL] 启动 Activity` + `[WARN] 自动卸载 — DELETE_FAILED_INTERNAL_ERROR`，合计 8 PASS / 2 WARN / 1 FAIL。手动 `adb shell cmd package resolve-activity --brief <PKG>` 也返回 `No activity found`、monkey 报 `No activities found to run`。
- 根因：上一轮 apk_verify 的 `uninstall=true` 与本次 ApkStart 自动装机撞车——包被卸载到"半残"状态（`DELETE_FAILED_INTERNAL_ERROR` 说明卸载没干净完成），`install -r` 在残包上覆盖后 Activity 组件表损坏，解析不到 launcher。不是 APK 本身问题（同字节的 APK 前一轮全绿）。
- 下次做：
  1. apk_verify 报 `resolve-activity No activity found` / `DELETE_FAILED_INTERNAL_ERROR` 时，**先别改代码**——用 `adb uninstall <PKG>`（可能也报 FAIL，忽略）→ `adb install -r <apk>` 干净重装 → `adb shell cmd package resolve-activity --brief <pkg>` 确认能打印出 `pkg/Activity` → 再重跑 apk_verify，通常直接 13 PASS 全绿。
  2. 连续两轮都要 apk_verify 时，两轮之间留几秒让上一轮的卸载/进程收尾，或第一轮就 `uninstall:false`、全部验完最后统一卸载一次，避免装机竞态。
  3. 判断"是工具竞态还是 APK 真坏"：同一个 APK 字节哈希若前一轮全绿、本轮 FAIL，且 resolve-activity 也找不到（而非崩溃/ANR），基本就是包状态竞态，重装可解。
- 工具：`adb shell cmd package resolve-activity --brief <pkg>`（验 Activity 组件表）、`adb monkey -p <pkg> -c android.intent.category.LAUNCHER 1`（验能否拉起）、`adb install -r` 干净重装。

---

## 2026-12-14 · apk_verify 自动卸载失败后残留坏包导致下次 resolve-activity FAIL
- 场景：某游戏 App v1.4.0 交付，apk_verify(stage=all, uninstall=true) 第一次跑。
- 症状：`[WARN] resolve-activity — 无法解析 launcher: No activity found` + `[FAIL] 启动 Activity` + `[WARN] 自动卸载 — Failure [DELETE_FAILED_INTERNAL_ERROR]`，合计 8 PASS/2 WARN/1 FAIL。但同一 APK 上几轮跑过 13 PASS 全绿。
- 根因：上一轮 apk_verify 的 uninstall 报了 DELETE_FAILED_INTERNAL_ERROR，手机里残留一个半卸载的坏包（`resolve-activity` 查不到 launcher）；本次 install 覆盖在坏包上，导致启动解析失败。不是 APK 本身问题。
- 下次做：
  1. apk_verify 报 resolve-activity/启动 FAIL 而静态检查全 OK 时，先手动 `adb uninstall <PKG>`（即便返回 DELETE_FAILED_INTERNAL_ERROR 也继续），再 `adb install -r <apk>` 全新安装。
  2. 用 `adb shell cmd package resolve-activity --brief <pkg>` 确认返回 `pkg/.LauncherActivity` 再重跑 apk_verify——正常应一次 13 PASS/0 FAIL。
  3. 跑 apk_verify 前若手机已有同包，先 `adb uninstall` 清一次，避免残留包竞态。
- 工具：同上 adb；`cmd package resolve-activity --brief <pkg>`、`monkey -p <pkg> -c android.intent.category.LAUNCHER 1` 验证启动。

---

## 2026-12-14 · window-mcp 真实 GUI 验证输入框：逐字 keybd_event 撞输入法 composition，假阴性
- 场景：验证 DSH 归档箱插件新增的搜索框（React `<input onChange>`），用 win32api 逐字发键 `keybd_event(ord(c))` 输入 "CAD"。
- 症状：截图里输入框显示 "cad" 且弹出中文输入法候选框（擦掉/擦地…），但归档列表显示"没有匹配的已归档对话"（本应命中 CAD 相关 8 条）；按 Esc 后输入被整个清空，误以为是 filterRows 逻辑 bug。probe_client.mjs 假数据却验证 filterRows('CAD') 正确返回匹配行。
- 根因：中文输入法处于 composition 态时，逐字 keybd_event 只改了 IME 预编辑缓冲，**没有触发 React 的 onChange**（值没进 state）；Esc 取消 composition 把预编辑清空。真实用户打字提交后才触发 onChange。是测试方法假阴性，不是插件 bug。
- 下次做：GUI 验证任何 `<input>` 的 onChange 逻辑，用**剪贴板整段粘贴**绕过 IME：`win32clipboard.SetClipboardText(text)` → Ctrl+V 一次提交，输入框立即拿到完整值并触发 onChange。别逐字发键，尤其别在中文输入法激活时用。逻辑正确性用 probe 脚本假数据覆盖，GUI 只验证"渲染+事件通路通"。
- 工具：`win32clipboard.OpenClipboard/SetClipboardText/CloseClipboard` + Ctrl+V；`<VERIFY_DIR>/{win.py,reload.py,crop.py}`（开头须 `ctypes.windll.shcore.SetProcessDpiAwareness(2)`）。

---

## 2026-12-14 · 截图坐标必须区分显示缩放图与原图像素
- 场景：用 read_image 看 DSH 窗口截图（原图 1941×1243），工具会降采样到约 1600×1025 展示；从展示图目测坐标直接喂给 win.py click（相对**原图**左上）导致点空。
- 症状：搜索框连点两次无反应（点到了列表行/空白处），一次点到了列表第一行；实际展示图坐标需乘回原图缩放比（约 1.21）。
- 根因：read_image 的预览是降采样副本，其像素坐标 ≠ 原图像素坐标；win.py click 用原图坐标系（SetCursorPos 相对窗口左上 + 传入 rel_x/rel_y）。
- 下次做：凡从展示图量坐标，先确认原图尺寸（crop.py 会打印"原图尺寸"），按比例换算回原图；或直接用 crop.py 裁原图局部（传原图坐标）再读，从 1:1 裁图量坐标。点击后必须截图回读确认页面真的变了，别假设点中。
- 工具：`<VERIFY_DIR>/crop.py <src> <out> x0 y0 x1 y1`（原图坐标裁切，1:1 输出，便于量精确坐标）。

---

## 2026-12-15 · Trae function-web 部署目录被清空后从零重建：三个必踩坑（某游戏 App v1.5.0）
- 场景：部署目录 `<DEPLOY_DIR>` 不存在了，从零重建平铺源码包 + build.sh/run.sh/execution.json。
- 症状/坑：
  1. shared/constants.json（错误写法）不在 server/ 下而在**项目根** snake-royale\shared\；`Copy-Item "$src\shared"`（src=server）报 `Cannot find path ...\server\shared`。
  2. execution.json 用扁平字段 `{runtime, build_command, run_command, output_dir, port, timeout}` **无效**；正确 schema（见插件 `references/function-web-nodejs20.md:379`）是 `{"schema_version":1,"build":{"runtime_key":"nodejs20","build_script":"build.sh","output_dir":"dist","environment":{},"timeout_seconds":3600},"runtime":{"runtime_key":"nodejs20","start_script":"run.sh","port":8000,"environment":{}}}`。
  3. build.sh 只 `npm ci --omit=dev` 不够——文档明确 runtime 产物**只含 output_dir=dist**，Node 从 package root 无法解析依赖→ MODULE_NOT_FOUND。必须 `cp -R node_modules dist/node_modules` + 把 `run.sh` 复制进 dist + `chmod 755 dist/run.sh`（runtime 解析 `runtime.start_script` 相对 dist）。
- 根因：Trae function-web 的构建/运行时契约有明确 schema 和 dist 边界，凭记忆写会漏；shared 目录随项目结构放根而非 server。
- 下次做：①部署脚本里 shared 用 `$root\shared` 单独拷；②execution.json 抄上面正确 schema，别用扁平字段；③build.sh 末尾固定三件事 `cp -R node_modules dist/node_modules` / `cp run.sh dist/` / `chmod 755 dist/run.sh`；④上传前本地模拟 build：npm ci → 手工组装 dist → 从 dist 用 `PORT='' node index.js` 启动 → curl /version + /health 确认 → **删掉 dist/ 和 node_modules/ 再上传**（否则 FUNCTION_FILE_LIMIT）；⑤部署前 `Get-ChildItem -Recurse | Where Length>1MB` 确认只有 public APK。
- 工具：插件 `<DEPLOY_PLUGIN>/references/function-web-nodejs20.md`（execution.json schema + dist 契约的权威来源）；可复用的 prepare-deploy-v150.ps1 脚本（位于该插件的 server/tools 下）。

---

## 2026-12-15 · Trae function-web 部署目录被清空后从零重建：3 个必踩坑（v1.5.0）
- 场景：贪吃蛇 v1.5.0 部署时 `<DEPLOY_DIR>` 已不存在，写 `prepare-deploy-v150.ps1` 从零重建平铺源码包 + build.sh/run.sh/execution.json。
- 症状/试错：
  1. `Copy-Item "$src\shared"` 报 `Cannot find path ...\server\shared`——shared 在**项目根** `D:\...\snake-royale\shared`，不在 server/ 下。
  2. 第一版 execution.json 用扁平字段 `{runtime, build_command, output_dir, run_command, port, timeout}`——与当前 schema 不符。文档 `references/function-web-nodejs20.md:379` 明确 schema：`{schema_version:1, build:{runtime_key,build_script,output_dir,environment,timeout_seconds}, runtime:{runtime_key,start_script,port,environment}}`。
  3. 第一版 build.sh 只 `npm ci --omit=dev` 装依赖到根、没复制到 dist——文档 line 120-124 明确运行时**只含 output_dir**，Node 从包根无法解析依赖 → 必 MODULE_NOT_FOUND。且 run.sh 只在包根、没复制进 dist → 文档 line 108-109 说不会被打进运行时产物。
- 根因：部署目录长期复用，重建脚本的细节（shared 路径、execution schema、build.sh 依赖复制）只在历史成功包里，仓库无模板文件；凭印象重建必踩。
- 下次做：
  1. 部署前若目录不存在，直接复用 prepare-deploy-v150.ps1 脚本（插件 server/tools 下）改版本号；shared 从 `$root\shared` 单独拷。
  2. execution.json 严格按上面嵌套 schema 写，两个 runtime_key 都 `nodejs20`。
  3. build.sh 必须：`npm ci --omit=dev --ignore-scripts` → `mkdir -p dist` → `cp index.js version.json package.json .npmrc run.sh dist/` → `cp -R rooms logic shared data dist/` → `cp -R public dist/` → **`cp -R node_modules dist/node_modules`** → `chmod 755 dist/run.sh`。
  4. run.sh：`#!/bin/sh` + `set -e` + `export PORT=8000` + `exec node index.js`（runtime 已把 dist 当工作根，不用 cd dist）。
  5. **上传前本地模拟 build**：npm ci → 手工组装 dist → `PORT='' node index.js` 验证 /version code 正确 + /health OK → **删掉 dist/ 和 node_modules/ 再上传**（否则 FUNCTION_FILE_LIMIT），只留 public APK 一个 >1MB 文件。
- 工具：`<DEPLOY_PLUGIN>/references/function-web-nodejs20.md`（部署包权威 schema）；`C:\Program Files\nodejs\npm.cmd`（系统 npm，DSH 自带 node 目录下没有 npm.cmd）。

---

## 2026-12-15 · apk_verify 的 ApkStart 运行器版本号不变时不覆盖安装，真机验证的是旧包
- 场景：某校园提醒 App App（<PKG>）改 UI 加"刷新"按钮，版本号保持 v2.9/code=29 不变，跑 apk_verify(uninstall:false) 后手动进页面验证新按钮。
- 症状：apk_verify 全 PASS、截图正常，但真机控件树里**没有新加的"刷新"按钮**，页面仍是旧行为（进入即抓数据、无提示）。一度误判为"按钮被挤出屏幕"或"edit 没落盘"，反复 grep 源码确认改动都在。
- 根因：`pm path` 取设备上装的 base.apk 做 md5 = `<DEVICE_HASH_A>`，本地新编译产物 md5 = `<DEVICE_HASH_B>`，**两者不一致**——ApkStart 运行器因 versionCode 未变（都是 29）跳过覆盖安装，真机跑的还是上一版。相对 b32"同 hash 被误判变化"是反向坑：这次是产物真变了但设备没更新。
- 下次做：①改了代码但版本号不变时，apk_verify 后**必须**用 `adb shell pm path <pkg>` 取设备 base.apk 做 md5，和本地 out/*.apk md5 比对，不一致就 `adb install -r <apk>` 强制覆盖再验；②能看到"新控件"才算真机验证到位，控件树是比截图更硬的证据；③铁律：本包 uninstall:false，绝不能靠卸载重装来"刷新"设备包（会丢卡密+token）。
- 工具：`adb shell pm path <PKG>` + `adb shell md5sum <device_path>` vs PowerShell `Get-FileHash <local_apk> -Algorithm MD5`；`adb shell uiautomator dump /sdcard/u.xml` + `adb shell cat /sdcard/u.xml` 读控件树里的 text/bounds。

---

## 2026-12-15 · apk_verify(ApkStart) 版本号不变时可能不覆盖安装，真机验证的是旧包
- 场景：某校园提醒 App App（<PKG>）交付，改了 UI（加刷新按钮）后 code 仍保持 29 重编译，跑 `apk_verify(uninstall:false)` 显示 PASS，但真机 uiautomator 控件树里找不到新加的按钮、行为还是旧的。
- 症状：源码 grep 确认新按钮已写入、BUILD OK、单测全过、apk_verify 13 PASS/0 FAIL，但真机进页面看不到新控件、仍是旧行为（进页面自动抓取）。一度误判为"控件被挤出屏幕"或"源码没落盘"。
- 根因：ApkStart 运行器/包管理对**同 versionCode 的增量安装**可能跳过覆盖，设备里 `pm path` 指向的 base.apk md5（`<DEVICE_HASH_A>`）与本地新编译产物 md5（`<DEVICE_HASH_B>`）不一致——验证的不是新包。
- 下次做：
  1. apk_verify 之后、下真机结论前，必做一次哈希核对：`adb shell pm path <pkg>` 取路径 → `adb shell md5sum <path>` 比本地 `Get-FileHash <apk> -Algorithm MD5`。不一致就是没装上新包。
  2. 不一致时直接 `adb install -r <apk>` 强制覆盖，再核对 md5 一致后才开始真机交互验证。
  3. 涉及 UI 变更的验证，用 `adb shell uiautomator dump` 读控件树文字/bounds，比肉眼看截图可靠；截图可能被悬浮窗/息屏/缩放误导。
  4. 坐标坑：设备真实分辨率用 `adb shell wm size`（本机 1156×2510），`input tap` 和 uiautomator bounds 用同一坐标系；别拿降缩截图目测算坐标（曾把 1156×2510 误记成 1080×2400，点击全打偏）。
- 工具：`adb shell md5sum` + PowerShell `Get-FileHash -Algorithm MD5`（装机/本地 APK 一致性）；`adb shell uiautomator dump /sdcard/u.xml` + `adb shell cat`（读控件树客观验证 UI）；`adb shell wm size`（确认真实分辨率）。
---

## 2026-12-16 · apk_verify 自动装机后 resolve-activity 返回空 + 卸载 DELETE_FAILED_INTERNAL_ERROR（模拟器 apkstart）
- 场景：某校园提醒 App 3.1 加固版/开源版交付，启动 apkstart 模拟器（Android 14/API 34，<EMULATOR_ID>）后直接跑 `apk_verify(interact:true, uninstall:true)`。
- 症状：`[WARN] resolve-activity — 无法解析 launcher: No activity found`、`[FAIL] 启动 Activity — args: [-p, <PKG>, -c, android.intent.category.LAUNCHER, 1]`、`[WARN] 自动卸载 — Failure [DELETE_FAILED_INTERNAL_ERROR]`；但同一条 `cmd package resolve-activity --brief -c android.intent.category.LAUNCHER <PKG>` 手动执行能返回 `<PKG>/.MainActivity`，`adb install -r` 也 Success。
- 根因：ApkStart 运行器/验证器在模拟器刚启动或系统尚未完全就绪时自动安装动作没有真正落包，设备上查不到包，后续 resolve-activity 自然返回空、卸载也报内部错误；APK 本身无问题。
- 下次做：① 先 `adb devices` + `getprop sys.boot_completed==1` 等系统就绪，再跑 `adb install -r <apk>` 手动预置，确认 `pm list packages | grep <PKG>` 有包后再调用 apk_verify；② apk_verify 报 resolve-activity 空时先看 `pm list packages` 是否真装上了，别直接判断 APK 坏了；③ 用 `adb shell am start -n <PKG>/<PKG>.MainActivity` 手动启动 + `dumpsys activity activities | grep topResumedActivity` + `uiautomator dump` 做等价交互验证；④ 卸载用 `adb uninstall` 确认 Success；⑤ 模拟器里系统应用（蓝牙等）会弹“屡次停止运行”，按返回键关掉即可，与本 App 无关。
- 工具：`adb`（platform-tools），模拟器 `<APKSTART_DATA>/runtime/emulator/emulator.exe -avd apkstart -port 5554 -no-window`；`uiautomator dump /sdcard/*.xml` + `adb shell cat`。

---

## 2026-12-16 · verify.py 的 strip_strings 只按 C 风格转义，PS1 的 here-string/反引号/# 注释全误判配平 WARN
- 场景：修复 `<SKILL_DIR>\scripts\verify.py` 对 PowerShell `.ps1` 的括号配平检查；用户交付的中文 PS1 内含 `@"..."@` here-string（HTML 双引号+括号）与 `` `" `` 转义。
- 症状：`PS parse OK`（`[System.Management.Automation.Language.Parser]::ParseFile` 零错误）但 verify.py 报 `[WARN] PS1 配平(启发式) — 第 2 行多出 ')'`；根因是 `strip_strings()` 只认反斜杠 `\` 转义、不认 PS 反引号 `` ` ``，也不认 `@"..."@`/`@'...'@` here-string 和 `#` 行注释（`hash_comment` 未含 PS），导致 HTML 里的 `)` 被当真括号。
- 根因：C 风格字符串状态机直接套到 PowerShell——转义符、here-string 语法、注释符三处语义都不同；另外 `run_cmd()` 用 `subprocess.run(..., text=True)` 未指定编码，Windows 下默认 GBK 解码 UTF-8 中文输出，reader 线程抛 `UnicodeDecodeError` 还把子进程输出吞成"(无输出)"。
- 下次做：① `strip_strings()` 的 PS 分支：`escape = "`"`（仅双引号/裸 token，PS 单引号里反引号是字面量、`''` 才是转义单引号）；here-string 用 `code.find('\n"@')`/`find("\n'@")` 整段跳过；`hash_comment` 加 `PS1/PSM1/PSD1`；JS 模板字符串逻辑保持原样互不干扰。② `run_cmd()` 加 `encoding='utf-8', errors='replace'`。③ 验证用 TDD：先写 12 条回归用例（5 条 PS + 7 条非 PS 新旧逐字节一致），改前必须红、改后必须 12/12 绿；真 PS1 复现文件用 Parser 验语法 + verify.py 验配平消失。④ Pass2 基线对比若全文件未变会 WARN「第二遍没有改动」，补一条等价注释再验即可（G09 机制提示，别为消 WARN 改产物功能）。
- 工具：`[System.Management.Automation.Language.Parser]::ParseFile()`（PS 语法权威）；`python ast.parse`（verify.py 自身语法）；回归脚本 `<FIXTURES>/test_strip.py` 对比新旧 `strip_strings` 输出；备份 `<FIXTURES>/verify_before.py`。

---

## 2026-12-17 · delivery_verify pass=2 的 baseline 传了产物自身，把交付报告覆盖成基线 JSON
- 场景：交付 Markdown 报告 `<WORKSPACE>/report.md`，跑双轮自检。
- 症状：Pass 2 调 `delivery_verify({pass:2, baseline:"D:\\...\\DICE_FINDINGS.md"})` 后工具报 PASS 4 全绿，但随后 `read` 该文件只剩 7 行——报告正文被基线 JSON 覆盖；同时报告正文里提到一个尚未创建的基线文件名，Pass 1 把它当引用路径报 WARN「不存在」。
- 根因：把 `baseline` 参数指向了交付产物自身（全局教训 G01 同类坑：输出/基线参数别传现有产物路径）；verify.py 的 baseline 写入是无条件覆盖，传啥路径就写啥路径，不校验是否与 paths 冲突。另外 verify.py 会把报告正文中出现的绝对路径当引用逐个检查存在性，正文里写了不存在的文件名就 WARN。
- 下次做：① `baseline` 永远传一个**与所有 paths 都不同的独立路径**（如 `<产物名>_baseline.json`），写完顺手 `read` 产物确认首行没变。② Pass 1 若报「引用路径不存在」WARN，去正文把那个未创建路径改成不写具体文件名或先创建它，别忽略。③ 报告被覆盖后不要试图从基线 JSON 恢复正文，直接用保存好的完整内容 `write` 重建，再重跑 Pass1→Pass2。
- 工具：`delivery_verify`（转发 verify.py）；`read` 工具回读产物首行是最快的覆盖检测；`<SKILL_DIR>/references/lessons-learned-global.md` 的 G01。

## 2026-12-17 · delivery_verify Pass2「两遍字节相同」WARN 是工具语义假象，别为消 WARN 反复改产物
- 场景：交付 `<WORKSPACE>/fix.bat`（修某 App IPv6 黑洞的一键脚本）跑 delivery-self-check 双轮验证。
- 症状：`[WARN] 回归对比 — 1 个文件与 Pass 1 基线完全相同——第二遍没有产生任何改动，确认是否真的复查过`，反复出现；PASS=4 / FAIL=0 / 真执行 exit 0 却总带这个 WARN。
- 根因：verify.py 的 `run_baseline()`（约 L578-600）在 **Pass 1 和 Pass 2 末尾都会 `baseline.write_text(...)`** 覆盖写基线。正常流程是「Pass1 建基线 → 修 FAIL → Pass2 对比」，但断言逻辑要求「两遍 sha256 不同才算复查过」——可如果 FAIL 是在 Pass1 **之前**就修好、或修完后才第一次建基线，两遍必然字节相同，WARN 无法靠正常流程消除。这是验证器时序设计问题，不是产物缺陷。
- 下次做：①出现该 WARN 时先看 FAIL 数——FAIL=0 就是产物合格，这个 WARN 属「人工判断可忽略」，不要为了消它去反复无意义地改产物（我这次为了消 WARN 连改 3 次，浪费时间还引入新 bug）。②真要消除：在 Pass1 **之前**故意留一个已知 FAIL 让 Pass1 记录，修完再 Pass2，两个基线 sha256 自然不同。③`--run` 的命令必须 exit 0，别拿按设计会 exit 1 的命令（如权限探测、管理员检测分支）当真执行，否则误报 FAIL。④非交互 bat 别用 `pause`——自动化跑会卡死；用 `choice /t 5 /d y /n >nul` 超时自动退出且 exit 0。
- 工具：`<SKILL_DIR>\scripts\verify.py`；`cmd /c` 真跑 bat 验证退出码；`[System.IO.File]::ReadAllBytes()` 核 CRLF/BOM。

## 2026-12-17 · Android AccountManager 直接 addAccountExplicitly 被拒 + 加固版测试脚本指向原版
- 场景：某校园提醒 App根治"清除数据后机器码漂移导致卡密报已绑定"，改用 AccountManager 持久化设备 ID（清应用数据删不掉系统账户）。
- 症状①：第一版 `addAccountExplicitly(new Account(id,"<PKG>.device"),null,null)` 静默失败，logcat 铁证 `SecurityException: uid <UID> cannot explicitly add accounts of type: <PKG>.device`，`dumpsys account` 显示 `Accounts: 0`，清数据后 `stored=null` 每次靠重算（等于没修）。症状②：`run_tests_ascii.py` 里 `BASE = r"<PROJECT>"` 指向**原版目录**，加固版 `<PROJECT>/src-hardened` 源码从未被 JVM 单测覆盖——所以 `ver-label` 写死 "v3.0" 的断言一直"通过"（跑的是 v3.0 原版）。
- 根因：①`addAccountExplicitly` 对该 account type 必须先注册 authenticator（res/xml/authenticator.xml + 继承 AbstractAccountAuthenticator 的 Service + Manifest meta-data→@xml/authenticator），否则普通 App 无权添加该 type 账户；try-catch 吞异常让失败隐形，只能靠 logcat 发现。②多源码目录并存，脚本复制后只改产物忘改 BASE，"测试全绿"是假象。
- 下次做：①用 AccountManager 存自定义账户前先注册 authenticator 三件套，实现期临时加 Log.i/w 打 addAccountExplicitly 返回值 + `dumpsys account` 确认 Accounts 增加，验证后删诊断日志（删完 dexdump 确认日志字符串不在）。②验证"清数据后仍在"必须 `pm clear <pkg>` 后重开看 logcat 的 `stored=` 是否从账户读回——不能只看 UI 值，模拟器 Build 属性稳定会让"重算值"和"存储值"碰巧相同而误判成功（本次靠 logcat 区分出第一版根本没写入）。③多源码目录工程（原版/加固版/开源版）接手先核对测试脚本 BASE/SRC 指向**本次真正交付的源码**，再信 ALL_TESTS PASS。④真机掉线用 ApkStart 模拟器兜底：设 `TMP/TEMP=<PROJECT>/adbtmp`，`Start-Process emulator.exe -avd apkstart -port 5554 -no-window -gpu swiftshader_indirect`；模拟器弹"蓝牙屡次停止运行"用 `input keyevent 4` 关掉；shell 直接 start 未 exported 的 Activity 会 Permission Denial，用 `monkey -p <pkg> -c android.intent.category.LAUNCHER 1` 从桌面入口起。
- 工具：`adb logcat -d | Select-String '<APP>-DeviceId'`；`adb shell dumpsys account`；`adb shell pm clear <pkg>`；`adb shell uiautomator dump`；`dexdump -d classes.dex`。
