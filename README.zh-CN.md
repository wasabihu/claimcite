# claimcite 引用核查

[![PyPI version](https://img.shields.io/pypi/v/claimcite?color=0f766e)](https://pypi.org/project/claimcite/)
[![GitHub Marketplace](https://img.shields.io/badge/GitHub%20Marketplace-Action-2088FF?logo=githubactions&logoColor=white)](https://github.com/marketplace/actions/claimcite)
[![在线免装体验](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-%E6%B5%8F%E8%A7%88%E5%99%A8%E5%85%8D%E8%A3%85%E7%9B%B4%E6%9F%A5-0f766e?logo=googlechrome&logoColor=white)](https://wasabihu.github.io/claimcite/)
[![wasabihu/claimcite MCP server](https://glama.ai/mcp/servers/wasabihu/claimcite/badges/score.svg)](https://glama.ai/mcp/servers/wasabihu/claimcite)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=claimcite&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22claimcite%22%2C%22mcp%22%5D%7D)

[English](README.md) · **中文** · [**浏览器免装直查**](https://wasabihu.github.io/claimcite/) · [云端托管 MCP (Apify)](https://apify.com/schematic_boletus_5iu/claimcite-citation-verifier) · [AI 自动安装 (`llms-install.md`)](llms-install.md) · [安全策略](SECURITY.md) · [技术博客](https://wasabihu.github.io/blog/) · [公开讨论区](https://github.com/wasabihu/claimcite/discussions)

逐条检查文章里的引用：文献是否真的存在、是否已被撤稿、编号是否真的对应文中写的论文，以及引号里号称原文的句子是否真的出自这篇论文——**纯 Python 3.10+、零第三方依赖、不靠大模型猜测**。

越来越多的 AI 文章、Deep Research 报告、健康科普甚至学术论文，引用的是根本不存在的文献，或者把一篇真论文的 DOI 安到另一篇论文头上。几十条引用，读者没法一条条去查。`claimcite` 一条命令就能查完——不想装命令行，也可直接打开零后端网页版 **[wasabihu.github.io/claimcite](https://wasabihu.github.io/claimcite/)** 粘贴文字 3 秒开查。

![claimcite 实测揪出假 DOI、张冠李戴论文与虚构引文](docs/assets/claimcite-demo-zh.png)

```bash
# 免安装一行直跑（纯 Python 3.10+，零依赖）
uvx claimcite check examples/sample.md --lang zh
```

```console
$ claimcite check examples/sample.md --lang zh
# 引用核查

通过 1 · 警告 2 · 错误 2 · 未核查 0

出处核查 5/5 (100%) · 引文比对 2/2 (100%)

- **错误** · 第 7 行 · `doi:10.1016/s0140-6736(10)61388-8`
  - 标题与该编号对应的文献不符。登记的标题：Worldwide burden of disease from exposure to
    second-hand smoke: a retrospective analysis of data from 192 countries.
  - 年份不一致：文中 2021，登记 2011
  - 作者与该编号登记不符：文中 Tanaka，登记 Oberg, Jaakkola, Woodward et al.
- **错误** · 第 9 行 · `doi:10.1001/jama.2022.99999`
  - 编号不存在
- **警告** · 第 11 行 · `pmid:33237064`
  - 研究类型（PubMed 标注）：系统综述 / 荟萃分析
  - 第 11 行 · 引文在摘要中没有找到（可能在全文里）：「calcium and vitamin D supplementation cured
    osteoporosis in all women」
...
```

## 为什么不用大模型自查，也不用普通死链工具？

| 核查能力 | 让大模型直接复查 | 普通网页死链检查器 | **`claimcite`** |
|---|---|---|---|
| 核对 DOI / PMID / arXiv 真实性 | 仍可能二次幻觉 | 只看链接返回 HTTP 200 | **直连 `doi.org`、PubMed、Crossref、OpenAlex、arXiv** |
| 抓“真 DOI 配假论文/错作者” | 极易漏判 | 完全盲区（链接能打开） | **标题 + 年份 + 作者姓氏交叉比对** |
| 识别已撤稿论文 | 知识截止、易漏报 | 不支持 | **PubMed + Crossref + OpenAlex 三源撤稿标记** |
| 逐字核对引号原文是否出自出处 | 耗 token 且不可复现 | 不支持 | **确定性比对摘要 + PMC / Europe PMC 开放获取全文** |
| CI 拦截、LaTeX/BibTeX、MCP 与免装试用 | 无法当确定性门禁 | 仅检查外链 | **CLI、GitHub Action (`--diff`)、pre-commit、MCP、浏览器免装** |

```bash
# 一行接入 Claude Code / Cursor / Deep Research MCP（免安装）
claude mcp add claimcite -- uvx claimcite mcp
```

## 目前能查什么

| 检查 | 方法 |
|---|---|
| DOI / PMID / arXiv 编号是否存在 | doi.org 句柄接口（覆盖所有 DOI 注册机构）、PubMed、arXiv Atom 接口（含 `10.48550/arXiv.*`） |
| 论文是否已被撤稿 | PubMed `Retracted Publication` / `RetractionIn`、Crossref `updated-by` 与 `relation.is-retracted-by`、OpenAlex `is_retracted` |
| 标题与年份是否一致 | 先查 PubMed，再查 Crossref / OpenAlex 或 arXiv，标题模糊匹配（剥离 `RETRACTED:` 前缀），年份允许 ±1 年容差 |
| 作者是否与该编号对应 | 自动核对 PubMed / Crossref / arXiv 登记作者（兼容变音符号、复姓、连字符与集体作者；张冠李戴报 `warning`，无作者元数据时不误报） |
| LaTeX / BibTeX（`.tex`、`.bib`）引用核查 | `O(n)` 线性状态机解析 `.bib` 并安全联动相对路径 `\bibliography`/`\addbibresource` 与内嵌 `thebibliography`（检测悬空 `\cite` 与未引条目，支持 `\nocite{*}`，永不跟随 `\input`/`\include`） |
| 引号（`"…"`、`“…”`、`「…」`）里的原文是否出现在摘要中 | PubMed / Crossref / OpenAlex（`abstract_inverted_index` 还原）/ arXiv 摘要；未命中时按需回退核查开放获取全文（PubMed Central、Europe PMC） |
| 研究类型：荟萃分析、随机对照试验、观察性研究、动物研究等 | PubMed 的文献类型和 MeSH 主题词 |
| 网页链接能否打开、是否包含引号里的原文 | 抓取页面（遵守 `robots.txt`）、剥离 HTML、规范化空白 |
| 没有 DOI / PMID 的参考文献是否存在 | 用标题先搜 Crossref，再搜 PubMed；找到后和其他论文一样核对 |
| 编号引用与脚注是否和参考文献一一对应 | 报出正文写了 `[5]`/`[^1]` 但文末缺条目的编号与行号，以及参考文献列出却从未被引用的编号/脚注条目 |
| 本地 XERJ 证据片段（`xerj://`）是否存在且引文逐字吻合 | 只读批量 `POST /_mget`（回退 `GET /{index}/_doc/{doc_id}`），严格校验 UTF-8 字节（`#b=`/`#offset=`）或字符（`#c=`）跨度，绝不写入 SQLite 磁盘缓存 |
| 离线 `MANIFEST.tsv` 语料片段（`corpus://`）SHA-256 与引文核验 | 兼容 VeriCorpus 语料仓，按需 64 KiB 流式 SHA-256 校验 + `#b=`/`#c=`/`#L` 跨度与可选 `&sha256=` 钉扎，`O_NOFOLLOW` 路径围栏，绝不入公共缓存 |
| 防篡改审计证据包（`--bundle` / `verify-bundle`）与白名单插件协议 | 输出与 VeriCompile 跨度对齐的规范 JSON SHA-256 证据包（`claimcite.bundle/v1`）；外部 `claimcite.verifiers` 插件默认关闭、仅按白名单加载 |

支持 Markdown 和纯文本（自动合并软换行段落与跨行缩进参考文献），能识别常见的 `作者 (年份). 标题. 期刊：「引文」. <https://doi.org/…>` 格式、标识符后同句内的引文，也能识别 `doi:…`、裸 DOI、`PMID: …`、`arXiv:…` 及对应链接。同时支持编号引用与作者-年份引用：正文引号后跟着 `[1]`、`[^1]`、`[1, 2]`、`[1-3]`，或无歧义的 `(Author, Year)` / `Author (Year)`，都会拿去和文末参考文献里对应的那一条核对；若出现没有对应文献的悬空编号或从未被引用的编号/脚注条目，会直接报为错误。

编造的引用大多没有 DOI，比如 `Chen, L. (2021). 一个像模像样的标题. Journal of Something, 14(2), 88–97.`。参考文献标题（`## References`、`参考文献`、`Sources` 等）下面的这类条目，以及任何位置的 `[1] …`、`[^1]: …` 条目，会用标题先搜 Crossref、再搜 PubMed。能识别 APA、Harvard、MLA、Vancouver 和 GB/T 7714 格式。搜到的论文和带 DOI 的一样核对；两边都搜不到的报**警告**而不是错误：可能不存在，也可能是标题写法不同。书（大多不在这两个库里）和中文文献保持「未核查」。搜索每秒一次（Crossref 的限制），所以 30 条这样的参考文献第一次要半分钟左右。加 `--no-search` 可以关掉。代码块和行内代码会跳过。中文引文只和中文文本比对：出处的摘要或网页是英文时，注明「无法逐字核对」，不报「没找到」。其他网页链接会抓取核查（遵守 `robots.txt`）：页面能否打开、引号里的原文是否出现在正文中。死链或引文找不到只报**警告**，绝不报错误——网页会变，有些站点也会拦机器人；页面读不了时保持「未核查」。

**暂时做不到：** 检查转述。只有加了引号的文字才会和出处逐字比对；没加引号、只是换句话转述出处的句子，不会被提取，也不会被检查。同样，也不能判断文献是否*支持*文中的说法。这需要语言模型和一套标注好的测试集，见下方路线图。claimcite 只确认出处存在、并且和文中的描述对得上，不构成医疗建议。

## 安装和使用

需要 Python 3.10 及以上，不需要任何 API key。

```bash
pipx install claimcite                   # 或 uv tool install claimcite
claimcite check 文章.md --lang zh        # 中文报告（同时支持 .bib 与 .tex）
claimcite check 文章.md --format json    # 给脚本和 CI 用
claimcite check --diff origin/main       # 增量检查：仅查本次 Git 改动行及其引用的文献
claimcite check paper.tex --format sarif # 输出 SARIF 2.1.0 供 GitHub Code Scanning 使用
claimcite check draft.md --format agent  # 面向 AI Agent 的超紧凑修复输出
claimcite check memo.md --corpus-root ./corpora --bundle audit.bundle.json
claimcite verify-bundle audit.bundle.json --check-docs
```

只要有一条引用出错，退出码就是 1，可以直接放进 CI 当检查关卡（用 `--fail-on warning|never` 调整严格程度）。设置环境变量 `NCBI_API_KEY` 可以提高 PubMed 的访问频率上限；OpenAlex 免 Key 开箱可用（`OPENALEX_API_KEY` 与 `OPENALEX_MAILTO` 为可选配置）。

### 如何看核查结果

**覆盖率衡量查了多少。** 文献或引文查过但有误，也计入已核查。零分母显示为 `—`，在 JSON 中为 `null`。

- **出处核查**按识别出的来源条目计数。同一条文末参考文献被引用三次只算一条。悬空编号仍报错，未被引用的条目仍按实际查询结果计算覆盖率。关闭网页检查、请求失败等情况会降低覆盖率。
- **引文比对**按每处引文和关联出处计数。同一段话在三行中分别引用就有三次比对。跨语言无法逐字核对、页面只有 PDF、编号悬空等情况均计入分母。没有提取到的转述不在统计范围内。

假设第 1、3、5 行都引用第 8 行的文献，只有第 5 行把 `3.5` 写成了 `35`。报告和代码审查注解会指出第 5 行。跨行引文定位到引号起始行。`--diff` 只比较改动涉及的引文，改到文末标识符所在行时会重新核对关联的全部引文。核对时保留数值符号，省略号两端必须按原文顺序出现。

英文直引号内的短数字（如 `"76%"`）也会纳入比对。核查时跳过 Markdown 开头已闭合的 YAML 元数据，保留正文原始行号。比对论文和网页时，`19,114`、`19 114` 与 `19114` 视为同一个数，单独的 `114` 无法匹配这个数。此规则按每三位一组处理，不推断地区格式。本地 `xerj://` 和 `corpus://` 仍按原文及配置的空白规则核查，同时拦截从 `62.9%` 中截取 `2.9%` 这类情况。

CLI 与 MCP 的 JSON 保留原先的 `summary`，另提供 `coverage.sources` 和 `coverage.quotes`，各含 `checked`、`total` 和 `percent`。每条结果的 `line` 仍指向来源，`quote_checks` 逐处给出正文行号、引文、是否命中、核查位置、未核原因及可还原的原文片段。v0.10 起 `quotes[].found_in_abstract` 只回答摘要是否命中，取不到摘要时为 `null`。需要最终比对结果时请读取 `quote_checks[].found`。Agent 格式把无法比对的引文放在 `unchecked_quotes`，引文问题同时给出 `line` 与 `reference_line`。

**引用数字时，尽量把对象和单位放进引号。** 同一篇论文里，`107` 可能是某个分组的人数。只引用 `"107"` 并找到匹配时，报告会提示核对上下文。改用 `"107 participants"` 等含义更完整的原文，可以缩小匹配范围。此提示保留原判定、覆盖率和退出码。JSON 在对应的 `quote_checks[].advisory` 中标记 `number_only`，Agent 有提示时另列 `quote_advisories`。

**遇到省略引文，请核对完整原句。** 核查论文和网页时，`treated` 不再命中 `untreated` 的后半部分。比对时也保留 `3:1` 中的比例符号和 `47+` 的尾部符号。找不到简短英文引文时，报告保留警告，并提醒核对引号是否用于标注术语。

如果英文引文从否定词之后开始，或省略号跳过了否定词，`quote_checks[].advisory` 可能返回 `negation_context`。例如，原文 “they were not eligible” 引作 “they were … eligible”，文字片段都出现了，含义却可能反转。提示不改变命中结果、覆盖率或退出码。此规则只检查首次匹配及有限的英文否定词，无法判断出处是否支持文章主张。本地 XERJ 和语料片段继续按各自的原文匹配规则核查。

网页体验版只关联同一行标识符之前的引文，单次最多处理 15 条来源，超限条目仍计入覆盖率分母。跨行编号引用和开放获取全文请用 CLI 或 MCP。

### 查询缓存

CLI 和 MCP 查询 arXiv 时，若读取响应直接超时，会按原限速重试该批一次。再次超时的条目标为未核查，保留失败原因。

查询成功的记录会在磁盘上缓存 **30 天**（默认 `~/.cache/claimcite/v1/`，或 `$XDG_CACHE_HOME/claimcite/v1/`），改一行再跑不会把所有请求重发一遍。查询失败不缓存。单次运行想绕过磁盘缓存，加 `--no-cache`。

同一批核查中，CLI 和 MCP 可以复用内容完全相同的论文或网页文本的规范化结果。内存缓存为原文和规范化字符串合计预留最多 8 MiB。容量用完后，新文本仍会全文核查。每处引文都保留各自的判定、行号和摘录。

抓取网页时每个网站每秒最多请求一次，所以有几百个链接的文档，第一次运行要几分钟。只想核查 DOI 和 PMID，加 `--no-web`。PDF 里的引文暂时不核对。
遇到普通 HTTP 只能抓到空壳的 JavaScript 渲染单页应用（SPA），可参考可选本地无头 [Moli](https://github.com/lexmount/moli) 渲染与 `claimcite.bundle/v1` 离线证据包示例：[`docs/moli-spa-verification.md`](docs/moli-spa-verification.md)（[`examples/moli_spa_verify.py`](examples/moli_spa_verify.py)）；`claimcite` 核心依然保持纯标准库零依赖。

### 本地 XERJ 证据片段核验（`xerj://`）

`claimcite` 支持离线核验由 [`kbwall`](https://github.com/wasabihu/kbwall) 输出、指向本地 [`XERJ`](https://github.com/xerj-org/xerj) 知识库的无主机证据句柄（依然保持零第三方运行时依赖，纯 Python 3.10+ 标准库）：

- **统一 URI 协议**（文档中严禁写入 `host:port`）：
  - `xerj://<index>/<doc_id>#b=<byte_start>[-<byte_end>][&f=<field>]`
  - `xerj://<index>/<doc_id>#c=<char_start>[-<char_end>][&f=<field>]`
  - `xerj://<index>/<doc_id>#offset=<byte_start>[&f=<field>]`（`#b=<byte_start>` 的别名）
  - 省略 `f=` 时，按确定顺序探测 `_source` 文本字段：`text -> body -> content -> code`。

```bash
# 指定本地回环 XERJ 节点地址（未配置时不自动探测默认端口）
claimcite check notes.md --xerj-url http://127.0.0.1:9200 --lang zh
XERJ_URL=http://127.0.0.1:9200 claimcite check notes.md --format json
```

- **命令行参数与优先级**：节点地址 `--xerj-url` > `XERJ_URL`；鉴权凭据 `--xerj-api-key` > `XERJ_AUTH`（保留 `ApiKey`/`Bearer` 前缀）> `XERJ_API_KEY`（自动补 `ApiKey ` 前缀）> `<xerj_data_dir>/admin.key`（`--xerj-data-dir` / `XERJ_DATA_DIR`）。可选参数：`--xerj-allow-remote`（默认强制 `https://`，除非同时显式传入 `--xerj-allow-insecure-http`）和 `--xerj-strict-whitespace`。
- **安全与隐私底线**：默认仅允许回环地址（`127.0.0.1`、`::1`、`localhost`）、显式绕过系统与环境变量代理（`ProxyHandler({})`）、拦截全部 `3xx` 重定向、10 MiB 响应上限、只读批量 `POST /_mget`（403/405 回退 `GET /{index}/_doc/{doc_id}`），且**严禁将本地 XERJ 文档写入 30 天 SQLite 缓存**。
- **MCP 安全隔离**：在 `claimcite mcp` 模式下，XERJ 节点与凭据仅从进程环境变量读取，绝不作为 MCP 工具入参暴露，防止提示词注入引发 SSRF。

### 在 CI 里用：GitHub Action

```yaml
# .github/workflows/citations.yml
on: [push, pull_request]
jobs:
  claimcite:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: wasabihu/claimcite@v0.11.1
        with:
          files: "docs/**/*.md"  # 默认：所有 Markdown 文件
          fail-on: error         # 也可以是 warning、never
          lang: zh               # 中文报告
          web: "true"            # 写 "false" 只查 DOI 和 PMID
          search: "true"         # 写 "false" 不按标题搜索没有 DOI 的参考文献
```

报告也会显示在这次运行的摘要（job summary）里。支持 Linux 和 macOS 运行器。

### 每次提交前查：pre-commit

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/wasabihu/claimcite
    rev: v0.11.1
    hooks:
      - id: claimcite
        # args: [--no-web]   # 更快：不抓普通网页链接
```

改动过的 Markdown 文件都会查一遍，有引用报错误时提交会被拦下。命令行也可以一次查多个文件：`claimcite check docs/*.md`，或者整个目录：`claimcite check docs/`。

### MCP 服务与 Agent Skill

`claimcite` 内置零第三方依赖的 stdio [MCP](https://modelcontextprotocol.io/) 服务端（`claimcite mcp`），可在 Claude Code、Codex、Cursor、Antigravity 中直接作为只读引文核查工具调用（暴露 `check_citations` 和 `check_files`）：

```json
{
  "mcpServers": {
    "claimcite": {
      "command": "uvx",
      "args": ["claimcite", "mcp"]
    }
  }
}
```

配套的 Agent 技能说明见 [`skills/claimcite/SKILL.md`](skills/claimcite/SKILL.md)，Claude Code / Cursor / Codex 写入自动拦截 `PostToolUse` 钩子模板见 [`examples/hooks/`](examples/hooks/claude-code-settings.json)。如需将 `check_files` 限制在指定工作区目录内，可在 MCP 服务端进程环境变量中设置 `CLAIMCITE_ALLOWED_ROOT`（支持以系统路径分隔符 `os.pathsep` 配置多个目录）；完整威胁模型与安全边界见 [SECURITY.md](SECURITY.md)。

#### 免部署云端远程 MCP 与 HTTP API（Apify）

本地 CLI、stdio MCP 与浏览器版永远免费且采用 MIT 开源协议。如果你在 **n8n、Make、Zapier 或纯云端 AI Agent** 中无法拉起本地 Python 进程，可直接接入 Apify 商店上的托管版本 [**ClaimCite Citation & Quote Verifier (Apify)**](https://apify.com/schematic_boletus_5iu/claimcite-citation-verifier)（按条计费 `$0.004`/条起，Apify 每月 `$5` 免费额度约可核验 1,250 条引文）：

```json
{
  "mcpServers": {
    "claimcite": {
      "url": "https://schematic-boletus-5iu--claimcite-citation-verifier.apify.actor/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_APIFY_TOKEN>"
      }
    }
  }
}
```

### 离线评测基准

运行基于真实录制 API 响应的 30 条离线基准集（无需联网）：

```bash
uv run python benchmarks/run.py
```

详情与类别覆盖见 [`benchmarks/README.md`](benchmarks/README.md)。另有[全文核查性能基准](benchmarks/README.md#full-text-performance)，比较耗时前会先核对完整 JSON 报告。

## 路线图

每一项都可以单独完成。挑一项，开个 issue 说一声你在做，就可以开始。

- [x] **网页链接**：检查网页还能打开，并且确实包含引号里的原文
- [x] **没有编号的参考文献**：按标题查找（Crossref、PubMed）
- [x] **撤稿**：基于 Crossref（`updated-by` / `relation`）和 PubMed（`Retracted Publication`）标出已撤稿论文
- [ ] **更多数据源**：Semantic Scholar、知网/万方元数据（已支持 `OpenAlex`、`arXiv` 与 DataCite `10.48550/arXiv.*`）
- [x] **全文**：在开放获取的全文里找引文（PubMed Central、Europe PMC），不只看摘要
- [ ] **支持度判断**：文献是否支持这句话？做成可插拔的模型判断，优先支持本地模型
- [x] **基准测试集**：内置 [`benchmarks/`](benchmarks/README.md) 30 条真实录制离线评测集（欢迎补充更多公开语料）
- [x] **编号与 LaTeX 引用**：`[1]`、`[1-3]`、`[^1]` 与 `\cite{key}` 联动文末参考文献或 `.bib`（含悬空编号与未引用条目检查）
- [x] **作者交叉校验、BibTeX/LaTeX 与工程闭环**：原生 `.bib`/`.tex` 支持、保守作者姓氏核对、`--diff` Git 增量模式、SARIF 2.1.0、GitHub PR 行内注解、`--format agent` 紧凑输出与 `PostToolUse` Hook 模板
- [ ] **更多输入格式**：Word / PDF 输入
- [x] **集成**：GitHub Action、pre-commit 钩子、stdio MCP 服务（`claimcite mcp`）、Agent Skill
- [ ] 浏览器插件
- [x] **缓存**：多次运行之间缓存结果（磁盘缓存 30 天，`--no-cache` 可绕过）
- [ ] 批量查询进一步提速

## 已验证的 XERJ 开源生态

| 环节 | 项目 | 定位 |
|---|---|---|
| **1. 静默采集** | **[`wasabihu/sessfork`](https://github.com/wasabihu/sessfork)** | 无焦点抢占的后台浏览器登录态分叉（`sessfork-mcp` / `sessfork-browser`）与脱敏登录态网页入库 XERJ。 |
| **2. 检索引擎与开源模型** | **[`xerj-org/xerj`](https://github.com/xerj-org/xerj)**<br>**[`wasabihu/xerj-bilingual-fin-law-384`](https://huggingface.co/wasabihu/xerj-bilingual-fin-law-384)** *(MIT)*<br>**[`wasabihu/VeriCorpus-Reranker-0.6B`](https://huggingface.co/wasabihu/VeriCorpus-Reranker-0.6B)** *(Apache-2.0)* | 单文件 Rust 兼容 ES 检索引擎，搭配轻量中英金融/法律 384 维向量模型与 0.6B 精排模型。 |
| **3. 只读 Agent 防火墙** | **[`wasabihu/kbwall`](https://github.com/wasabihu/kbwall)** | 约 `1 MB`、零外部依赖的本地只读 Rust MCP 防火墙，支持离线中文增强并自动输出 `xerj://` 字节跨度证据句柄。 |
| **4. 引用核验与评测语料** | **[`wasabihu/claimcite`](https://github.com/wasabihu/claimcite)**<br>**[`wasabihu/vericorpus`](https://github.com/wasabihu/vericorpus)** | 零依赖学术引用与 `xerj://` UTF-8 跨度核验工具，以及审计级法规/财报/临床检索评测语料库。 |

## 姊妹项目

如果你正在 Python 中构建极简、可审计的 AI Agent 运行时，欢迎查看我们的姊妹项目：**[cairnkit](https://github.com/wasabihu/cairnkit)**（其中也提供了集成 `claimcite` 做引用核验的工具示例）。

## 参与贡献

欢迎任何规模的贡献，也欢迎 AI 辅助完成的贡献，详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

MIT
