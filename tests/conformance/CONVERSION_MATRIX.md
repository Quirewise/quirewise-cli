# Quirewise 视图兼容转换矩阵（v0.4）

> 维护说明：本矩阵由 `quirewise-cli` 维护；语料与准入由 `quirewise-cli/tests/conformance/corpus.lock.json` 与各功能仓 `corpus-manifest.json` 约束，通用校验由 `quirewise-check` 承担。


> 状态：G0 冻结；G3 实测通过（2026-11-23，见 §4）
> 规范性来源：`api.c`（视图选择、loss 计算）、`provider.h`（`accepts`/`native_views`/`preserves`）、`V0.4_PLAN.md` §4.3、§7。
> 规范词：**必须**、**禁止**、**应当**、**可以**。

---

## 1. 定义

- **转换** = `read`（源 → Document IR）+ 视图选择 + `write`（IR → 目标）。不存在“格式对”硬编码路由。
- **writer 是投影**：writer 声明它能消费哪些视图（`accepts`），并把选中视图投影到目标格式；目标格式“原生视图”（`native_views`）只影响视图选择偏好。
- **视图兼容**：文档携带的某个视图 ∈ writer 的 `accepts`。视图不兼容 → `UNSUPPORTED`，**禁止**产出猜测结果。
- **tier 按方向计算**：`read_tier`、`write_tier`、`convert`（= T1 读 × T1 写 × 视图兼容）分别评级；修复等级属于 `read_tier` 属性。

---

## 2. T1 源与目标（来自计划 §4.3）

### 2.1 T1 读格式与 reader 视图

| 格式 | reader 必须产出的视图 | 读 tier | 备注 |
|---|---|---|---|
| PDF | `fixed`（读）；写目标需要 `flow` 时由 core 布局投影（ADR-0009） | T1 | 扫描件无文本层时仅 `fixed`：`fixed`→`flow` 目标自动降 T2 |
| DOCX、ODT | `flow` | T1 | |
| PPTX、ODP | `presentation` + `fixed` | T1 | `fixed` 为幻灯片按页的投影，供 PDF/Sheet 目标消费 |
| XLSX、ODS | `sheet` + `fixed` | T1 | `fixed` 为打印布局投影，供 PDF 目标消费 |
| EPUB | `flow` | T1 | |
| MOBI、AZW3 | `flow` | T1 | |
| FB2 | `flow` | T1 | |
| HTML、Markdown、TXT | `flow` | T1 | |

附加视图（如 PDF 的 `flow`）**必须**与主视图内容一致，且**必须**由同一 reader 在同一次读中产出（转换器不做视图合成）。

### 2.2 T1 写目标与 writer 能力

`preserves` 为 **T1 认证下限**（writer 可以声明更多，不得更少）；未列出的 feature 在本目标上视为“不保留”，必须在报告中声明 loss。

| 目标 | `accepts` | `native_views` | `preserves` 下限 | 写 tier |
|---|---|---|---|---|
| PDF | `flow`、`fixed` | `fixed` | text、layout、style、table、image、link、footnote、metadata | T1 |
| DOCX | `flow`、`fixed` | `flow` | text、style、table、image、link、footnote、metadata | T1 |
| EPUB | `flow`、`fixed` | `flow` | text、style、table、image、link、footnote、metadata | T1 |
| MOBI | `flow`、`fixed` | `flow` | text、image、link、metadata | T1 |
| AZW3 | `flow`、`fixed` | `flow` | text、image、link、metadata | T1 |
| HTML | `flow`、`fixed` | `flow` | text、style、table、image、link、footnote、metadata | T1 |
| Markdown | `flow`、`fixed` | `flow` | text、style、table、image、link、metadata | T1 |
| TXT | `flow`、`fixed` | `flow` | text | T1 |

说明：

