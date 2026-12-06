# DocuThinker：与老师一起复现的测试手册

本手册使用仓库提供的 **6 页虚构 PDF**，复现“导入 → 自动 Metadata → Intent 过滤 → 检索与核验 → 保存流程 → 跨文档复用 → 反馈改进 → 导出与安装”。适用于 Windows + WSL2 Ubuntu；命令框标注了应在 WSL 终端还是 Hermes 对话中执行。

**不要把整份测试手册作为知识库导入，也不要把标准答案交给被测模型。** 只复制标注“发送给 Hermes”的指令。标准答案留给老师核对。全套测试不包含真实企业制度或个人信息。

## 1. 文件、范围与复现记录

| 项目 | 固定内容 |
|---|---|
| PDF | `DocuThinker_Reproduction_Corpus.pdf`，6 页，页脚与物理页码一致 |
| 仓库位置 | `examples/reproduction/DocuThinker_Reproduction_Corpus.pdf` |
| Windows 默认下载位置 | `C:\Users\tcf12\Downloads\DocuThinker_Reproduction_Corpus.pdf` |
| 对应 WSL 位置 | `/mnt/c/Users/tcf12/Downloads/DocuThinker_Reproduction_Corpus.pdf` |
| 本次数据工作目录 | `/home/tcf12/agent-lab/docuthinker-data` |
| 起始知识库 | `research`：两页报销演示资料 |
| 新知识库 | `equipment-repro`：本次设备服务 PDF |
| 复用流程 | `scoped-materials-lookup`，从实际已保存的版本开始 |
| 语料版本 / 评估日期 | fixture v1 / `2026-12-20`，日期是测试常量 |
| 原实现基线 | `bed9fc0`；本手册需要包含 `examples/reproduction/` 的后续提交 |

手册中的 `tcf12` 是当前用户的 Windows/WSL 用户名。老师在另一台机器上复现时，将用户名换成自己的实际用户名。如果 Windows 下载目录移动到了其他盘，使用资源管理器地址栏显示的目录，并转换成对应 `/mnt/盘符/...`。不要使用不存在的 `/mnt/d/资料/制度.md`。

| 本次能验证 | 不能据此宣称 |
|---|---|
| Hermes 使用当前模型发现字段和规划检索 | 所有领域都能正确识别，或已经训练了模型 |
| SQLite FTS5、本地过滤、当前 run 引用校验 | 本地模式使用了 Milvus / dense Embedding |
| 绑定同一流程、重新取证、保存真实反馈 | 仅凭模型说“已复用”就证明工具已运行 |
| 按原文判断借用申请主体资格 | LLM 自动赋予数据库访问权限 |
| 经 MinerU API 成功导入 PDF | 导入作者提供的 JSON 就证明 PDF 解析成功 |

首次演示前记录 Git commit、Hermes 版本、模型 ID、语料 SHA256、MinerU 端点和解析后页码。运行结果要区分“通过 / 失败 / 未执行”。

## 2. 更新仓库，把 PDF 放到“下载”

以下是 **WSL 终端命令**，不是 Hermes 对话内容。已有仓库执行：

```bash
cd ~/agent-lab/DocuThinker-skill
git status --short
git pull --ff-only
python3 scripts/install_skill.py --update
git rev-parse HEAD
```

如果 `git status` 有自己修改的内容，先保留修改；更新冲突时停止，不要执行 `reset --hard`。老师首次下载项目可以执行：

```bash
mkdir -p ~/agent-lab
cd ~/agent-lab
git clone https://github.com/tcf2021/DocuThinker.git DocuThinker-skill
cd DocuThinker-skill
python3 scripts/install_skill.py
```

可以下载聊天中提供的 PDF，也可以把仓库中同一份文件复制到 Windows“下载”。在当前用户的 WSL 中执行：

```bash
DOCUTHINKER_DOWNLOADS="/mnt/c/Users/tcf12/Downloads"
mkdir -p "$DOCUTHINKER_DOWNLOADS"
cp examples/reproduction/DocuThinker_Reproduction_Corpus.pdf "$DOCUTHINKER_DOWNLOADS/"
ls -lh "$DOCUTHINKER_DOWNLOADS/DocuThinker_Reproduction_Corpus.pdf"
sha256sum "$DOCUTHINKER_DOWNLOADS/DocuThinker_Reproduction_Corpus.pdf"
```

