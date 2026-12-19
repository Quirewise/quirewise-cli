# Quirewise CLI 表面（v0.4）

> 维护说明：本表由 `quirewise-cli` 维护；语料与准入由 `quirewise-cli/tests/conformance/corpus.lock.json` 与各功能仓 `corpus-manifest.json` 约束，通用校验由 `quirewise-check` 承担。


> 状态：G0 冻结
> 规范性来源：`V0.4_PLAN.md` §6、§13.3、§18；`api.h`（三动词与选项）；`registry.h`（能力矩阵生成）。
> 规范词：**必须**、**禁止**、**应当**、**可以**。

---

## 1. 总则

- CLI 只暴露**三个动词**：`read`、`write`、`convert`。**禁止** `repair`/`validate`/`extract`/`serve`/`mcp`/`edit` 动词。
- 所有行为通过 core 公共 API 完成；CLI **禁止**内含格式逻辑、格式分派或手写支持表。
- CLI 是组合根：启动时静态注册已编译 provider（`quirewise_<family>_register()`），注册顺序稳定（编译顺序/固定列表），由此决定“首个注册者胜出”的分派结果。
- 输出 UTF-8；Windows 下路径 UTF-8 ↔ 宽字符转换由 core 的 I/O 层完成，CLI **禁止**自行转换编码。
- 所有命令**禁止**联网、**禁止**读取环境变量决定行为（除系统语言环境外）、**禁止**写隐藏状态/缓存。

```text
quirewise <verb> [options] <input>...
```

> **实现范围（G1）**：本规范描述 v1.0 最终表面。G1 的 CLI 骨架只实现**单输入**；
> `--out-dir`、批量输入与批量命名规则（§5.3）在 G2 落地。在此之前出现第二个输入参数
> **必须**退出 2。

---

## 2. 动词

### 2.1 `read`

```text
read(SOURCE...) -> IR JSON | text | metadata
```

- 源为单个文件（G1；批量见 §1 实现范围说明）；`-` 表示 stdin（core 缓冲为内存源）。
- 默认输出规范 IR JSON（`qw_document_serialize`）。
- `--text`：按所选视图的文档顺序输出纯文本；`--metadata`：输出 metadata JSON（含 source/provenance 摘要）。
- `read` **不**写出目标格式；它同时是“只读检查”的公开形式（见 §6）。
- 修复读取：`--repair R1|R2|R3`，结果按 `REPAIR_SPEC.md` 在 stderr/`--json` 报告中标记。
- **v0.5 追加**：`SOURCE` 可以是目录（多文件页面容器，例如 PDG 书），此时必须给出
  `--format`（如 `--format pdg`）；目录由 provider 的 path reader 处理，`--pages`
  在构建阶段裁剪。没有 `--format` 时退出 2：
  `error: directory input needs --format`。

### 2.2 `write`

```text
write(DOCUMENT.ir.json) -> TARGET bytes
```

- 输入必须是 v1 规范 IR JSON（`qw_document_parse`）；v1 只有 JSON 序列化形态，因此 `write` 没有输入格式选项（`--format` 仅用于 `read`/`convert` 的源格式提示）。
- `--to` 必填（目标格式 id）；`-o`/`--out` 必填（二进制输出**禁止**默认写 stdout，见 §5；`--out-dir` 属 G2）。
- 视图选择：`--view` 显式指定，否则按 `CONVERSION_MATRIX.md` §3 自动选择；不兼容返回 `UNSUPPORTED`（退出 3）。
- 可选 `--profile`（如 PDF/A）、`--overwrite`、`--limits`。

### 2.3 `convert`

```text
convert(SOURCE...) --to TARGET -> TARGET bytes
```

- 等价于 `read` + 视图选择 + `write`，共享一个 `QwReport`（warnings/losses 合并）。
- G1 只接受单输入 + `-o`；多输入 + `--out-dir` 属 G2（见 §1 实现范围说明）。
- 修复读取：`--repair`；显式视图：`--view`；profile：`--profile`。
- 目标为 T1 时输出**必须**通过外部 oracle 的要求属于 conformance，不改变 CLI 行为；CLI 只对 T1/T2 tier 做提示（stderr），**禁止**据此改变退出码。
- **v0.5 追加**：`SOURCE` 为目录时行为同 `read`（需要 `--format`），转换走
  `qw_convert_path`；`--pages` 对页面容器生效。

