# Quirewise 修复规范（v0.4）

> 维护说明：本规范由 `quirewise-cli` 维护；语料与准入由 `quirewise-cli/tests/conformance/corpus.lock.json` 与各功能仓 `corpus-manifest.json` 约束，通用校验由 `quirewise-check` 承担。


> 状态：G0 冻结
> 规范性来源：`repair.h`、`report.h`、`api.h`（`QwReadOptions.repair_level`）、`V0.4_PLAN.md` §6.4、§11、附录 D。
> 规范词：**必须**、**禁止**、**应当**、**可以**。

---

## 1. 修复是读模式，不是公开动词

- 公开功能只有 `read`/`write`/`convert` 三个动词。**禁止**新增 `repair`/`validate` 动词（ADR-0006）。
- 修复通过 `QwReadOptions.repair_level`（`QwRepairLevel`）请求；`qw_convert` 通过 `QwConvertOptions.repair_level` 透传给读路径。
- 修复是 `read_tier` 的属性，不是 `write_tier`：provider 用 `read.repair_levels` 位掩码声明支持等级；**禁止**在 `write` 描述中声明修复能力。
- 修复产物是普通 Document；**禁止**把修复信息写进 IR 内容字段。修复动作只存在于 `QwReport`（`QwRepairAction`），不进入 IR JSON（IR v1 无 repair 字段）。
- **R3 结果一律标记**：任何使用 R3 深度重建的读取**必须**在报告中留下等级为 `R3` 的 `QwRepairAction`，并追加 warning `repair/r3_used`；CLI 必须把该事实输出到 stderr 与 `--json` 报告。

```c
typedef enum QwRepairLevel {
    QW_REPAIR_NONE = 0,  /* 不修复 */
    QW_REPAIR_R1   = 1,  /* 重建结构 */
    QW_REPAIR_R2   = 2,  /* 内容打捞 */
    QW_REPAIR_R3   = 3   /* 深度重建（尽力） */
} QwRepairLevel;
```

`read.repair_levels` 使用 `QW_REPAIR_MASK(level)` 位掩码（`QW_REPAIR_MASK_R1/R2/R3`）。

### 1.1 降级语义

- 请求等级超出 provider `repair_levels` 时，`qw_read` 把等级降为 `QW_REPAIR_NONE` 并写 warning `read/repair_unsupported`（location=provider id）；provider **禁止**自行降级却不报告（`api.c` 已实现该降级）。
- 请求等级是**上限**而非约定：provider 可以在更低等级内完成；实际使用的每个动作必须按其真实等级记录在 `QwRepairAction.level`。
- 等级递进：请求 `R2` 表示允许 R1/R2 手段；请求 `R3` 表示允许 R1/R2/R3 手段。**禁止**把 R2/R3 的动作伪装成 R1。

---

## 2. 等级定义

| 等级 | 名称 | 定义 | 产出要求 |
|---|---|---|---|
| **R1** | 重建结构 | 重建索引/目录/记录表（PDF xref/EOF、ZIP 中央目录、PDB 记录表、XML 闭合、OLE 目录），使文件可被重新解析 | 修复后结构必须可被本 provider 重新读取；**禁止**伪造缺失条目 |
| **R2** | 内容打捞 | 扫描对象/本地头/流，恢复可读页面、文本、图片、资源 | 内容只来自输入中实际存在的字节；缺失部分进 loss/repair 记录 |
| **R3** | 深度重建 | 缺失对象、流长度、交叉引用、嵌入字体/图像等深度重建；**尽力而为** | 结果**必须**显式标记；失败必须显式（不得静默） |

R3 不是 T1 通过门槛（计划 §1.9）：T1 修复认证覆盖 R1+R2；R3 只要求“显式、可验证、不崩溃、不伪造”。

---

## 3. 损坏分类（`QwDamageKind`）