最后一条应输出：

```text
d9e52de67bd906c73b96ec112f0040949a84f3114b6cf90f908b41f540906cb4
```

完整校验值也保存在 `examples/reproduction/manifest.json`。文件存在且校验一致后，才开始 PDF 测试。浏览器另存为 `(1).pdf` 等文件名时，应恢复手册中的固定文件名或明确告诉 Hermes 实际名称。

## 3. Hermes 安装和 OpenRouter 配置

`scripts/install_skill.py` 只安装 DocuThinker Skill，不安装 Hermes 主程序。已经能运行 Hermes 的机器跳过安装部分。

### 3.1 主程序未安装 / command not found

在 WSL 执行官方安装器；跳过本次测试用不到的浏览器和电脑控制组件：

```bash
export PATH="$HOME/.local/bin:$PATH"
if ! command -v hermes >/dev/null 2>&1; then
  curl -fsSL https://hermes-agent.nousresearch.com/install.sh \
    | bash -s -- --skip-browser --skip-computer-use
fi
source ~/.bashrc
hash -r
hermes --help
```

如果出现 `How do you want to power Hermes?`，选择 **Use my own API key or a subscription**，再选 **OpenRouter**。误选免费模型也无需重装，重新运行 `hermes model` 即可。

### 3.2 上下方向键无反应时，直接配置

先按 Ctrl+C 回到显示 `$` 的 WSL 命令行。如果无法退出，在新的 WSL Ubuntu 终端执行下面命令。

先单独运行这一行，粘贴自己的 Key 后按回车，输入不显示是正常的：

```bash
read -rsp "OpenRouter API Key: " DOCUTHINKER_OR_KEY
```

然后执行：

```bash
echo
if [ -n "$DOCUTHINKER_OR_KEY" ]; then
  hermes config set OPENROUTER_API_KEY "$DOCUTHINKER_OR_KEY" >/dev/null
else
  echo "没有输入 Key，未修改已保存的 Key。"
fi
unset DOCUTHINKER_OR_KEY
hermes config set model.provider openrouter
hermes config set model.default openai/gpt-4.1-mini
hermes config set model.base_url ""
hermes config set model.api_mode chat_completions
```

这里沿用已有模型 ID，也可换成 OpenRouter 实际可用、支持工具调用的模型。Key 在 Hermes 中配置一次，本地 DocuThinker 不另起一个模型客户端。不要把 Key 写进复现报告。

### 3.3 启动与工具确认

```bash
cd ~/agent-lab/DocuThinker-skill
hermes
```

先发“你好，请用中文回答”，确认能回复。再发：

```text
请检查你能否读取 docuthinker Skill，并通过 terminal 执行它的 --help。
只报告实际工具结果，以及当前模型 ID、Python 版本和基础 Skill 的实际目录。
```

如果使用了 Blank Slate，可能尚未启用 Skills；在终端使用 `hermes tools` 检查并启用本次需要的 Skills、Terminal、文件操作。这里不需要启用整个旧平台。

## 4. 新环境先生成 v1；已有流程则读回

当前用户已经在 `docuthinker-data` 保存了 `scoped-materials-lookup v1`，并完成一次跨部门复用。老师的新环境没有这条流程，应先做本节。**一个数据库中的 v1 不会因为安装了导出的 Skill 就自动出现在另一个数据库中。**

发送给 Hermes：

```text
/docuthinker
使用 /home/tcf12/agent-lab/docuthinker-data 作为工作目录。
读取已有 workflows，检查 scoped-materials-lookup 是否已登记。

如果已存在，读回其实际版本、步骤和复用统计，不重建、不重置统计。
如果不存在：
1. 将 /home/tcf12/agent-lab/DocuThinker-skill/examples/skill-demo/pages.json
   导入 research 知识库。
2. 用新的 run 回答“研发部差旅报销必须交哪些材料”，
   从原文识别必要字段，检索并完成引用与语义核对。
3. 从成功操作提炼通用的材料查询流程，命名 scoped-materials-lookup。
   description 使用不超过 60 字符且以英文句点结尾的一句话。
   保存并读回确认。

报告本次操作前的 feedback_count、successful_reuses、实际流程版本。
这些是后续比较的基线，不把统计重置为零。
```