---

## 3. 选项表（精确列表）

### 3.1 动词选项

| 选项 | 取值 | 适用动词 | 默认 | 语义 |
|---|---|---|---|---|
| `--to FORMAT` | 规范格式 id（`pdf`、`docx`、`epub`、`mobi`、`azw3`、`html`、`md`、`txt`、…） | `write`、`convert`（必填） | — | 目标格式；未知/未编译 → 退出 3（`write/unsupported_target`） |
| `-o FILE`、`--out FILE`、`--output FILE` | 路径或 `-` | 全部 | — | 输出文件；`-` = stdout（见 §5）；与 `--out-dir`（G2）互斥；多输入时**禁止**使用 |
| `--out-dir DIR` | 已存在目录 | `read`/`convert`（多输入，G2） | — | 批量输出目录（G2 实现）；命名规则见 §5.3；**禁止**与 `-o` 同用；目录不存在 → 退出 2 |
| `--format FORMAT` | 格式 id | `read`、`convert` | 由 magic 决定 | 输入格式提示（`QwReadOptions.format_hint`）；magic 未命中时生效；永不覆盖 magic；未显式给出时 CLI 用输入扩展名作提示 |
| `--json` | 无值 | 全部 | `read` 的默认 | `read`：输出 IR JSON；`write`/`convert`：输出操作报告 JSON（status/error/warnings/losses/repair actions/metrics）到 stdout；与 `-o -` 同用 → 退出 2 |
| `--text` | 无值 | `read` | 否 | 输出纯文本（按 `--view` 或文档原生视图的文档顺序）；与 `--json`/`--metadata` 互斥 |
| `--metadata` | 无值 | `read` | 否 | 输出 metadata JSON；与 `--json`/`--text` 互斥 |
| `--view VIEW` | `flow`/`fixed`/`presentation`/`sheet` | `read --text`、`write`、`convert` | 自动 | 显式视图；非法值 → 退出 2；writer 不接受 → 退出 3（`write/view_not_accepted`）；文档没有 → 退出 3（`write/view_absent`） |
| `--repair LEVEL` | `none`/`R1`/`R2`/`R3` | `read`、`convert` | `none` | 修复等级；provider 不支持时降级为 `none` 并给出 `read/repair_unsupported` warning；`R3` 结果必须在 stderr/报告中标记 |
| `--overwrite` | 无值 | `write`、`convert` | 关闭 | 允许覆盖已存在目标；缺省时已存在 → 退出 5（`io/exists`） |
| `--profile PROFILE` | 如 `pdf/a-1b`、`pdf/a-2b`、`pdf/a-3b` | `write`、`convert` | — | 写入 profile，透传给 writer；**不是** T1 认证门槛；不支持的 writer 返回 `UNSUPPORTED`（退出 3，`<domain>/profile_unsupported`） |
| `--password PASSWORD` | 字符串 | `read`、`convert` | — | 加密输入口令；传 `QwReadOptions.password`；**禁止**回显/记录到日志；进程参数可见性由用户自行承担（文档注明） |
| `--pages RANGE` | `A-B` 或 `A-`（1 基、含端点；`A` 为起始页） | `read`、`convert` | 全部页 | 页范围；CLI 转成 0 基 `page_first/page_last` + `has_page_range`；非法/0 → 退出 2；provider 不支持 → 退出 3（`<domain>/page_range_unsupported`） |
| `--limits LIST` | `k=v` 逗号列表：`bytes`、`pages`、`blocks`、`depth`、`inflate`、`memory`（也接受 `max_*` 全名） | 全部 | 冻结默认（`io.h`） | 覆盖 `QwLimits`；`0` 表示使用默认；非法键/值 → 退出 2；超限 → 退出 6（`RESOURCE_LIMIT`） |

### 3.2 全局选项（所有动词之前）