- T1 writer 接受 `fixed` 是为了覆盖 `fixed` 来源（PDF）与 T2 降级（PPTX/XLSX → Flow 目标）的摊平投影；这**不**把该组合自动升为 T1。
- ODT/PPTX/ODP/XLSX/ODS/CSV/FB2 的原生写不在本版 T1 目标内，按 T2 处理（计划 §4.3）。
- `formula` 不在任何 T1 目标 `preserves` 下限中：公式写出时按值渲染，**必须**声明 `formula: content`。
- 目标格式的 tier/quality 最终以 conformance 结果为准；本表是 G0 的**契约下限**，不是发布矩阵（发布矩阵由描述符生成，见 `PROVIDER_CONTRACT.md` §8）。

---

## 3. 视图选择规则（精确顺序）

`qw_select_view()`（`api.c`）按以下顺序执行，转换与写共用：

1. **显式视图**（`QwWriteOptions.view` / `QwConvertOptions.view` ≥ 0）：
   1. 值 > `QW_VIEW_SHEET` → `INVALID_ARGUMENT` + `write/view`；
   2. `!(writer.accepts & QW_VIEW_MASK(view))` → `UNSUPPORTED` + `write/view_not_accepted`；
   3. `!(document.view_mask & QW_VIEW_MASK(view))` → `UNSUPPORTED` + `write/view_absent`；
   4. 选中该视图。
2. `available = document.view_mask & writer.accepts`；若 `available == 0` → `UNSUPPORTED` + `convert/incompatible_views`。
3. `preferred = writer.native_views & available`；若非空，取其中**枚举序最低**的视图（flow < fixed < presentation < sheet）。
4. 否则取 `qw_document_native_view(document)`（顺序：fixed > presentation > sheet > flow）；若在 `available` 中则选中。
5. 否则取 `available` 中枚举序最低者。

**实现偏差**：计划 §7.1 表述为“否则保真度最高的兼容视图”；实现按枚举序取最低（flow 最优先），不是按“保真度”排序。契约以实现为准；conformance 固定该行为。

`read` 侧的 `options->view_hints` 只提示 reader 需要产出哪些视图，**不**参与写侧选择。

---

## 4. 梯队矩阵（源原生视图 × T1 目标）

单元格：视图路径 + 梯队（T1 = 认证；T2 = 尽力、未认证）。`Flow→Flow` 等写法指“源选中视图 → writer 的投影形态”。

| 源原生视图 → 目标 | PDF | DOCX | EPUB | MOBI | AZW3 | HTML | MD | TXT |
|---|---|---|---|---|---|---|---|---|
| **flow**（DOCX/EPUB/MOBI/FB2/HTML/MD/TXT） | Flow→Fixed **T1** | Flow→Flow **T1** | Flow→Flow **T1** | Flow→Flow **T1** | Flow→Flow **T1** | Flow→Flow **T1** | Flow→Flow **T1** | Flow→Flow **T1** |
| **fixed**（PDF） | Fixed→Fixed **T1** | Fixed→Flow **T1** | Fixed→Flow **T1** | Fixed→Flow **T1** | Fixed→Flow **T1** | Fixed→Flow **T1** | Fixed→Flow **T1** | Fixed→Flow **T1** |
| **presentation**（PPTX/ODP） | Presentation→Fixed **T1** | **T2** | **T2** | **T2** | **T2** | **T2** | **T2** | **T2** |
| **sheet**（XLSX/ODS） | Sheet→Fixed **T1** | **T2** | **T2** | **T2** | **T2** | **T2** | **T2** | **T2** |

补充：

- 扫描 PDF（仅 `fixed`，无文本层）→ Flow 目标：矩阵中 fixed 行为 **T2**（无 OCR，只有图像块/空文本；见 §7）。
- 任何 writer 未声明接受的视图组合 → `UNSUPPORTED`（§7）。
- 同族 `T1 源 → T1 目标` 的“视图兼容”是**必要条件**，不是充分条件：还须通过外部 oracle、无未声明 content loss、确定性等 G3 判据。

---

## 5. 预期损失矩阵

图例：

- `—`：预期无损失；
- `L`：`layout: structural`；
- `S`：`style`/`metadata: cosmetic`（视源内容是否存在）；
- `C(f1,f2)`：列出的 feature 为 `content` 级损失（**必须**在报告中声明）；
- `†`：core 的自动特征检测**不覆盖**该损失，**必须**由 writer 通过 `qw_report_add_loss()` 自报；未自报即为“未声明损失”（conformance 失败）。

