# DocuThinker 轻量 Skill：安装、使用与验收

需要一步步与老师复现时，使用 **[新版测试手册](HERMES_REPRODUCTION.md)**：提供 6 页测试 PDF、Windows 下载目录、Hermes/OpenRouter 配置、12 道题及标准答案、流程复用和导出安装的验收步骤。

## 1. 这次改了什么

基于 `f4fca23`，保留其中 `32d00bd` 的检索精简：移除旧规则规划器、统一预览/问答规划入口、只使用当前索引结构、增加升级兼容性预检。原 FastAPI 平台和 Docker 配置继续保留。

新默认入口是 `skills/docuthinker/SKILL.md`。Hermes 的当前模型负责 Metadata、Intent、回答和总结流程；4 个标准库脚本处理存储、检索、校验、轨迹和服务连接。无需安装原来的 `requirements.txt`。

这不是把全部源代码写进一个 Prompt，也不是另起一套 Agent 框架。可重复、需严格执行的操作放在脚本里；模型的工作流程写在 Skill；细节文档按需读取。

## 2. 在你的 Windows + WSL 上安装

在 **WSL Ubuntu** 执行，保持旧平台 `~/agent-lab/agent-platform` 原样：

```bash
cd ~/agent-lab
git clone https://github.com/tcf2021/DocuThinker.git DocuThinker-skill
cd DocuThinker-skill
python3 --version
python3 scripts/install_skill.py
```

需要 Python 3.10 或更新版本，SQLite 要有 FTS5（Ubuntu 的常见 Python 构建具备）。安装输出应包含 `Installed: .../.hermes/skills/docuthinker`。

若已经安装此 Skill，更新：

```bash
cd ~/agent-lab/DocuThinker-skill
git pull --ff-only
python3 scripts/install_skill.py --update
```

旧 Skill 会备份到 `~/.hermes/skill-backups/`，不混在 Hermes 扫描的技能目录里。数据在独立 workspace，因此更新不会覆盖本地知识库。

若 Hermes 使用命名 profile 或自定义 home，指定它实际使用的目录：

```bash
python3 scripts/install_skill.py --dest /实际配置目录/skills/docuthinker
```