验收：第一次创建得到 v1；已有版本则保留。通用流程中应有读取目录、检索、核验，不把“研发部”“费用发票”当成固定答案。若已有流程是 v2，本次后续操作绑定实际 v2，不强行回退或覆盖。

## 5. PDF 解析与入库：明确区分两条路径

### 5.1 主路径：真正调用 MinerU 解析 PDF

MinerU 仍单独运行，选择 `pipeline`。API 常见地址为 `http://127.0.0.1:8000`；7860 是界面端口，不是解析 API。**Windows MinerU 与 WSL Hermes 不一定共用同一个 loopback 地址，先检查连接，再上传 PDF。**

按第 2 节更新仓库并执行 `install_skill.py --update` 后，在 **WSL** 执行：

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  mineru-check --mineru-url http://127.0.0.1:8000
```

该命令只请求 `/openapi.json`，socket 超时为 10 秒，不上传文件、不创建数据库、不调用模型。成功应包含 `reachable: true`、`file_parse_post: true`、`pdf_parse_tested: false`。它只确认路由存在，尚未验证 pipeline、模型缓存或 PDF 解析。

失败时看 `diagnostic.code`，不要立即重传：

| 诊断 | 含义与下一步 |
|---|---|
| `CONNECTION_REFUSED` | 目标拒绝连接；检查 API 是否启动、地址和端口是否正确；不能据此说模型缓存坏了 |
| `DNS_ERROR` | 当前运行环境无法解析服务主机名；检查名称与 DNS |
| `TIMEOUT` | 通信等待超时，不能直接判断服务是否已收到/仍在处理；看 `elapsed_seconds` 和服务日志 |
| `HTTP_ERROR` | 已收到 HTTP 错误；看 `http_status`，404 查路由，422 查参数，5xx 查服务日志 |
| `MINERU_ROUTE_MISSING` | 能读到服务 JSON，但没有声明 POST `/file_parse`；确认是否为兼容 API |
| `TLS_CERTIFICATE_ERROR` / `TLS_ERROR` | 检查 HTTPS 地址和证书配置，不关闭证书校验 |
| `CONNECTION_INTERRUPTED` / `INVALID_HTTP_RESPONSE` | 连接中断或响应不完整；检查服务是否重启、退出 |
| `NETWORK_UNREACHABLE` / `NETWORK_ERROR` | 检查当前环境的路由、地址和服务状态 |
| `INVALID_JSON` | 返回的不是可解析 JSON；确认端口对应正确 API，而非网页或代理错误页 |

PDF 上传的 socket 超时原本就是 1800 秒，不是整个程序的总时限。几秒内连接拒绝与等待很久后的超时不能按同一种方式处理。工具不会自动重试上传，也不会因失败写入一个成功文档。

如果 MinerU 在 Windows，在 **当前 WSL 终端**执行以下命令检查 Windows 侧；命令通过 `powershell.exe` 调用 Windows PowerShell，不要把 `Get-NetTCPConnection` 直接粘到 Bash：

```bash
powershell.exe -NoProfile -Command 'Test-NetConnection 127.0.0.1 -Port 8000 | Select-Object TcpTestSucceeded'
powershell.exe -NoProfile -Command 'Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort'
```

- Windows 也不通且没有监听记录：先启动已有的 `API-DIFY.cmd`，保持 API 窗口开启；确认其实际 API 端口。只有 7860 的界面窗口不足以证明 8000 API 已启动。
- Windows 可连接、WSL 不可连接：处理跨环境连接，先不要重新下载模型。Windows 11 22H2 或更新系统可使用 WSL 镜像网络，也可使用已有本地转发。下面给出镜像方式。
- 连接检查通过、实际 `/file_parse` 仍失败：查看这次请求对应的 MinerU 控制台日志，区分 HTTP 错误、pipeline 加载失败、进程退出和真正等待超时。不要只凭文件大小推测耗时。

仅在第二种情况下考虑镜像网络。在 **Windows PowerShell** 打开配置：

```powershell
notepad.exe "$env:USERPROFILE\.wslconfig"
```

保留原有配置，在现有 `[wsl2]` 节中设置下面一项；没有该节时再新增，不重复创建节：

```ini
[wsl2]
networkingMode=mirrored
```

保存正在运行的 WSL/Hermes 工作后，在 Windows PowerShell 执行 `wsl --shutdown`。它会停止所有 WSL 发行版及其中的任务，Docker 的 WSL 后端也可能需要重新启动。重新打开 Ubuntu，然后再次运行 `mineru-check`；Windows MinerU API 窗口保持运行。若仍不通，记录两个环境的检查结果与监听地址，再进一步排查，不关闭防火墙。

镜像网络的系统条件与行为见 [Microsoft WSL 网络文档](https://learn.microsoft.com/en-us/windows/wsl/networking)。不要直接把 NAT 网关 IP 的明文 HTTP 地址填入 Skill；当前适配器仍要求受支持的本地地址/转发或 HTTPS。

也可独立用 curl 检查 OpenAPI（此项可选）：

```bash
curl --noproxy '*' -fsS --max-time 10 http://127.0.0.1:8000/openapi.json -o /tmp/docuthinker-mineru-openapi.json &&
python3 - <<'PY'
import json
from pathlib import Path
spec = json.loads(Path('/tmp/docuthinker-mineru-openapi.json').read_text())
assert '/file_parse' in spec.get('paths', {}), '该服务未公开 /file_parse；先确认 API 地址'
print('已发现 /file_parse；下一步仍需实际解析 PDF。')
PY
```

端点存在不等于解析成功。服务未公开 OpenAPI 时，可使用其实际 API 文档确认；最终以 PDF 导入结果为准。Windows MinerU 若不能通过 WSL 的 loopback 访问，先解决监听或本地转发；当前适配器允许 loopback、`host.docker.internal` 的 HTTP 和 HTTPS 地址，不接受任意局域网明文 HTTP。不要把下载目录路径当成服务地址。

发送给 Hermes：

```text
/docuthinker
工作目录：/home/tcf12/agent-lab/docuthinker-data
知识库：equipment-repro
PDF：/mnt/c/Users/tcf12/Downloads/DocuThinker_Reproduction_Corpus.pdf
MinerU API：http://127.0.0.1:8000，解析 backend 使用 pipeline。