| 源原生视图 → 目标 | PDF | DOCX | EPUB | MOBI/AZW3 | HTML | MD | TXT |
|---|---|---|---|---|---|---|---|
| **flow** | L†(分页近似) | S | S | S、C(table,footnote)† | S | S、C(footnote)† | S(metadata)、C(table,image,link,footnote) |
| **fixed** | — | L | L | L、C(table) | L | L | L、C(table,image) |
| **presentation**（T2） | L、C†(notes,chart) | L、S、C†(notes,chart) | 同左 | 同左 | 同左 | 同左 | L、C(image,table)、C†(notes,chart) |
| **sheet**（T2） | L、C(formula) | L、C(formula)、C†(表格摊平) | 同左 | 同左 | 同左 | 同左 | L、C(formula)、C†(表格摊平) |

说明：

- `flow` 行的 `L†`：Flow→Fixed 的分页/栏近似由 PDF writer 自报 structural layout；core 不自动生成（选中视图 = 文档原生 flow，不触发跨视图损失）。
- `fixed`/`presentation`/`sheet` 行的 `L` 由 core 自动生成（选中视图 ≠ 文档原生视图时）。
- `S` 是 cosmetic 级：目标丢失样式/元数据时由 core 自动生成（feature 检测到才生成）。
- `C` 不带 `†` 的条目由 core 按“文档 feature 存在且不在 `preserves` 中”自动生成；带 `†` 的由 writer 自报。
- MOBI/AZW3 的 `table` 不在 `preserves` 下限内：flow 表或 fixed 表一律按 content 声明（摊平为文本）；若某 writer 实际保留表格结构，应提升其 `preserves` 并更新本表。
- TXT 只保留 text；任何非 text feature 都必须在报告中声明。
- presentation/sheet 行整体为 T2；`accepts` 不支持时返回 `convert/incompatible_views`。

---

## 6. 无未声明内容损失：判定与计算

### 6.1 规则

1. **T1 转换禁止未声明的 content 级损失**。`content` 指文本字符、图片、表格单元格值、链接、脚注、公式的丢失。
2. 可声明损失：`content`/`structural`/`cosmetic` 均允许，但**必须**出现在报告中（IR `losses` + 操作 report）。
3. “未声明损失”定义：源文档存在 feature F，目标中 F 实际丢失，而报告中没有对应 F 的 loss 条目（或声明的 severity 低于实际损失）。
4. 认证同时要求**声明不虚报**：报告声明某 feature 不丢失，但 re-read 显示丢失，同样是缺陷（`preserves` 虚报）。
5. conformance 通过“源 feature 集 vs 目标 re-read feature 集 + 报告 loss 集”三向对比判定；只依赖 writer 自述不算通过。

### 6.2 core 的自动计算（`qw_write` / `qw_declare_conversion_losses`）

1. `qw_document_features(document)` 扫描 IR，得到 feature 位集：

| feature | 检测条件 |
|---|---|
| `text` | 存在 Flow 块/固定文本块/形状文本/non-empty Sheet 单元格/表格单元格 |
| `layout` | 存在 Fixed 页、Slide 或 Worksheet（容器级） |
| `style` | Flow/Shape 的 run 含 font_family/font_name/font_size>0/color/flags |
| `table` | 表格 `cell_count > 0`（Flow 表格、Fixed `has_table` 且非空、Shape 表格） |
| `image` | Flow figure、Fixed image 块、Shape image |
| `link` | run 的 `href` 非空 |
| `footnote` | Flow 块 kind = footnote |
| `formula` | Sheet 单元格 `formula` 非空 |
| `metadata` | metadata 任一字符串字段存在 |