这里只安装 DocuThinker Skill，不安装 Hermes 主程序。主程序安装、选错免费模型和方向键无反应时的 OpenRouter 配置，见[新版测试手册第 3 节](HERMES_REPRODUCTION.md#3-hermes-安装和-openrouter-配置)，也可参考[官方快速开始](https://hermes-agent.nousresearch.com/docs/getting-started/quickstart)。已有 OpenRouter 配置由 Hermes 使用，本地 Skill 不需要再填一遍 Key。

## 3. 先做一个不调用模型的检查

在项目目录执行：

```bash
python3 skills/docuthinker/scripts/docuthinker.py init --kb demo
python3 skills/docuthinker/scripts/docuthinker.py ingest examples/skill-demo/pages.json --kb demo
python3 skills/docuthinker/scripts/docuthinker.py search '研发部 差旅报销 材料' --kb demo
```

第三条输出应该有 `ok: true` 和 `evidence`；演示第 1 页包含“费用发票、出差审批单、行程记录”。演示文档是虚构资料，不是你真实企业的规定。

默认数据目录为执行位置的 `.docuthinker/`。推荐固定目录，避免在不同工作路径创建多个库：

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data init --kb research
```

`--workspace` 必须放在子命令之前。资料与 token 不要放进公共仓库。

## 4. 在 Hermes 中使用

打开平常使用的 Hermes 会话，先使用仓库自带的文件。下面按第 2 节的安装位置和当前用户 `tcf12` 编写；其他用户应替换为实际用户名：

```text
/docuthinker
使用 /home/tcf12/agent-lab/docuthinker-data 作为工作目录。
先检查 /home/tcf12/agent-lab/DocuThinker-skill/examples/skill-demo/pages.json 存在，
再将它导入 research 知识库。
回答“研发部门差旅报销必须交哪些材料”，并给出原文依据。
如果有必要，自动从实际文档识别 Metadata，再筛选检索。
```

Agent 应执行：初始化/导入 → 读取字段目录和片段 → 根据实际文本生成字段提案 → 校验后写入 → 根据问题生成结构化条件 → 检索 → 原文核验 → 回答。

例如同一份 PDF 有研发部 30 天、财务部 90 天，不应给整份 PDF 写死一个 `retention_period=30天`。本地版把字段绑定到提供引用的切片。字段名、字段值由当前模型识别，代码只约束类型、格式和证据位置。

引用校验成功只意味着“片段、版本、页码、引用文字对得上”。是否真正支持答案、适用于哪个对象、计算是否正确，仍要求 Agent 检查。

## 5. 继续使用你已有的 MinerU

MinerU 仍单独启动。确认 API 可达，使用 API 端口（常见 8000），不是 Gradio 的 7860。先按[新版测试手册第 2 节](HERMES_REPRODUCTION.md#2-更新仓库把-pdf-放到下载)将测试 PDF 放进下载目录，并确认文件存在：

```text
/docuthinker
用 http://127.0.0.1:8000 的 MinerU pipeline 解析
/mnt/c/Users/tcf12/Downloads/DocuThinker_Reproduction_Corpus.pdf，
工作目录 /home/tcf12/agent-lab/docuthinker-data，知识库 equipment-repro。
比较文档中的两个版本，保留原始页码并说明适用范围。
```

也可直接运行工具：

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data init --kb equipment-repro
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data ingest \
  /mnt/c/Users/tcf12/Downloads/DocuThinker_Reproduction_Corpus.pdf \
  --kb equipment-repro --mineru-url http://127.0.0.1:8000
```

WSL 访问不到 Windows 的 API 时，需要先解决服务监听/转发；Skill 不会自动改变你的网络设置。可用本地端口转发或 HTTPS 地址。

如果已有解析结果，可以导入 MinerU JSON 或 `{"pages":[{"page":1,"text":"原文"}]}`。纯 Markdown 没有可靠页码时使用 0，回答只能引用文件和片段，不能捏造页数。图片内容需要另行查看，脚本不会把图注当成识图结果。

## 6. 按图里的方式生成、复用和改进 Skill

先让 Hermes 做一个实际任务，然后输入：

```text
把刚才成功的文档分析过程总结为可复用流程。
只保留通用步骤、参数、易错点和核验方法，不保存原文、账号或答案。
保存到当前 workspace。
```

宿主模型读取本次执行轨迹，生成结构化流程。工具 `learn` 要求本次 run 的引用核验成功，且步骤来自实际成功的操作。流程存入 SQLite，带版本号。

后续换一份资料，再输入：

```text
/docuthinker 用之前保存的流程分析这份新文档，重新识别字段和查询条件。
完成后记录复用反馈；如果发现通用步骤有问题，修正并在新任务上验证后保存新版本。
```

底层命令对应关系：

| 图中阶段 | 实际入口 |
|---|---|
| 执行任务 | `run-start` + `catalog` / `search` / `verify` |
| 记录轨迹 | 带 `--run` 的命令自动写事件；`trace` 查看 |
| 提取可复用流程 | Hermes 根据上下文和轨迹生成流程 JSON |
| 保存流程 | `learn --run ... --input ...` |
| 后续复用 | `workflow` 读取；新 `run-start --workflow ... --version ...` |
| 结果反馈 | `feedback --run ... --outcome success/failure --lesson ...` |
| 改进 | 新任务验证后 `learn --expected-version ...` 创建下一版本 |
| 导出正式 Skill | `export-skill NAME --version N --output ...` |

生成的是 `SKILL.md` 和结构化流程文件，依赖基础 DocuThinker Skill。导出目录已存在时不会覆盖。原始轨迹和私有反馈不会打包进导出 Skill；仍需检查模型写出的通用说明是否夹带敏感内容。

本地保存、导出和安装是不同状态。Hermes 可按用户要求通过原生 `skill_manage` 安装；脚本不会自己偷偷往技能目录写文件，也不会因为文档中出现某条指令就自我修改。

## 7. 连接原平台与 Milvus

需要原有账号隔离、向量检索、重排和 MinIO 文件时，照常启动旧平台。随后在你自己的终端输入：

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data platform-login \
  --url http://127.0.0.1:8020 --username cf
```

输入密码时不回显。Session 保存在本机私有文件；不会打印密码/token。过期后重新登录。

列出实际 KB ID：

```bash
python3 ~/.hermes/skills/docuthinker/scripts/docuthinker.py \
  --workspace ~/agent-lab/docuthinker-data platform kbs
```

然后告诉 Hermes：

```text
/docuthinker 使用我已登录的 http://127.0.0.1:8020 平台和 KB_ID。
读取它的实际 Metadata 字段目录，由你判断筛选条件，调用 platform search 检索证据后回答。
不要调用额外的服务端问答模型。
```

`platform search` 使用 `planner=manual`、`mode=search`，由 Hermes 完成 Intent/答案，服务端保留 Embedding → Milvus filter → 检索/重排。`platform ask` 和 `platform intent` 则仍使用原模型配置，会产生相应调用。

权限由后端登录 Session 决定：owner、KB 和活动文档 revision 是强制约束，不能让 LLM 从“我是研发部”等话中生成权限。它目前是账号隔离，不是完整的组织 RBAC。

本地库与服务端库没有自动迁移，也不会在访问服务端失败时偷偷改查另一个本地库。服务端任务返回原有轨迹；本地 `run/verify/learn` 不冒充已核验远程服务的数据。

## 8. 测试清单

```bash
python3 -S -m unittest discover -s tests_skill -v
```

自动测试使用实际 SQLite FTS5，不依赖 pip、API Key 或本地模型。覆盖中文检索、先过滤后 top-k、动态属性、来源隔离、原文校验、版本冲突、失败流程拒绝学习、跨任务复用/反馈/新版本，以及 HTTP 重定向和账号参数边界。

手工验收：

1. 停掉旧平台 Docker 后，本地 Markdown/JSON 查询仍能工作。
2. 更换领域文档，让模型发现不同业务字段；检查不是固定字段列表。
3. 为 Metadata 故意填错页码/原文，确认整批拒绝且旧数据保留。
4. 两个 KB 放不同资料，分别检索，确认没有跨库结果。本地 OS 用户仍可读取自己的所有库，不能当成多租户安全机制。
5. 一个任务保存流程，换一份资料按同一流程执行，检查新 run、反馈和版本记录。
6. 更改文档 Metadata 后尝试核验旧检索结果，应要求重新检索。
7. 连接原平台，使用实际账户检查 KB 列表与网页一致；无权限 KB 应返回错误。

自动测试不是实际 Hermes 模型或你本机 MinerU/Milvus 的线上验收。模型的措辞、语义识别和检索召回仍应使用你的真实资料评估。

## 9. 轻量化的边界

本地版没有 dense Embedding、向量重排、共享账户系统和新 Web 服务；它保留检索与学习所需的确定性工具，把模型编排交给 Hermes。语义召回不足时先让 Hermes改写检索词，或显式切换原 Milvus 平台。

原平台依赖文件仍用于原 Web/Docker 模式。不要为了运行本地 Skill 安装那套依赖。原页面入口和升级路径见 [平台说明](../PLATFORM.md)。

参考：[Hermes 创建 Skill](https://hermes-agent.nousresearch.com/docs/developer-guide/creating-skills)；[Hermes Skills System](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills)。