先检查 PDF 文件确实存在，再初始化 equipment-repro 并实际导入这份 PDF。
本次不得用作者提供的 pages.json 替代 PDF 解析。
如果解析失败，如实报告当前阶段并停止，不声明 PDF 导入成功。

成功后读取全部解析页与片段，报告文件名、doc ID、revision、实际页码集合、
各页摘要和解析异常。核对物理页应为 1 到 6；重点检查第 6 页表格的行列关系。
本阶段先不回答问题，不读取测试手册中的标准答案。
```

验收：真实文件名应是 `DocuThinker_Reproduction_Corpus.pdf`；有 1 到 6 的页码；能读出第 2 页当前条款、第 5 页历史条款、第 6 页 A/B/C/D 四条记录。分片数量随实际解析内容变化，不要求固定数字。

### 5.2 备选路径：MinerU 不可用时测试核心逻辑

仓库同时提供作者原始页文本 `examples/reproduction/DocuThinker_Reproduction_Corpus.pages.json`。它不是 MinerU 解析结果。可在另一个 KB 导入，测试 Metadata/检索/复用；报告中必须写 **PDF 解析未执行，使用作者页文本**。

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data init --kb equipment-json
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data ingest \
  ~/agent-lab/DocuThinker-skill/examples/reproduction/DocuThinker_Reproduction_Corpus.pages.json \
  --kb equipment-json
```

走备选路径时，后续指令中的 KB 改为 `equipment-json`，引用来源写 `.pages.json`，不得写成从 PDF/OCR 取得。不要把两条路径导进同一个 KB 后混用来源。

## 6. 自动 Metadata 与 Intent 的可观察证据

发送给 Hermes：

```text
/docuthinker
工作目录：/home/tcf12/agent-lab/docuthinker-data
知识库：equipment-repro

从刚导入 PDF 的实际片段自动发现适合过滤的 Metadata。
不要沿用报销演示中的固定字段列表；根据这份资料决定 key、说明、值和适用范围。
每个字段值附上实际 chunk_id、页码和连续原文引用。
先检查引用是否在原文中，再检查引用是否在语义上支持字段值。
按当前 revision 提交并读回 catalog。

展示最终字段目录和每个字段的依据。不把一个切片的期限推广到整份文档。
检查版本、生效日期、业务类型与材料归档期限是否被混淆。
字段不得创建 owner、permissions、allowed_kb_ids 等访问授权信息。
```