2. 若选中视图 ≠ 文档原生视图：按原生视图追加 `layout: structural` 损失（fixed 重排为 flow / presentation 几何丢失 / sheet 几何丢失），并把 `layout` 从后续计算中排除。
3. `missing = present & ~writer.preserves`；按固定顺序生成 loss：text、table、image、link、footnote、formula、style、metadata；severity 按 `IR_V1_SPEC.md` §11.2 映射（content / content / content / content / content / content / cosmetic / cosmetic）。
4. 去重：若 report 中同一 feature 已有任意 severity 的 loss，跳过（由 `qw_report_loss_severity` 判断）。
5. 之后 writer 运行，可继续 `qw_report_add_loss()` 追加投影损失；报告顺序 = core 计算顺序 + writer 追加顺序。

### 6.3 检测盲区（writer 必须自报）

core 检测是**下限**，以下损失必须由 writer 自报（否则 conformance 判未声明）：

- Fixed 视图文字 run 的样式/链接（检测只看块类型）；
- Sheet 的表格结构（检测只认 layout/text/formula）；
- Presentation 的 chart/notes；
- Flow→Fixed 的分页/栏近似；
- Fixed/扫描件→Flow 的重排；
- 目标格式不支持的形状、动画、批注、嵌入对象、公式渲染偏差；
- 任何“值保留但结构变化”的 feature（如表格摊平：需声明 table）。

---

## 7. 不支持组合与必需错误码

| 情形 | 结果 | 必需 code（`QwStatus`） |
|---|---|---|
| 显式视图值非法 | 失败 | `write/view`（`INVALID_ARGUMENT`） |
| 显式视图 writer 不接受 | 失败 | `write/view_not_accepted`（`UNSUPPORTED`） |
| 显式视图文档没有 | 失败 | `write/view_absent`（`UNSUPPORTED`） |
| `document.view_mask ∩ writer.accepts == 0` | 失败 | `convert/incompatible_views`（`UNSUPPORTED`） |
| 目标无 writer | 失败 | `write/unsupported_target`（`UNSUPPORTED`） |
| 源无 reader | 失败 | `read/unsupported_format`（`UNSUPPORTED`） |
| 内容检测失败且无 hint | 失败 | `detect/no_match`（`FORMAT`） |
| 加密输入无/错密码 | 失败 | `<domain>/password_required`、`<domain>/password_incorrect`（`SECURITY`） |
| 请求的页范围 provider 不支持 | 失败 | `<domain>/page_range_unsupported`（`UNSUPPORTED`） |
| 请求的 profile writer 不支持 | 失败 | `<domain>/profile_unsupported`（`UNSUPPORTED`） |
| 超资源上限 | 失败 | `io/byte_budget` 或 `<domain>/limit_*`（`RESOURCE_LIMIT`） |
| 取消 | 失败 | `CANCELLED`（core 或 provider 检测） |

不可转换族（默认 T2，不是 T1）：

- Sheet → Flow（DOCX/EPUB/MOBI/HTML/MD/TXT）：表格摊平，T2；
- Presentation → Flow（同上）：形状/版式摊平，T2；
- Fixed（扫描，无文本层）→ Flow：无 OCR，只有图像块/空文本，T2；
- Sheet → PDF / Presentation → PDF 是 T1；
- 任何视图不兼容组合：`UNSUPPORTED`，**禁止**产出猜测结果。

对 T2 组合，CLI/库消费者必须能区分“T2 成功（有损失声明）”与“T1 认证成功”；tier 由描述符与 conformance 结果给出，不由调用方猜测。

---

## 8. T1 转换示例（计划 §7.2 全量，10 条）

计划 §7.2 共 10 行示例（任务书称 9 条，按计划原文全量收录）。表中“view path”为源视图 → writer 投影视图；损失列为预期 severity，`†` 表示 writer 必须自报。

