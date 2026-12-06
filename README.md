# DocuThinker

面向 Hermes Agent 的轻量文档分析 Skill。默认由 Hermes 理解问题、发现 Metadata、规划检索和生成回答；Python 标准库脚本负责文档入库、动态过滤、原文校验与可复用流程管理。

**本地文本模式无 pip 依赖、无需 Docker、不下载模型。** PDF 复用已有 MinerU API；大型知识库可按需连接原有 Milvus 平台。

## 快速开始

先准备 Python 3.10+ 和已经可用的 Hermes Agent。在独立目录下载本项目，不覆盖原平台安装目录：

```bash
git clone https://github.com/tcf2021/DocuThinker.git DocuThinker-skill
cd DocuThinker-skill
python3 scripts/install_skill.py
```

这会安装到默认配置的 `~/.hermes/skills/docuthinker`。指定其他 Hermes profile 时使用 `--dest /实际/profile/skills/docuthinker`。更新已有 Skill 时加 `--update`，旧版会备份到 profile 的 `skill-backups/`。

在项目目录运行 `hermes`，先用仓库自带的虚构资料检查完整流程：

```text
/docuthinker
先检查当前项目中 examples/skill-demo/pages.json 的实际绝对路径。
使用 ~/agent-lab/docuthinker-data 作为工作目录，导入 research 知识库。
回答“研发部差旅报销需要哪些材料”，给出实际原文和页码。
必要时从文档自动识别 Metadata，检索并核验引用。
```

要与老师一起复现 PDF 解析、动态字段、跨文档复用及反馈改进，使用 **[6 页 PDF 与逐步测试手册](docs/HERMES_REPRODUCTION.md)**。手册提供下载目录、OpenRouter 配置、12 道测试题、标准答案和记录表。

使用自己的 PDF 时，将下面的文件路径替换为已经存在的真实路径，并先确认 MinerU API 地址：

```text
/docuthinker 使用 http://127.0.0.1:8000 的 MinerU pipeline 解析 /绝对路径/资料.pdf。
回答“研发部门差旅报销需要哪些材料”，核对页码和原文。
完成后把可复用步骤保存为一个流程，下次用另一份文档测试。
```

**不安装 Hermes 也能测试确定性工具：**

```bash
python3 skills/docuthinker/scripts/docuthinker.py init --kb demo
python3 skills/docuthinker/scripts/docuthinker.py ingest examples/skill-demo/pages.json --kb demo
python3 skills/docuthinker/scripts/docuthinker.py search '研发部 差旅报销 材料' --kb demo
```

输出为 JSON；本地数据在当前目录 `.docuthinker/`。查询命令本身只返回证据，最终自然语言回答由宿主 Agent 生成。

## 执行、学习、复用

```mermaid
flowchart TD
    A[当前任务与文档] --> B[Hermes 理解与检索]
    B --> C[原文核验与执行轨迹]
    C --> D[Hermes 提炼通用流程]
    D --> E[保存版本化流程 / 导出 Skill]
    E --> F[新任务复用与反馈]
    F --> B
    F --> D
```

轨迹记录操作、结果引用和校验状态，不保存原始问题、正文或答案。Hermes 从任务上下文提取通用步骤；代码拒绝从未校验的任务生成流程。复用时重新读取当前知识库的字段和权限，重新检索，不能把旧答案当成新任务结果。改进生成新版本，保留旧版。

这是 **可复用流程记忆**，不是训练模型，也不保证一次成功后就能泛化到所有任务。

## 两种模式

| 能力 | 默认本地 Skill | 可选原平台 |
|---|---|---|
| 运行依赖 | Python 标准库、SQLite FTS5 | 原 Docker / FastAPI 服务 |
| Metadata / Intent | Hermes 当前模型 + 结构化 JSON 校验 | 原模型接口、动态 Milvus 字段目录 |
| 检索 | 中文 bigram / BM25 关键词检索 | BGE Embedding、Milvus、重排 |
| PDF | 连接已有 MinerU，或导入解析 JSON | 原 MinerU pipeline 入库流程 |
| 存储 | 本地 SQLite，保留原文件由用户管理 | MinIO 原文/图片/JSON + SQLite |
| 权限 | 单个 OS 用户的本地工作目录 | 后端登录身份、KB、活动版本强制隔离 |
| 引用 | 当前 run 的片段、页码、版本、原文核验 | 原网页引用与服务端校验 |
| 多 Agent | 使用宿主模型的流程编排，无嵌套 CrewAI | 原 LangGraph / CrewAI 保留 |
| 复用 | 执行轨迹 → 通用流程 → 版本反馈 → SKILL.md | 服务端轨迹可由 Hermes 总结 |

本地 Metadata 只绑定有引用依据的切片；不把一页里的保留期限、部门或版本强加给整份 PDF。校验器确认来源对应关系，语义支持关系、适用范围和计算仍由 Agent 核对。显式筛选无结果时不会自动放宽。

## 使用与代码

- **[完整安装、使用、测试指南](docs/HERMES_SKILL.md)**
- **[与老师复现：测试 PDF、12 道题与验收记录](docs/HERMES_REPRODUCTION.md)**
- [Skill 入口](skills/docuthinker/SKILL.md)
- [本地确定性工具](skills/docuthinker/scripts/docuthinker.py)
- [流程版本与反馈](skills/docuthinker/scripts/workflows.py)
- [原平台说明](PLATFORM.md) · [原部署手册](docs/DEPLOYMENT.md)

原 `app/`、Docker 配置、账号和索引流程保留。此版本基于仓库已有的检索精简提交继续改造，不替换已安装平台的数据，也不创建新的前端框架。

## 测试

```bash
python3 -S -m unittest discover -s tests_skill -v
```

`-S` 禁用 site-packages，验证 Skill 路径确实不需要原平台依赖。测试包含实际 SQLite FTS5、中文检索、Metadata/过滤、版本检查、学习复用闭环与 HTTP 边界；模型决策和用户已有 MinerU/Milvus 服务需要实际环境验收。独立 CI 在 `.github/workflows/skill.yml`；原平台测试保留。

参考：[Hermes Skills System](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills) · [Creating Skills](https://hermes-agent.nousresearch.com/docs/developer-guide/creating-skills)。本项目是兼容该格式的独立 Skill，不是 Hermes 官方组件。