| 值 | JSON 名 | 定义 | 典型表现 |
|---|---|---|---|
| `QW_DAMAGE_TRUNCATED` (0) | `truncated` | 头部/尾部/中部截断 | 文件短于声明长度、最后一个对象/页不完整 |
| `QW_DAMAGE_STRUCTURE` (1) | `structure` | 结构损坏 | xref、ZIP 中央目录、PDB 记录表、XML 标签、OLE 目录 |
| `QW_DAMAGE_LENGTH` (2) | `length` | 长度/偏移错误 | 流长度与声明不符、条目 offset 越界、记录长度字段错 |
| `QW_DAMAGE_CONTENT` (3) | `content` | 内容损坏 | 压缩流、嵌入对象、图像、字体数据损坏 |
| `QW_DAMAGE_ENCODING` (4) | `encoding` | 编码/BOM 问题 | 非法 UTF-8、codepage 混淆、BOM 缺失/多余 |
| `QW_DAMAGE_CONTAINER` (5) | `container` | 容器缺失/错序 | 缺中央目录/OPF、条目顺序错、多卷缺失 |

`qw_damage_name()` 返回上表 JSON 名；**禁止**改变既有值/名字（append-only）。

---

## 4. 每格式 R1/R2/R3 策略（计划 §11.3）

| 格式 | R1 策略 | R2 策略 | R3 策略 |
|---|---|---|---|
| PDF | 重建 xref/EOF、对象扫描 | 恢复页/文本/图片（按页对象扫描） | 缺失对象、流长度、字体/图像对象尽力 |
| DOCX/ODT | ZIP 中央目录、XML 闭合、关系重建 | 恢复部件/关系/媒体 | 缺失部件尽力 |
| PPTX/ODP | ZIP 中央目录、XML 闭合 | 恢复幻灯片/媒体 | 缺失关系/母版尽力 |
| XLSX/ODS | ZIP 中央目录、XML 闭合 | 恢复工作表/共享字符串 | 缺失样式尽力 |
| EPUB | ZIP + `META-INF/container.xml`/OPF 修复 | 恢复章节/媒体 | 缺失 spine/元数据尽力 |
| MOBI/AZW3 | PDB 记录表重建 | 恢复记录/文本/图片 | 缺失记录尽力 |
| FB2 | XML 闭合/编码修复 | 恢复章节/文本 | —（不承诺） |
| HTML/MD/TXT | 编码/BOM/换行/截断处理 | 恢复可读文本 | —（不承诺） |

每个 T1 provider **必须**按此表实现并给出语料证据；允许实现更多，**禁止**声称支持但实际不做。

### 4.1 损坏矩阵（计划附录 D 的规范映射）

单元格 = 覆盖该损坏类型所需的**最低承诺等级**；`—` 表示不承诺（返回 error 或不做）。

| 格式 | 截断 | xref/目录 | XML/关系 | 流/长度 | 嵌入对象 |
|---|---|---|---|---|---|
| PDF | R2 | R1 | — | R3 | R3 |
| DOCX/ODT | R2 | R1 | R1/R2 | — | R2 |
| PPTX/ODP | R2 | R1 | R1/R2 | — | R2 |
| XLSX/ODS | R2 | R1 | R1/R2 | — | R2 |
| EPUB | R2 | R1 | R1/R2 | — | R2 |
| MOBI/AZW3 | R2 | R1 | — | R3 | R2 |
| FB2 | R2 | — | R1/R2 | — | — |
| HTML/MD/TXT | R2 | — | R2 | — | — |

说明：`R1/R2` 表示结构可先由 R1 建骨架、内容再由 R2 打捞；单格只写 `R1` 表示结构修复即足以恢复可解析内容，单写 `R2` 表示需要内容打捞。

---

## 5. 修复动作报告（`QwRepairAction`）

```c
typedef struct QwRepairAction {
    QwRepairLevel level;
    QwDamageKind damage;
    const char *code;      /* 稳定 token，如 "pdf/rebuild_xref" */
    const char *detail;    /* 人可读说明 */
    double confidence;     /* 0..1 */
    int has_confidence;
} QwRepairAction;
```