| # | 源 → 目标 | view path | 选中视图 | tier | 预期损失 | 说明 |
|---|---|---|---|---|---|---|
| 1 | PDF → MOBI | Fixed → Flow | flow（PDF reader 的文本层） | T1 | `layout: structural`；`style: cosmetic`；`table: content`†；text/image 无损失 | 文本/图保留；版式丢失显式声明 |
| 2 | PDF → DOCX | Fixed → Flow | flow | T1 | `layout: structural`；`style: cosmetic`；text/table/image 无损失 | 文本/表/图保留；版式近似 |
| 3 | DOCX → EPUB | Flow → Flow | flow | T1 | `style: cosmetic`（若源有样式）；content 无损失 | 结构/样式/图保留 |
| 4 | DOCX → PDF | Flow → Fixed | flow | T1 | `layout: structural`†（分页近似）；`style: cosmetic`；text/table/image 无损失 | 分页/字体嵌入；版式近似 |
| 5 | EPUB → MOBI | Flow → Flow | flow | T1 | `style: cosmetic`；`table: content`†、`footnote: content`†（若存在）；text/image 无损失 | 文本/图/章节保留 |
| 6 | MOBI → EPUB | Flow → Flow | flow | T1 | `style: cosmetic`（若存在）；content 无损失 | 文本/图/章节保留 |
| 7 | PPTX → PDF | Presentation → Fixed | fixed（PPTX reader 的 fixed 投影） | T1 | `layout: structural`（core 跨视图）；`style: cosmetic`；`text: content`†notes、`chart` 相关 content† | 文本/图/形状近似；备注与图表需显式声明 |
| 8 | XLSX → PDF | Sheet → Fixed | fixed（XLSX reader 的 print 投影） | T1 | `layout: structural`（core 跨视图）；`formula: content`；`style: cosmetic`；表格/数值无 loss | 表格/数值保留；分页近似；公式按值渲染需声明 |
| 9 | HTML → DOCX | Flow → Flow | flow | T1 | `style: cosmetic`；content 无损失 | 结构/图/链接保留 |
| 10 | Markdown → PDF | Flow → Fixed | flow | T1 | `layout: structural`†（分页近似）；`style: cosmetic`；text/image/link 无损失 | 文本/图/代码块保留 |

---

## 9. 转换的 report 语义

- `qw_convert()` 等价于 `qw_read()` + `qw_write()`，**共享同一个 `QwReport`**：read 的 warnings/losses/repair actions 与 write 的 losses 合并；core 在 read 成功时把 warnings/losses 复制进 Document，因此序列化文档与报告一致。
- 转换失败时：`*out_document = NULL`（convert 内部文档释放），报告必须含 `QwError`；已写出的 sink 字节由原子 sink 丢弃。
- 转换成功时：即使存在 `structural`/`cosmetic` 损失也返回 `QW_OK`；**content** 损失允许但必须声明（T1 认证门槛是“未声明 = 0”，不是“content = 0”）。
- T1 组合的认证证据 = 外部 oracle 通过 + 损失声明与实测一致 + 确定性双跑一致 + 无未声明 content loss。


---

## 4. G3 实测（2026-11-23）

实测入口：`quirewise-cli` 集成运行器（`tests/conformance/runner.py`）的 `conversion-matrix` case，对每种 T1 读格式取一个代表语料，
向全部 8 个 T1 写目标转换，每次转换执行两遍。结果：

| 项 | 结果 |
|---|---|
| 代表格式 | 14（TXT/HTML/Markdown/PDF/DOCX/ODT/PPTX/ODP/XLSX/ODS/EPUB/FB2/MOBI/AZW3） |
| 目标 | 8（TXT/HTML/Markdown/DOCX/PDF/EPUB/MOBI/AZW3） |
| 转换组合 | 112（全部 exit 0） |
| 确定性 | 112/112 两次输出字节一致 |
| 输出头校验 | PDF `%PDF-`、DOCX/EPUB `PK\x03\x04`、文本族 UTF-8 |
| 内容 loss 声明 | 表格/图片/链接/公式在 writer 未保留时均有 `loss:` 报告 |
| 视图兼容 | fixed/sheet/presentation → flow 由 core 投影，转换不返回 UNSUPPORTED |

已知声明性限制（均有 loss 或 warning）：

- PDF：图片未嵌入（占位 + `pdf/image_not_embedded`），layout 由 core 投影；
- MOBI/AZW3：图片未嵌入（alt 文本 + `ebook/image_not_embedded`）；
- TXT：仅保留文本；DOCX/PDF/EPUB/MOBI/AZW3 不保留 footnote；
- 样式/元数据等 cosmetic loss 由 writer 能力声明表达，不计入 content loss。
