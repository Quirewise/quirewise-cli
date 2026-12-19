# Quirewise v0.4 —— T1 修复矩阵

> 维护说明：本矩阵由 `quirewise-cli` 维护；语料与准入由 `quirewise-cli/tests/conformance/corpus.lock.json` 与各功能仓 `corpus-manifest.json` 约束，通用校验由 `quirewise-check` 承担。


> 日期：2026-11-23
> 范围：the v0.4 plan (historical) §G4（T1 修复）与 §6.4 修复模型
> 状态：**G4 完成**：R1/R2 全部 14 个 T1 格式通过；R3 由 PDF 与 EPUB 声明并验证，其余格式明确未声明

---

## 1. 语义

修复不是第四个公开动词，而是 read 模式（`--repair R1|R2|R3`）：

| 级别 | 语义 | 约束 |
|---|---|---|
| R1 | 重建结构（索引、目录、记录表、根元素） | 不改变内容，只恢复容器/结构 |
| R2 | 打捞内容（文本、页面、资源） | 只输出原始字节中已存在的内容，不伪造 |
| R3 | 深度重建（缺失对象、流长度、xref） | 尽力而为，按格式声明；**尚未启用** |

每次修复必须同时产生 warning 与 `repair:` 动作；无法修复时必须显式失败。

---

## 2. 矩阵

| 格式 | R1 | R2 | R3 | 证据 |
|---|---|---|---|---|
| TXT | ✅ 去除 NUL 填充 | ✅ 非法 UTF-8 → U+FFFD | — | `txt-damaged-01/02` |
| HTML | ✅ EOF 闭合未闭合元素 | ✅ 截断标记打捞 | — | `html-damaged-01/02` |
| Markdown | ✅ EOF 闭合围栏 | ✅ 同上（R2 蕴含 R1） | — | `md-damaged-01/02` |
| PDF | ✅ 扫描对象重建 xref | ✅ 页面/内容打捞 | ✅ 从孤儿 Page 对象重建页树 | `pdf-damaged-01/02/03` |
| DOCX | ✅ 主部件重定位扫描 | ✅ 剩余 XML 文本打捞 | — | `docx-damaged-01/02` |
| ODT | ✅ content.xml 重定位 | ✅ 剩余 XML 文本打捞 | — | `odt-damaged-01/02` |
| PPTX | ✅ presentation.xml 重定位 | ✅ 幻灯片文本打捞 | — | `pptx-damaged-01/02` |
| ODP | ✅ content.xml 重定位 | ✅ 幻灯片文本打捞 | — | `odp-damaged-01/02` |
| XLSX | ✅ workbook.xml 重定位 | ✅ 单元格文本打捞 | — | `xlsx-damaged-01/02` |
| ODS | ✅ content.xml 重定位 | ✅ 单元格文本打捞 | — | `ods-damaged-01/02` |
| EPUB | ✅ 扫描 OPF 重建容器 | ✅ 章节原始字节打捞 | ✅ 从章节文件重建 spine | `epub-damaged-01/02/03` |
| FB2 | ✅ 以 body 重建根元素 | ✅ 未闭合 body 的段落打捞 | — | `fb2-damaged-01/02` |
| MOBI | ✅ 扫描 MOBI 头重建记录表 | ✅ HTML 原始字节打捞 | — | `mobi-damaged-01/02` |
| AZW3 | ✅ 同 MOBI | ✅ HTML 原始字节打捞 | — | `mobi-damaged-03/05` |

### 负例（禁止假修复）

| 用例 | 期望 |
|---|---|
| `mobi-damaged-04`（not-mobi） | R1 显式失败 |
| `negative-docx-01` | R1 显式失败 |
| `negative-pdf-01` | R1 显式失败 |
| `negative-epub-01` | R1 显式失败 |

### R3 分格式声明

| 格式 | R3 | 实现 | 语料 |
|---|---|---|---|
| PDF | ✅ | 页树为空时扫描全部对象中的 `/Type /Page`，重建页列表与内容流 | `pdf-damaged-03` |
| EPUB | ✅ | OPF 缺失/不可解析时从 `.xhtml/.html` 部件重建 spine，逐章结构化读取 | `epub-damaged-03` |
| 其余 12 个 T1 格式 | — | 未声明 R3：没有可信的深度重建路径；provider 只声明 `R1|R2`，请求 R3 会被核心拒绝 | — |

未声明的格式不会被矩阵标为通过；provider 能力矩阵与修复矩阵一致。

---

## 3. 验证

| 验证 | 结果 |
|---|---|
| conformance cases | **77/77** |
| conformance checks | **2319** |
| 修复矩阵 case | 14 个 T1 格式 R1/R2 声明 + R3 声明格式的 R3 语料 |
| 恢复率 | 30/30 可恢复用例（100.0%） |
| 负例拒绝率 | 4/4（100.0%） |
| R1 损坏语料 | 14 个格式全部通过并产生 `repair:` + warning |
| R2 损坏语料 | 14 个格式全部通过并产生 `repair:` + warning |
| 负例 | 4 个不可修复输入全部显式失败（无误修复） |
| 确定性 | 修复输出参与双跑字节一致检查 |
| ASan/UBSan/LSan | CLI 19/19 |
| 单测 | core 7/7、txt 11/11、pdf 10/10、office 9/9、ebook 9/9（含修复用例） |

---

## 4. 复现

```powershell
python quirewise-cli/tests/conformance/runner.py `
  --quirewise build/quirewise.exe `
  --report build/conformance/conformance.json `
  --schema-dir ../quirewise-core/schema
```

单独验证：

```powershell
quirewise read path\to\broken.docx --format docx --repair R2 --json
quirewise convert path\to\relocated.xlsx --format xlsx --to txt --repair R1 -o out.txt
```

---

## 5. 剩余

| 项 | 状态 |
|---|---|
| T1 R1/R2 全覆盖 | ✅ |
| 误修复负例 | ✅ |
| R3 深度重建 | ✅ PDF/EPUB；其余格式明确未声明 |
| 恢复率指标 | ✅ conformance `repair_summary`：恢复率、负例拒绝率、按级别/格式统计 |