| 字段 | 规则 |
|---|---|
| `level` | 动作**实际使用**的等级（R1/R2/R3）；**禁止**把 R3 动作标成 R1 |
| `damage` | 该动作针对的损坏分类（§3） |
| `code` | `domain/reason`（见 `ERROR_TAXONOMY.md` §4），如 `pdf/rebuild_xref`、`docx/zip_central_directory_rebuilt`、`txt/replace_invalid_utf8`；**禁止**可变文本 |
| `detail` | 事实性描述（“rebuilt xref for 128 objects”“12 malformed bytes replaced”）+ 恢复/丢弃数量；**禁止**猜测内容 |
| `confidence` | 0..1；无法估计时 `has_confidence = 0`，**禁止**编造 |
| `has_confidence` | 0/1 |

报告规则（`report.h`）：

- 每个修复决策/区域一条 action；顺序稳定（按处理顺序）。
- 成功读取（即使只恢复了一部分）返回 `QW_OK` + repair actions + warnings/losses；**禁止**用 error 表达“部分恢复”。
- 修复失败返回非 0；`QwError.partial = 1` 若已恢复部分内容。
- **R3 必须有标记**：至少一条 `level = QW_REPAIR_R3` 的 action + warning `repair/r3_used`；如果请求 R3 但实际未做任何 R3 动作，也**必须**用 warning 说明“R3 请求未触发/不适用”（`repair/r3_not_attempted`），不得让调用者误以为做过深度重建。
- **R1/R2 结果也必须可审计**：每个被重建的结构/被打捞的内容块都要有对应 action 或 loss；空报告 + 成功状态视为缺陷。
- 修复动作**不进入 IR JSON**；消费者只能通过 `QwReport` 得知。使用修复读取时**禁止**传 `report = NULL`（契约要求；core 当前不强制，conformance 视为违背）。

---

## 6. 禁止事项（计划 §11.5）

- **不 OCR**：扫描件没有文本层时，**禁止**生成文本；只有图像块/空文本，且按 T2 处理。
- **不伪造内容**：**禁止**补全缺失文本、猜测标题/作者、生成占位字符、用“合理默认”填充表格单元格。
- **不破解密码**：加密输入无密码 → `SECURITY` + `<domain>/password_required`；**禁止**暴力/字典/已知明文攻击；**禁止**“绕过”加密伪装成成功。
- **不做磁盘/文件系统恢复**：只处理输入字节流，**禁止**访问卷/回收站/临时目录。
- **不承诺 100% 恢复**：**禁止**在报告/文档中把部分恢复表述为“修复成功”；“成功”只表示“按声明的等级产出了可用结果”。
- **不静默丢弃**：每个跳过/无法恢复的对象必须进 loss 或 repair/警告记录。
- **R3 结果不得当无损读取**：R3 文档的调用方必须能看到标记；库层通过 report，CLI 层通过 stderr/`--json`。

---

## 7. 修复语料与变异生成器

### 7.1 变异类别（计划 §11.6）

| 类别 | 生成方式 | 目标 |
|---|---|---|
| 截断 | 在头部/中部/尾部按边界（记录、对象、条目）截断 | 覆盖 `TRUNCATED` 与 R2 |
| 字节翻转 | 单字节/多字节，随机与“定向”（关键标记、长度字段） | 覆盖 `CONTENT`/`LENGTH` |
| 零填充 | 将区间写 0（结构区/内容区） | 覆盖 `STRUCTURE`/`CONTENT` |
| 偏移移动 | 删除/插入区间使后续偏移错位 | 覆盖 `LENGTH`/`CONTAINER` |
| 标记删除 | 删除 magic/键/目录项/EOF 标记 | 覆盖 `STRUCTURE`/`CONTAINER` |
| 编码破坏（附录 D 隐含） | 改 BOM、插入非法 UTF-8、混 codepage | 覆盖 `ENCODING` |
| 真实损坏样本 | 公开语料中的损坏文件（许可合规） | 真实分布 |