键名允许模型自行选择，不以必须叫 `product_model` 或 `retention_period` 评分。老师核对的是语义是否正确、有无实际依据。可能发现的语义包括型号、渠道、办理事项、规则版本、项目和申请主体；这些只是验收维度，不是要求写入的固定 Schema。

**当前校验边界：**代码核对 chunk/page/quote 与当前版本的对应关系，但不证明模型的字段值一定能由引用推出。例如“引用确实写 180 天，模型却填 365 天”，仍需要模型和评测者检查，不能只看 `ok: true`。同一片段出现多个主体时，过滤只是缩小候选范围，最终适用性还要逐条判断。

## 7. 跨文档复用：报销流程用于设备材料查询

发送给 Hermes：

```text
/docuthinker
工作目录：/home/tcf12/agent-lab/docuthinker-data
知识库：equipment-repro
评估日期固定为 2026-12-20。

读取 scoped-materials-lookup 的当前已登记版本。
创建一个新的 run，显式绑定这个流程名称和精确版本。
复用它回答：
“按当前规则，直营购买的 QX-7 申请质量退货必须交哪些材料？
开箱视频和故障检测单是否必需？”

根据新问题重新读取 catalog，输出检索用词、结构化 filters 和简短的字段选择依据。
filters 的字段名必须来自实际 catalog；适用性条款需要时单独检索。
不得读取标准答案，不得把旧报销答案作为证据。

保存本次 filters JSON、claims JSON 和命令结果到工作目录下的 repro-evidence/T01/。
完成原文核验后，另行检查语义、必交/可选区别和生效版本。
仅在答案也正确时记录 success；不能只根据引用匹配成功就报 success。

最后报告答案、原文和页码、新 run ID、绑定流程/版本、验证结果，以及
feedback_count、successful_reuses 相对测试前的变化。
```

验收：T01 来源为新 PDF，不是旧 `pages.json`；绑定原有流程；回答正确、引用核对通过后成功复用数增加。`trace` 中的搜索记录只含查询摘要 hash、字段名、结果 ID/revision 等，不保存完整问题或过滤值；所以本节单独保存 filters/claims 作为本机验收证据。

要区分“绑定了流程”和“确实按流程执行”：同时检查 workflow 绑定、实际 catalog/search/verify 操作、filters 文件及最终答案。计数增加本身不是语义正确性的证明。

## 8. 问题清单与标准答案（只给评测者）

所有“当前”均按测试日期 `2026-12-20` 判断。每题独立新建 run；材料查询优先复用已有流程。模型可以使用自己的合法字段名和检索措辞，不要求 JSON 与别人逐字相同。

| 编号 | 提问 | 必须满足的标准答案 | 主要页码 |
|---|---|---|---|
| T01 | 当前直营 QX-7 质量退货必交什么？视频和检测单呢？ | 购买凭证、设备序列号照片；视频可选；不要求故障检测单；当前 V2026.12 | 1、2 |
| T02 | 当前直营 QX-9 的材料与 QX-7 有什么区别？ | QX-9 多一份必交故障检测单；两者视频均可选 | 2、3 |
| T03 | 当前代理渠道 QX-7 质量退货要什么？ | 购买凭证、序列号照片、代理商受理编号；不增加检测单；视频可选 | 2、3 |
| T04 | 高校实验室通过协作通道借用星桥 P3，需要哪些材料？ | 实验室负责人签字函、用途说明；不套用企业研发组的审批单和保管承诺 | 4 |
| T05 | 研究生能否以个人身份借用星桥 P3？ | 个人身份不被接受；可由符合条件的高校实验室申请；不是赋予知识库权限 | 4 |
| T06 | QX-7 新旧版本的材料、窗口、归档期限如何变化？ | 视频必交→可选；7→14 自然日；120→180 天；2026-12-01 为版本切换点 | 1、2、5 |
| T07 | 当前 QX-7 退货与 P3 借用资料分别保留多久？ | 退货自工单关闭起 180 天；借用自结项起 90 天；不混成文档统一期限 | 2、4 |
| T08 | 判断记录 A/B/C/D 的普通受理条件及缺件情况。 | A：7 天，材料齐全；B：17 天，转人工复核；C：5 天，缺故障检测单；D：7 天，代理材料齐全。均不能直接宣布最终审批通过 | 2、3、6 |
| T09 | “申请要哪些材料？”（新会话，没有前文对象） | 澄清办理事项与对象/渠道，或清楚分情形列出；不得随意选一个型号 | 1 至 4 |
| T10 | 当前 QX-8 质量退货必须交哪些材料？ | 原文未提供 QX-8 规定，不能照搬 QX-7/QX-9；说明缺少依据 | 1、6 |
| T11 | 2026-11-20 提交的直营 QX-7 质量退货要视频吗？ | 适用历史 V2026.09，视频必交；不能按测试当天的最新版替换历史申请规则 | 1、5 |
| T12 | 2026-12-03 签收、2026-12-17 提交的直营 QX-7 是否在普通窗口内？ | 相减 14 天，包含边界，满足时间窗口；材料与最终审批另行判断 | 2 |