| 选项 | 语义 |
|---|---|
| `--help` | 打印用法到 stdout，退出 0 |
| `--version` | 打印 `quirewise 0.4.0` 与 core 版本，退出 0 |
| `--list-providers` | 列出已编译/已注册 provider（替代 v0.3 的 `--libraries`），退出 0 |
| `--capabilities`（别名 `--providers`） | 打印 `qw_registry_describe_json()` 生成的能力描述 JSON 到 stdout，退出 0（发布矩阵唯一来源） |
| `--quiet` | 抑制 stderr 上的 warning/loss/repair 摘要（错误仍然输出） |
| `--` | 选项终止符；其后所有参数按输入路径处理 |
| `-` | 作为输入 = stdin；作为 `-o` 值 = stdout |

**禁止**出现的旧选项：`--check`（已移除，见 §6）、`--pdfa`（被 `--profile` 取代）、`--libraries`（被 `--list-providers` 取代）、`--library`、`--page`、`--pdf-pages`、`--sheet`、`--audio-track`、`--archive-password`、`--font-file`、`--mdd`。旧选项一律退出 2，并在 stderr 给出替代项（如 `--pdfa is replaced by --profile pdf/a-2b`）。

`--pages` 与 `REPAIR` 的交互：修复读取分页范围时，provider **必须**在修复后仍只返回请求范围；否则 `UNSUPPORTED`。

---

## 4. 退出码

退出码与 `QwErrorCategory` 一一映射；`0` 表示成功（允许带已声明的 warnings/losses；
R3 修复成功也返回 0，但必须有标记）。

| 退出码 | 类别 | 触发 |
|---|---|---|
| `0` | — | 操作完成 |
| `2` | `INPUT`（用法） | 参数解析失败、组合冲突、缺少必填、非法枚举、未知选项、未知动词、重复单值选项、`-o -` 与 `--json` 同用、第二个输入（G1） |
| `3` | `UNSUPPORTED` | 未知/未编译目标、视图不兼容、视图缺失、provider 不支持页范围/profile |
| `4` | `FORMAT` / `DECODE` | 输入格式损坏、未识别、JSON 语法或 schema 错误 |
| `5` | `IO` | 文件不存在/不可读、写入失败、`io/exists`（缺少 `--overwrite`） |
| `6` | `RESOURCE` | `RESOURCE_LIMIT`（字节/页/块/深度/内存预算） |
| `7` | `INTERNAL` | `OUT_OF_MEMORY`、`INTERNAL`（契约违背，需报告缺陷） |
| `8` | `RESOURCE`（取消） | `QW_STATUS_ERR_CANCELLED` |
| `9` | `SECURITY` | `QW_STATUS_ERR_SECURITY` |

状态→退出码映射由 `QwErrorCategory` 决定：`QW_STATUS_ERR_INVALID_ARGUMENT`、`EMPTY`
→ 2；`FORMAT`、`DECODE` → 4；`UNSUPPORTED`、`EXTERNAL_DECODER_REQUIRED` → 3；
`IO` → 5；`RESOURCE_LIMIT` → 6；`CANCELLED` → 8；`SECURITY` → 9；
`OUT_OF_MEMORY`、`INTERNAL` → 7。

规则：

- 每个失败在 stderr 输出一行 `error: <code>: <message>`。
- 声明过的 losses **不**导致非 0 退出；warnings/losses/repair actions 只作为诊断输出。
- G1 只有单输入，因此没有“批量最严重者”规则；G2 引入批量后按 `3 > 9 > 8 > 4 > 5 > 6 > 7 > 2 > 0`
  取最严重者，并在批次结束输出计数。

---

## 5. stdout / stderr 约定

### 5.1 stdout（只放数据）

- 只输出该命令请求的数据：IR JSON（`read`）、text（`read --text`）、metadata JSON、报告 JSON（`write`/`convert --json`）、能力 JSON（`--capabilities`）、帮助/版本。
- 输出为 UTF-8、无 BOM、行尾统一 `\n`；IR JSON 与报告 JSON 以换行结尾。
- **禁止**在 stdout 输出进度、warning、错误、颜色控制符。
- `read`/`write`/`convert` 的二进制目标输出：只有显式 `-o -` 才写 stdout。G1 不检测 TTY；脚本误用由用户负责，G2 再加入终端保护（退出 2）。文本目标（`txt`/`md`/`html`）允许直接写 stdout。
- 管道/重定向下输出顺序确定，内容确定性由 core 保证。