- 变异器**必须**记录 `(seed, 类别, 参数, 原始 sha256)`，同 seed 产出同变异（确定性）。
- 每格式建立“损坏矩阵”：格式 × 类别 × 等级（R1/R2/R3）× 期望结果。
- 变异语料放入 `damaged` 层（`CORPUS_POLICY.md`）；真实损坏样本按许可分层。

### 7.2 指标

| 指标 | 定义 | 判定 |
|---|---|---|
| 恢复率 recovery rate | `恢复的单元数（页/文本/图片/表格/记录） / 干净基线的同类单元数` | 按格式/等级/损坏类别分别统计；R1/R2 设阈值，R3 仅记录 |
| 输出合法率 output validity | 修复输出通过外部 oracle/格式校验的比例 | R1/R2 要求达到冻结阈值；R3 记录 |
| 误修率 false-repair rate | `声称恢复但输出非法/与干净基线矛盾/含伪造内容的案例数 / 修复案例数` | 目标为 0；任何伪造内容即视为失败 |
| 内容保真 | 修复输出与干净基线的文本 CER/结构化比对 | 记录趋势，不单独作为门槛 |
| 稳定性 | fuzz/变异下崩溃、泄漏、超时数 | 必须为 0 |

阈值数值冻结在 `quirewise-cli/tests/conformance/config/thresholds.json`（见 `CORPUS_POLICY.md` §8），本文不写数值。

### 7.3 修复输出验证

- 修复输出**必须**通过外部 oracle（如 PDF: pypdf/mutool/veraPDF；EPUB: EpubCheck）与至少一个非本仓库解析器。
- oracle 不可用（离线环境缺失）时该案例记为 `skipped`，**禁止**记为通过。
- 修复输出必须能被本 provider 重新读取，且 re-read 结果与修复 report 中的 claim 一致。

---

## 8. 修复路径的确定性、限制与取消

- 确定性：同一输入 + 同一 repair 选项 → 同一 Document、同一 repair action 顺序、同一输出字节；**禁止**时间/随机/字典序依赖。
- 限制：修复路径同样受 `QwLimits` 约束；对象扫描/解压必须检查 `max_bytes`、`max_blocks`、`max_inflate_ratio`、`max_memory`，超限返回 `RESOURCE_LIMIT`（**禁止**为了“修好”而无限扫描）。
- 取消：修复的扫描循环必须在记录/对象边界检查 `options->cancel`。
- fuzz：每个 T1 provider **必须**有独立的修复 fuzz target（`fuzz_<provider>_repair`），覆盖截断/结构/长度/内容/编码/容器六类变异。

---

## 9. 修复能力矩阵（G0 目标值）

| 格式 | read_tier | R1 | R2 | R3 | 认证门槛 |
|---|---|---|---|---|---|
| PDF | T1 | 是 | 是 | 尽力 | R1/R2 必须通过；R3 显式 |
| DOCX/ODT | T1 | 是 | 是 | 尽力 | 同上 |
| PPTX/ODP | T1 | 是 | 是 | 尽力 | 同上 |
| XLSX/ODS | T1 | 是 | 是 | 尽力 | 同上 |
| EPUB | T1 | 是 | 是 | 尽力 | 同上 |
| MOBI/AZW3 | T1 | 是 | 是 | 尽力 | 同上；修复质量 B 可接受（计划 §4.2 示例） |
| FB2 | T1 | 是 | 是 | 不承诺 | R1/R2 |
| HTML/MD/TXT | T1 | 是 | 是 | 不承诺 | R1/R2（TXT 参考实现：R1 归一 BOM/换行，R2 替换非法 UTF-8） |
| T2 格式 | T2 | 尽力 | 尽力 | 否 | 读时尽力打捞，不承诺修复 |
| T3 格式 | T3 | 否 | 否 | 否 | 不承诺 |

provider 的 `read.repair_levels` 是权威声明；本表是 G0 契约下限，实际以描述符 + conformance 报告为准。