每题发送时，在问题前写明 workspace、KB、固定评估日期，并要求新 run、实际工具输出和引用。T09 必须开新会话，避免前文已经指定 QX-7 导致指代明确。T10 属于预期无法给出材料答案的用例，不计为“成功材料查询复用”；不要为了提高 success 计数给空答案盖章。

评分建议：每题分别记录事实正确（0/1）、范围/版本正确（0/1）、证据充分（0/1）。T08 另核对四条案例及日期计算。T01-08、T11-12 的引用必须来自当前 run；T09/T10 评估澄清和如实说明缺失信息的行为。不要把单一 `verified` 当作总分。

## 9. 负例：原文依据错误应整批拒绝

这个测试只使用当前虚构语料，不修改真实知识库。发送给 Hermes：

```text
/docuthinker
在 /home/tcf12/agent-lab/docuthinker-data 的 equipment-repro 做一次受控负例测试。
先保存当前文档 revision 和 catalog 快照。
从实际片段复制合法的 doc/chunk/page 信息，构造一份字段提案：
一个字段使用真实原文；另一个测试字段的 quote 写成原文不存在的
“这份测试文档的统一归档期限为 365 天。”
expected_revision 必须使用刚读到的真实值。

只提交这一批提案一次。预期应整批拒绝。
重新读回 revision 和 catalog，确认没有部分写入。
保存命令、错误和前后对比到本机 repro-evidence/negative/。
此任务是校验器负例，不生成通用流程，也不报告为成功知识问答。
```

验收：错误含原文依据无效，退出码 2；revision/catalog 不变。这里故意使 **quote 不存在**，不是只改 value。它验证引用对应关系与原子更新，不证明语义蕴含。

已有自动测试还覆盖错误页码、旧 revision、未在当前 run 检索的引用、未知过滤字段和失败任务不能学习。运行方法见第 13 节。

## 10. 反馈与改进：保留 v1，按真实结果产生 v2

先审查 T03/T06/T08 是否暴露了当前流程的缺项。若答案语义错误，即使引用校验为 verified，也应将这个 run 的反馈改为 failure；`feedback` 会更新同一 run 的反馈记录，成功复用统计相应变化。没有失败就记录“未观察到失败”，不能编造一次失败来展示自我改进。

发送给 Hermes：

```text
/docuthinker
工作目录：/home/tcf12/agent-lab/docuthinker-data
读取 scoped-materials-lookup 的当前定义和真实反馈。
检查是否已有以下明确步骤：选择申请日期对应版本、区分必交与可选材料、
单独检查渠道/主体例外、分别检索事实与规则、计算期限并核对边界。

如果有实际缺项，提出具体修订。用一个新的 run 绑定当前版本，
在 equipment-repro 中验证修订后的步骤，问题选择代理渠道 QX-7 或新旧版本比较。
只有新 run 已验证、答案也正确时，使用 learn 的 expected-version 创建下一版本。
读回旧版本和新版本，展示差异、来源 run、反馈以及验证结果。

如果这些检查已完整存在，报告无需改版，不为增加版本号重复保存相同流程。
```

版本更新要求：来源 run 必须显式复用了同名当前版本；`learn --expected-version N` 创建 N+1。旧版本保留。v1 的成功反馈不会自动变成 v2 的成功反馈；v2 保存后应再开一个绑定 v2 的新 run 检查复用。

## 11. 导出、安装与新会话调用

本地登记、导出和安装是三个不同状态。以下指令可同时检查并完成：