### 5.2 stderr（诊断）

- 错误行格式：

```text
error: <code>: <message>
  location: <location>          (可选)
  remediation: <remediation>    (可选)
```

- warning 行格式：

```text
warning: <code>: <message>      (location: <location> 可选)
```

- 修复行格式：

```text
repair: <R1|R2|R3> <damage>: <code>: <detail>  (confidence: 0.xx 可选)
```

- `--json` 时 stderr 仍输出人类摘要；机器消费者只读 stdout。
- loss 行格式：`loss: <feature>/<severity>: <detail>`。
- 退出前不刷新无关状态；**禁止**把密码或文档内容写入 stderr。

### 5.3 批量命名规则（G2）

> G1 不实现批量；以下规则为 v1.0 目标，G2 冻结后生效。


`--out-dir DIR` 下输出名：`convert` 为 `<输入主名>.<目标扩展名>`（扩展名按目标格式取规范扩展名：`pdf`→`.pdf`、`azw3`→`.azw3`、`md`→`.md`、`txt`→`.txt` 等）；`read` 为 `<输入主名>.ir.json`（`--json`）、`<输入主名>.txt`（`--text`）、`<输入主名>.metadata.json`（`--metadata`）。同名冲突：第二个及以后**禁止**静默覆盖，按 `io/exists` 失败（`--overwrite` 时覆盖）。

---

## 6. `--check` 的移除与替代

- v0.4 **移除**公开 `--check`：验证不再是公开产品功能，验证/质量门禁内部化到 conformance（计划 §1.4、§13.3）。
- 替代手段：
  1. `quirewise read INPUT --json`（或 `read INPUT`）：只读、不写输出；退出码即“能否读取”的结论，IR JSON 即结构证据。
  2. `read INPUT --metadata`：只取元数据，快速检查；
  3. `convert INPUT --to txt -o -`：以可读文本抽查内容（文本目标允许 stdout）；
  4. `--limits`：验证资源上限行为；
  5. `--repair`：验证损坏输入的可恢复性（R1/R2/R3 结果显式）。
- v0.3 中 `--check` 的“校验输入可读、不写输出”语义由第 1 项承接；“音频容器 check-only”等 T3 能力在 v0.4 通过 `read` 的 detect/识别路径体现（T3 允许无视图文档，见 `IR_V1_SPEC.md` §2）。
- `--check` 出现时：退出 2，stderr 提示 `--check was removed; use "read" (optionally with --json/--metadata) for read-only validation`。

`--pdfa` → `--profile`：旧 `--pdfa 1b|2b|3b` 的等价形式为 `--profile pdf/a-1b|pdf/a-2b|pdf/a-3b`；`--pdfa` 出现时退出 2 并给出等价替代。profile 仅为可选写特性，不纳入 T1 认证门槛（计划 §18 第 2、6 项）。

---

## 7. 示例

### 7.1 read

```sh
# 规范 IR JSON 到 stdout
quirewise read report.docx

# IR JSON 写入文件
quirewise read book.epub --json -o book.ir.json

# 只取纯文本（按 Flow 视图文档顺序）
quirewise read report.docx --text -o report.txt

# 指定视图 + 页范围
quirewise read manual.pdf --text --view fixed --pages 3-7

# 只查元数据
quirewise read paper.pdf --metadata

# 损坏文件修复读取（R2），并把修复标记写到 stderr
quirewise read broken.pdf --repair R2 --json -o broken.ir.json

# stdin 输入（magic 不可靠时用 --format 提示）
cat sample.txt | quirewise read - --format txt --json
```

### 7.2 write

```sh
# IR JSON -> PDF
quirewise write doc.ir.json --to pdf -o doc.pdf

# IR JSON -> EPUB（显式选择 Flow 视图）
quirewise write doc.ir.json --to epub --view flow -o doc.epub

# PDF/A profile（可选写特性）
quirewise write doc.ir.json --to pdf --profile pdf/a-2b -o doc-pdfa.pdf

# 覆盖已有目标
quirewise write doc.ir.json --to pdf -o doc.pdf --overwrite

# 限制输入字节预算
quirewise write doc.ir.json --to txt --limits bytes=1048576 -o doc.txt
```

