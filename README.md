# delivery-self-check · 交付前双轮自检

一个给 AI agent 用的技能包：**任何成果交付前强制跑两遍验证并当场修 bug**，
附带一个从真实项目里攒出来的「踩坑经验库」，覆盖 Windows 编码、APK 真机验证、
插件部署、GUI 自动化、校验器自身的坑等高频问题。

## 它解决什么

成果一交就有 bug、非得等人指出来才改。这个技能把流程固化成硬约束：

- **开工先查教训**：按任务类型扫 `references/` 的历史坑，命中的按「下次做」先躲掉。
- **Pass 1 语义自审**：回放需求 → 清点产物 → 对照教训库与高频坑清单 → 静态机械检查。
- **Pass 2 机械验证**：真跑语法解析、真执行命令、回读产物、回归对比。
- 交付答复必须带「自检证据」（跑了什么、看到什么、修了什么），拿不出输出不算完成。
- 反复踩的坑（同类 2 次以上）写回教训库，下次开工直接命中，形成闭环。

## 目录结构

```
delivery-self-check/
├─ SKILL.md                         # 技能主文件（agent 加载它）
├─ README.md                        # 本说明
├─ references/
│   ├─ checklist.md                 # 分类型必查项
│   ├─ lessons-learned.md           # 场景专属踩坑复盘（脱敏）
│   └─ lessons-learned-global.md    # 跨任务通用 G 编号教训索引+正文（脱敏）
└─ scripts/
    ├─ verify.py                    # 通用交付机械验证器（纯标准库）
    └─ apk_runtime_verify.py        # APK 真机交互验证（可选，需 adb/ApkStart）
```

## 安装

按你用的 agent 把整个目录放到对应的 skills 目录即可，例如：

- Claude Code / Codex / DSH：把本目录拷到 `<配置目录>/skills/delivery-self-check/`。
- 目录名必须保持 `delivery-self-check`，与 `SKILL.md` 的 `name` 一致。
  本仓库目录带 `-oss` 后缀只是为了和本机已装的同名技能区分；安装时请去掉后缀，
  否则自检器会报「name 与目录名不一致」的提示（这是目录名问题，不是技能问题）。

无需安装依赖：`verify.py` 只用 Python 标准库（有 PIL / node 时自动增强，没有只记 SKIP）。

## 用法

让 agent 在交付前加载本技能（或直接说「自检 / verify / 交付前检查一下」）。
agent 会先按任务类型查 `references/` 下的教训库和分类型清单，命中历史坑就按里面的
「下次做」执行，再进入两轮验证。也可以手工跑验证器：

```bash
# Pass 1：语义自审后跑静态检查
python scripts/verify.py <产物路径...> --pass 1

# Pass 2：真执行 + 回归（baseline 用临时目录下的新文件，别指向产物）
python scripts/verify.py <产物路径...> --pass 2 --baseline /tmp/dsc-baseline.json --run "<真执行命令>"
```

APK 真机验证（工具路径按本机情况配置）：

```bash
# 环境变量：APKSTART_EXE / APKSTART_DATA / ANDROID_SDK_ROOT（或 ANDROID_HOME）
python scripts/apk_runtime_verify.py <apk路径> --stage all
# 用户日常在用的包加 --no-uninstall，避免卸载清掉本地凭证
```

## 脱敏说明

原始教训库来自真实项目，开源版已把所有个人/私有信息替换为占位符：

- 路径 → `<HOME>` / `<WORKSPACE>` / `<SKILL_DIR>` / `<SDK>` / `<DSH_HOME>` …
- 私有包名、域名、项目名 → `<PKG>` / `sso.example.edu.cn` / 某校园 App …
- 设备号、卡密、机器码哈希、uid → `<DEVICE_ID>` / `<LICENSE_KEY>` / `<OLD_HASH>` / `<UID>` …

`verify.py` 的 node 探测改用环境变量 + PATH；`apk_runtime_verify.py` 的默认工具路径
改用环境变量/命令行参数，不再写死任何个人机器路径。教训库路径是叙述性占位符，
换环境后按自己机器的对应位置理解即可，技能本体（SKILL.md + references + verify.py）
开箱即用，无需改文件。
`verify.py` 还能识别带 `-oss`/`-release` 等后缀的发布目录名，frontmatter 的 `name` 与
这类目录比较时会自动剥离后缀，不会误报「name 与目录名不一致」。

## 许可

MIT License（见 `LICENSE`）。教训库中的经验按原样分享，不保证适配你的具体环境；
按「下次做」执行前请自行核对路径与版本。

## 仓库

https://github.com/FLdQian/delivery-self-check （Public，由法拉蒂乾维护，欢迎 issue / PR）。

安装后自检：进入技能目录跑 `python scripts/verify.py SKILL.md README.md --pass 1`，
全 PASS 即表示技能包完整。