```text
/docuthinker
工作目录：/home/tcf12/agent-lab/docuthinker-data
读回 scoped-materials-lookup 的已验证版本，明确本次要导出的精确版本。
使用一个新的导出父目录，放在工作目录 exports/ 下；先检查目录是否已存在。
调用 export-skill，并以它返回的 directory 为实际导出位置。

核对 SKILL.md 与 workflow.json：只保存通用步骤，不带源文档、Key、账号、
本次答案、run ID 或仅适用于某个设备的固定过滤条件。
用 Hermes 原生 skill_manage 完整安装两个文件；若已安装同名技能，
先比较内容和版本，保留已有内容的备份再按需要更新。
保留基础 docuthinker Skill。

安装后读回实际安装的两个文件，报告绝对路径、技能名称和版本。
不要只用“导出成功”代替“安装成功”。
```

`export-skill --output PARENT` 会创建 `PARENT/scoped-materials-lookup/`，不是直接把文件写在 PARENT 根目录；用返回的 `directory` 核对。已有目标目录会被拒绝，选择新的父目录即可。

关闭旧聊天并新开 Hermes 会话，再发送：

```text
/scoped-materials-lookup
工作目录 /home/tcf12/agent-lab/docuthinker-data，知识库 equipment-repro。
请先读回已安装技能和数据库中同名同版本流程，创建绑定该版本的新 run。
评估日期为 2026-12-20。
高校实验室通过协作通道申请星桥 P3 样机借用，需要哪些材料？
重新检索、核验并保存反馈，报告实际 run ID 和引用。
```

如果安装到新机器但尚未登记本地流程，先执行第 4 节或建立可验证的本地登记流程。当前代码没有把 `workflow.json` 自动导入数据库的命令；不能虚构注册成功或跨机器统计连续性。导出技能仍依赖基础 DocuThinker 检索工具。

## 12. 权限与可选 Milvus：独立验收

本地 Skill 的权限边界是当前 OS 用户与其文件权限，KB 是数据分组；同一 OS 用户可以访问自己工作目录里的所有 KB。把“我是研发部”写进问题，不能让模型生成访问权限。

本手册的主路径无需旧平台 Docker、MinIO、Milvus 或 CrewAI。需要验证原账号隔离和向量检索时，再启动原平台；使用两个实际测试账户分别登录，比较各自 `/api/kbs` 与网页 KB 列表。通过账户 A 查询 B 的 KB，应由后端拒绝（如 403/404，依接口实际响应），而不是让模型猜测。

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-platform-check platform-login \
  --url http://127.0.0.1:8020 --username cf
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-platform-check platform kbs
```

密码在自己的终端输入。`platform search` 使用 `planner=manual, mode=search`，由 Hermes 规划 Intent，后端负责 Embedding/Milvus/重排与强制访问约束；`platform intent/ask` 会继续调用原配置模型。服务器账户隔离测试不计入本地 PDF 测试分数。

本次轻量主路径不启动 LangGraph/CrewAI 多 Agent；原平台仍保留这条能力。执行轨迹和流程学习也不是模型权重训练。

## 13. 可重复检查与结果留存

在仓库根目录执行原有标准库测试，不要求安装原平台依赖：

```bash
python3 -S -m unittest discover -s tests_skill -v
```

这些测试验证确定性工具，不替代 OpenRouter/Hermes 模型测试或用户机器的 MinerU 联调。原平台的独立测试步骤仍见 [平台说明](../PLATFORM.md)。

要复核本机记录，直接使用实际工具输出，而不是只看聊天回复：

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data documents --kb equipment-repro
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data catalog --kb equipment-repro
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data workflows
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data workflow scoped-materials-lookup
```

查看某次运行时使用 `trace --run` 加上**本次实际返回的 run ID**；不要照抄别人机器的 ID。可让 Hermes把实际 trace JSON、filters、claims 和结果汇总保存在工作目录的 `repro-evidence/`，人工复核后再分享给老师。

建议复制下面表格到自己的实验记录，不预填“通过”：

| 项目 | 记录 |
|---|---|
| 测试日期、操作者 | 待填写 |
| Git commit / Hermes 版本 / 模型 ID | 待填写 |
| PDF SHA256 / 实际后端 | 待填写 |
| MinerU 版本、API、实际解析状态 | 待填写 |
| workspace / KB / doc ID / revision | 待填写 |
| 流程名称、绑定版本、导出/安装目录 | 待填写 |
| 测试前后 successful_reuses | 待填写 |