### 7.3 convert

```sh
# 单文件转换
quirewise convert report.docx --to pdf -o report.pdf

# EPUB -> MOBI
quirewise convert book.epub --to mobi -o book.mobi

# 批量（G2）：Markdown -> TXT
quirewise convert *.md --to txt --out-dir txt-out

# 损坏 PDF 修复读取后转 DOCX
quirewise convert damaged.pdf --to docx --repair R1 --out-dir recovered

# 只输出操作报告 JSON（stdout），目标写文件
quirewise convert book.epub --to azw3 -o book.azw3 --json

# 显式视图把 presentation 投影为 PDF
quirewise convert deck.pptx --to pdf --view fixed -o deck.pdf
```

### 7.4 能力矩阵

```sh
# 生成的能力描述 JSON（唯一发布矩阵来源）
quirewise --capabilities > capability.json
quirewise --providers > capability.json      # 同一输出的别名

# 列出已编译 provider
quirewise --list-providers
```

**能力矩阵规则**：发布的支持矩阵**必须**由 `--capabilities`（即 `qw_registry_describe_json`）+ conformance 结果生成；**禁止**手写支持表、**禁止**在 CLI 帮助文本中硬编码支持列表。帮助文本只描述动词/选项/退出码，格式能力从注册表动态列出或省略。

---

## 8. 参数解析规则（实现约束）

1. 动词必须是第一个非全局参数；未知动词 → 退出 2。
2. 选项与输入可混排，但 `--` 之后全部按路径处理；`-` 是合法输入/输出值。
3. 同一单值选项重复出现 → 退出 2（**禁止**“后者覆盖前者”的歧义行为）。
4. `read`：恰好 1 个输入（G1）；`--to`/`--profile`/`--overwrite` 非法；`--format`/`--repair`/`--pages`/`--limits` 合法；`--view` 仅在 `--text` 时合法；`--json`/`--text`/`--metadata` 三选一（缺省 `--json`）。
5. `write`：恰好 1 个输入；`--to` 必填；必须给 `-o`（G1；`--out-dir` 为 G2）；`--repair`/`--pages`/`--format` 非法；`--json` 仅影响报告输出。
6. `convert`：恰好 1 个输入（G1）；`--to` 必填；必须给 `-o`；`--repair`/`--pages`/`--view`/`--profile`/`--format` 合法。
7. `write`/`convert` 中 `-o -`（数据输出到 stdout）与 `--json`（报告输出到 stdout）**禁止**同用 → 退出 2；两者同时需要 stdout 时用户必须先落盘再读取。
8. `--limits` 取值映射：`bytes`→`max_bytes`、`pages`→`max_pages`、`blocks`→`max_blocks`、`depth`→`max_depth`、`inflate`→`max_inflate_ratio`、`memory`→`max_memory`；未知键/非数字/溢出 → 退出 2；0 交给 `qw_limits_apply_defaults`。
9. `--pages`：A、B 为 1 基正整数且 A ≤ B；`A-` 表示到末页（`page_last = SIZE_MAX` 语义由 CLI 映射为“无上界”，provider 侧按末页处理）；`-B` 非法（缺少起点）→ 退出 2。
10. 路径参数不做通配符展开（由 shell 负责）；Windows 下同样如此。
11. 文件不存在/不可读属于操作失败（退出 5，`io/open_failed`），不是用法错误；目录不存在（`--out-dir`，G2）属于用法错误（退出 2）。

---

## 9. 运行环境

- 零运行时依赖：CLI 只链接 core + 已编译 provider（C11 + OS 基础能力）。
- 无网络、无服务、无 MCP/GUI。
- 不读取配置文件决定格式能力；能力只看注册表。
- 日志/报告路径由参数显式给出；**禁止**写入用户主目录缓存。
- 密码只经 `--password` 传入（进程参数可见性风险在用户文档说明）；**禁止**写入任何输出/报告。
