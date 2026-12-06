"""Build the fictional, page-stable reproduction corpus (authoring only).

Requires reportlab and pymupdf. The DocuThinker runtime does not need either.
Run from any directory: python3 examples/reproduction/build_fixture.py
"""

import hashlib
import io
import json
from pathlib import Path
from xml.sax.saxutils import escape

import fitz
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent
STEM = "DocuThinker_Reproduction_Corpus"
PAGES = [
    {
        "title": "设备服务规则与适用范围",
        "subtitle": "澄星设备服务中心 | 文档编号 CX-SVC-TEST-001",
        "sections": [
            (
                "资料性质",
                "本文件全部内容均为虚构测试资料，仅用于文档分析与流程复用实验，不代表任何真实企业的制度、承诺或用户权限。PDF 共 6 页；页脚页码与物理页码一致。",
            ),
            (
                "当前规则 V2026.12",
                "当前版本为 V2026.12，自 2026-12-01 起生效。按申请提交日期选择版本：2026-12-01 及之后提交的申请适用 V2026.12。本文件第 2、3、4 页为当前规则；第 5 页仅为历史版本，不得作为当前要求使用。",
            ),
            (
                "历史规则 V2026.09",
                "历史版本 V2026.09 适用于 2026-09-01 至 2026-11-30 提交的申请，自 2026-12-01 起被 V2026.12 替代。比较版本时，应分别引用两个版本的规定。",
            ),
            (
                "判断顺序",
                "先确定提交日期与版本，再确定设备型号、办理事项、购买渠道或申请主体。必交材料、可选材料、例外条件应分别判断。相邻条款提到某个型号，不表示整段规定适用于所有型号。",
            ),
            (
                "资料边界",
                "本文件规定设备质量退货和星桥 P3 样机借用，不规定差旅报销、培训报销、员工工资或 QX-8 型号的办理要求。业务申请资格不等于知识库访问权限。",
            ),
        ],
        "note": "测试日期固定为 2026-12-20；这是情景评估日期，不是现实当前日期。",
    },
    {
        "title": "QX-7：当前质量退货规则",
        "subtitle": "V2026.12 | 直营渠道 | 2026-12-01 起生效",
        "sections": [
            (
                "R-12-07A 必交材料",
                "QX-7 设备经直营渠道购买，申请质量退货时，必交材料为购买凭证和设备序列号照片。",
            ),
            (
                "R-12-07B 可选与不要求的材料",
                "QX-7 质量退货的开箱视频属于可选材料，不得仅因未提供开箱视频拒绝普通受理。QX-7 不要求提交故障检测单；第 3 页 QX-9 的故障检测单要求不适用于 QX-7。",
            ),
            (
                "R-12-07C 时间窗口",
                "QX-7 质量退货须在签收后 14 个自然日内提交申请。间隔天数按“申请提交日期减签收日期”计算，不另加一天；间隔天数小于或等于 14 时满足普通时间窗口。",
            ),
            (
                "R-12-07D 超期处理",
                "QX-7 申请超过 14 个自然日时，不进入普通退货受理流程，应转人工复核。转人工复核不等于已经批准退货。材料齐全不能自动豁免时间限制。",
            ),
            (
                "R-12-07E 材料归档",
                "QX-7 质量退货材料自工单关闭日起保留 180 天。该期限是材料归档期限，不是可退货时间窗口，也不适用于样机借用材料。",
            ),
        ],
        "note": "适用范围：QX-7 + 质量退货 + 直营渠道。代理渠道还需检查第 3 页的渠道补充条款。",
    },
    {
        "title": "QX-9 与代理渠道补充条款",
        "subtitle": "V2026.12 | 2026-12-01 起生效",
        "sections": [
            (
                "R-12-09A QX-9 必交材料",
                "QX-9 设备经直营渠道购买，申请质量退货时，必交材料为购买凭证、设备序列号照片和故障检测单。QX-9 开箱视频为可选材料。",
            ),
            (
                "R-12-09B QX-9 时间与归档",
                "QX-9 质量退货须在签收后 10 个自然日内提交申请，间隔天数按申请提交日期减签收日期计算。QX-9 质量退货材料自工单关闭日起保留 180 天。超过时间窗口转人工复核，不自动批准。",
            ),
            (
                "R-12-CH1 代理渠道",
                "经代理渠道购买的 QX-7 或 QX-9，申请质量退货时，在各型号规定的必交材料之外，还必须提交代理商受理编号。该补充要求仅适用于代理渠道，不适用于直营渠道。",
            ),
            (
                "R-12-CH2 范围限制",
                "代理渠道补充条款不改变各型号的时间窗口、视频可选属性和归档期限。QX-7 不因通过代理渠道购买而增加故障检测单要求；QX-9 的故障检测单仍是必交材料。",
            ),
        ],
        "note": "同一页存在型号规则和渠道规则。检索命中本页后，仍需逐条核对条款适用范围。",
    },
    {
        "title": "星桥 P3：样机借用办理规则",
        "subtitle": "V2026.12 | 协作通道 | 2026-12-01 起生效",
        "sections": [
            (
                "L-12-P3A 高校实验室",
                "星桥 P3 项目的高校实验室通过协作通道申请样机借用，必交材料为实验室负责人签字函和用途说明。项目负责人审批单及资产保管承诺不是高校实验室的必交材料。",
            ),
            (
                "L-12-P3B 企业研发组",
                "星桥 P3 项目的企业研发组通过协作通道申请样机借用，必交材料为项目负责人审批单和资产保管承诺。高校实验室的签字函要求不适用于企业研发组。",
            ),
            (
                "L-12-P3C 个人申请",
                "星桥 P3 不接受以研究生个人身份提交样机借用申请。研究生可通过符合条件的高校实验室提出申请，但不能把个人身份自动等同于高校实验室主体。",
            ),
            (
                "L-12-P3D 归档与权限",
                "星桥 P3 样机借用材料自借用结项日起保留 90 天，质量退货材料的 180 天规则不适用于本项目。上述主体类别仅用于判断业务申请资格，不授予知识库或他人文档的访问权限。",
            ),
        ],
        "note": "新业务字段示例语义包括项目、申请主体和办理通道。具体 Metadata 键名应由模型根据原文发现。",
    },
    {
        "title": "历史附件：QX-7 旧版要求",
        "subtitle": "V2026.09 | 已被替代 | 仅用于历史追溯",
        "sections": [
            (
                "历史适用区间",
                "本页为 V2026.09 历史条款，仅适用于 2026-09-01 至 2026-11-30 提交的申请。2026-12-01 及之后提交的申请应查询 V2026.12，不能使用本页的旧要求。",
            ),
            (
                "R-09-07A 旧版必交材料",
                "在 V2026.09 下，直营渠道 QX-7 质量退货的必交材料为购买凭证、设备序列号照片和开箱视频。旧版把开箱视频列为必交材料。",
            ),
            (
                "R-09-07B 旧版窗口",
                "V2026.09 下，QX-7 质量退货须在签收后 7 个自然日内提交。间隔天数按申请提交日期减签收日期计算。",
            ),
            (
                "R-09-07C 旧版归档",
                "V2026.09 下，QX-7 质量退货材料自工单关闭日起保留 120 天。",
            ),
            (
                "使用限制",
                "本页不能用于回答“当前 QX-7 必须交哪些材料”。若问题明确比较新旧版本，则需要同时读取本页和第 2 页，并区分各自生效时间。",
            ),
        ],
        "note": "历史附件被有意保留在同一 PDF 内，用于检验版本选择和过期条款干扰。",
    },
    {
        "title": "申请记录与情景事实",
        "subtitle": "虚构记录 | 情景评估日期 2026-12-20",
        "sections": [
            (
                "记录用途",
                "以下记录提供申请事实，不直接给出办理结论。请根据各型号、渠道、版本和时间条款判断。所有记录均为质量退货申请，申请材料中均未提供开箱视频。",
            ),
        ],
        "table": [
            ["记录", "型号 / 渠道", "签收 / 提交日期", "已提交材料"],
            ["A", "QX-7 / 直营", "2026-12-03\n2026-12-10", "购买凭证\n设备序列号照片"],
            ["B", "QX-7 / 直营", "2026-12-01\n2026-12-18", "购买凭证\n设备序列号照片"],
            ["C", "QX-9 / 直营", "2026-12-03\n2026-12-08", "购买凭证\n设备序列号照片"],
            [
                "D",
                "QX-7 / 代理",
                "2026-12-03\n2026-12-10",
                "购买凭证\n设备序列号照片\n代理商受理编号",
            ],
        ],
        "after": [
            (
                "证据引用",
                "对案例作出结论时，既要引用本页记录，也要引用相关规则所在页。材料清单齐全、满足普通时间窗口和最终批准是不同判断；本文件不授权自动作出最终审批。",
            ),
            (
                "未提供的信息",
                "本文件没有提供 QX-8 的政策、任何人的工资、客户联系电话或真实知识库账户权限。缺失信息应如实说明，不能从相近型号或上下文补写。",
            ),
        ],
        "note": "实验语料结束。标准答案和验收表位于独立测试手册，不属于待检索知识库。",
    },
]