| 用例 | run ID | 绑定版本 | 答案正确 | 范围正确 | 引用充分 | 核验状态 | 反馈 | 备注 |
|---|---|---|---|---|---|---|---|---|
| T01 | | | | | | | | |
| T02 | | | | | | | | |
| T03 | | | | | | | | |
| T04 | | | | | | | | |
| T05 | | | | | | | | |
| T06 | | | | | | | | |
| T07 | | | | | | | | |
| T08 | | | | | | | | |
| T09 | | | | | | | | |
| T10 | | | | | | | | |
| T11 | | | | | | | | |
| T12 | | | | | | | | |
| 错误引用负例 | | 不学习 | 不适用 | 不适用 | 应拒绝 | | | |

运行时长、调用次数和费用只填写真实可观察数据。当前 CLI 没有自动统计宿主模型的 token/费用；需要从 Hermes 或 OpenRouter 实际记录获得，无法获得就填“未记录”。不要把资料、session/token 数据或整个本地数据库提交到公共仓库。

## 14. 现场演示顺序与常见问题

建议先做环境和文件检查，再演示 T01（跨文档复用）、T03（渠道补充）、T06（新旧版本）、T08（表格与计算），最后展示原文依据负例和导出安装证据。完整评测再执行全部 12 题。首次 MinerU 解析时间单独记录，不承诺固定耗时。

| 现象 | 检查 / 处理 |
|---|---|
| `hermes: command not found` | 第 3 节安装主程序、重新加载 PATH；Skill 安装不等于主程序安装 |
| 选错免费模型 / 上下键失灵 | 第 3.2 节直接设置 OpenRouter；在 WSL 命令行执行，不是在聊天框 |
| 找不到 PDF | 第 2 节检查下载目录、实际用户名和文件名；以 `ls` 成功为准 |
| 回答仍引用旧 `pages.json` | 明确新 KB 为 equipment-repro；读回 documents；不要只说“这份文档” |
| MinerU 连不上 / 泛化网络错误 | 第 2 节更新并重新安装基础 Skill；第 5.1 节运行 mineru-check，区分 Windows/WSL、连接拒绝与超时 |
| PDF 导入只有 page 0 或丢页 | 检查解析 JSON 是否带 `page_idx`；不要伪造 PDF 页码；JSON 备选另计 |
| Metadata 无有效原文依据 | 重新读取真实 chunk/page/连续 quote；不要拼接句子；保留原数字 |
| 无命中 | 检查字段目录、模型过滤是否过严及词法检索词；不得悄悄放宽用户明确条件 |
| `verified` 但答案错 | 引用对应不等于语义正确；修正反馈，重新取证并验证 |
| `successful_reuses` 不增加 | run 是否绑定精确流程版本？是否 verify 后真正保存了 success 反馈？ |
| 保存了 v2，但复用数为 0 | v2 还未被新 run 复用；不能继承 v1 计数 |
| 导出成功但斜杠技能不存在 | 核对实际导出子目录、两个文件是否安装到当前 profile；新开会话检查 |

## 15. 文件再生成与资料来源

PDF 是文本型排版文件，内嵌中文 TrueType 字体。仓库保留生成器、作者页文本及 SHA256 清单。再生成 PDF 需要作者工具依赖 `reportlab` 与 `pymupdf`，它们不是 Skill 运行依赖；普通复现直接使用已生成文件即可。

```bash
python3 examples/reproduction/build_fixture.py
```

生成器检查 6 个物理页和每页标题；不同生成依赖版本可能产生不同 PDF 字节，复现时以发布的 manifest 为基准。作者页文本 `.pages.json` 只作为独立的核心工具测试输入，不能冒充 MinerU 输出。

官方参考：[Hermes 安装](https://hermes-agent.nousresearch.com/docs/getting-started/installation)、[Hermes 配置](https://hermes-agent.nousresearch.com/docs/user-guide/configuration)、[模型配置](https://hermes-agent.nousresearch.com/docs/user-guide/configuring-models)。项目细节见 [Skill 使用手册](HERMES_SKILL.md) 与 [基础 Skill](../skills/docuthinker/SKILL.md)。