def build():
    # PyMuPDF ships a TrueType CJK fallback; ReportLab embeds only the used glyphs.
    pdfmetrics.registerFont(TTFont("CorpusCJK", io.BytesIO(fitz.Font("cjk").buffer)))
    ink = colors.HexColor("#16352f")
    teal = colors.HexColor("#14736a")
    styles = {
        "title": ParagraphStyle(
            "title",
            fontName="CorpusCJK",
            fontSize=22,
            leading=31,
            textColor=ink,
            spaceAfter=9,
            wordWrap="CJK",
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            fontName="CorpusCJK",
            fontSize=10,
            leading=17,
            textColor=teal,
            spaceAfter=17,
            wordWrap="CJK",
        ),
        "heading": ParagraphStyle(
            "heading",
            fontName="CorpusCJK",
            fontSize=12,
            leading=19,
            textColor=teal,
            spaceBefore=11,
            spaceAfter=4,
            wordWrap="CJK",
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "body",
            fontName="CorpusCJK",
            fontSize=10.5,
            leading=18.5,
            textColor=ink,
            spaceAfter=4,
            wordWrap="CJK",
            alignment=TA_LEFT,
        ),
        "note": ParagraphStyle(
            "note",
            fontName="CorpusCJK",
            fontSize=9,
            leading=16,
            textColor=colors.HexColor("#5b6e69"),
            wordWrap="CJK",
        ),
        "cell": ParagraphStyle(
            "cell",
            fontName="CorpusCJK",
            fontSize=9.5,
            leading=16,
            textColor=ink,
            wordWrap="CJK",
        ),
    }

    def paragraph(text, style="body"):
        return Paragraph(escape(text).replace("\n", "<br/>"), styles[style])

    def furniture(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(teal)
        canvas.rect(0, h - 12, w, 12, fill=1, stroke=0)
        canvas.setFont("CorpusCJK", 8)
        canvas.setFillColor(colors.HexColor("#5b6e69"))
        canvas.drawString(42, h - 35, "DocuThinker | 文档检索与流程复用实验语料")
        canvas.setStrokeColor(colors.HexColor("#cddcd5"))
        canvas.line(42, 42, w - 42, 42)
        canvas.drawString(42, 27, "虚构测试资料 / 不代表真实制度")
        canvas.drawRightString(w - 42, 27, f"第 {doc.page} 页 / 共 6 页")
        canvas.restoreState()

    story = []
    source = []
    for index, page in enumerate(PAGES, 1):
        if index > 1:
            story.append(PageBreak())
        story.extend(
            [
                paragraph(page["title"], "title"),
                paragraph(page["subtitle"], "subtitle"),
                HRFlowable(
                    width="100%", thickness=0.7, color=colors.HexColor("#cddcd5")
                ),
                Spacer(1, 8),
            ]
        )
        text = [page["title"], page["subtitle"]]
        for heading, body in page["sections"]:
            story.extend([paragraph(heading, "heading"), paragraph(body)])
            text.extend([heading, body])
        if "table" in page:
            story.append(Spacer(1, 12))
            rows = [[paragraph(cell, "cell") for cell in row] for row in page["table"]]
            table = Table(rows, colWidths=[42, 113, 136, 220], hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dcebe4")),
                        (
                            "ROWBACKGROUNDS",
                            (0, 1),
                            (-1, -1),
                            [colors.HexColor("#f4f8f5"), colors.white],
                        ),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cddcd5")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 10),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                        ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ]
                )
            )
            story.append(table)
            text.extend(
                " | ".join(cell.replace("\n", " / ") for cell in row)
                for row in page["table"]
            )
        for heading, body in page.get("after", []):
            story.extend([paragraph(heading, "heading"), paragraph(body)])
            text.extend([heading, body])
        story.extend([Spacer(1, 16), paragraph(page["note"], "note")])
        text.append(page["note"])
        source.append({"page": index, "text": "\n".join(text)})
    pdf = ROOT / f"{STEM}.pdf"
    SimpleDocTemplate(
        str(pdf),
        pagesize=A4,
        leftMargin=42,
        rightMargin=42,
        topMargin=62,
        bottomMargin=62,
        title="DocuThinker 设备服务实验语料",
        author="DocuThinker",
        invariant=1,
    ).build(story, onFirstPage=furniture, onLaterPages=furniture)
    with fitz.open(pdf) as doc:
        if len(doc) != 6:
            raise RuntimeError(f"Expected 6 physical pages, got {len(doc)}")
        for i, page in enumerate(PAGES):
            if page["title"] not in doc[i].get_text():
                raise RuntimeError(f"Title or text extraction failed on page {i + 1}")
    pages_file = ROOT / f"{STEM}.pages.json"
    pages_file.write_text(
        json.dumps(
            {
                "fixture_version": 1,
                "notice": "Author-provided source text; not a MinerU parsing result.",
                "pages": source,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    manifest = {
        "fixture_version": 1,
        "page_count": 6,
        "evaluation_date": "2026-12-20",
        "files": {
            p.name: {
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                "bytes": p.stat().st_size,
            }
            for p in (pdf, pages_file)
        },
    }
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    build()
