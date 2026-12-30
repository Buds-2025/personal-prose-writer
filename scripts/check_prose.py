#!/usr/bin/env python3
"""
专属文风红笔质检扫描器 (check_prose.py)

依据《专属文风写作禁区与审校清单》对文稿进行确定性扫描：
1. [ERROR] 零容忍硬性违规（AI套路句式、口头禅、黑话、伪文艺词、心理标签词、非财务“算账”、感叹号、省略号、项目符号列表、占位符等）—— 必须清零（退出码 1）。
2. [WARN]  语境复核与声学指标告警（双引号概念强调排查、破折号配额、绝对化词分寸、微加粗次数、分句长度分布与超长分句提示、单句段密度）。

用法：
    python3 check_prose.py <draft.md>
    python3 check_prose.py <draft.md> --allow-finance   # 仅当全文确属真实财务/会计/预算核算主题时放行财务“账”字
"""

import argparse
import re
import statistics
import sys
from pathlib import Path

HARD_ERROR_RULES = [
    ("A19", "残留幕后生成或回复痕迹", r"(?:根据你的要求|按照你的要求|按你的要求|改写如下|优化成如下版本|为你撰写如下)"),
    ("A20", "残留未完成占位符或编辑备忘", r"(?:TODO|TBD|待核数据|待补充|【此处|\[此处)"),
    ("A05", "疑似无来源伪精确小数百分比（若确有真实财报/实验口径请核实）", r"\d+\.\d+%"),
    ("A12", "空头权威背书或掉书袋文献腔", r"(?:业内公认|专家普遍认为|研究一致证实|研究表明|据[^，。\n]{2,22}(?:研究报告|调查报告|论文|数据显示))"),
    ("B01", "“通过/随着……使/让……”淹没主语病句", r"(?:通过|经过|由于|随着)[^。！？；\n]{2,35}[，、]\s*(?:使|让)"),
    ("B12", "说教式反问句", r"(?:难道[^。！？\n]{1,35}[吗呢][？?]|岂不[^。！？\n]{1,25}[？?])"),
    ("B19", "“等/等等”与省略号重复叠加", r"(?:等|等等)(?:……|\.\.\.)"),
    ("B20", "公文虚词堆叠与动词名词化", r"(?:予以|加以|呈现出[^，。\n]{1,12}态势)"),
    ("C01", "“不是……而是……”及二元反转句式", r"(?:不是[^。！？；\n]{1,45}而是|并非[^。！？；\n]{1,45}而是|问题不在[^。！？；\n]{1,45}而在|与其说[^。！？；\n]{1,45}不如说|不必再[^。！？；\n]{1,45}而是)"),
    ("C02", "“真正……的是……”或“这是一场关于……”伪深沉句", r"(?:真正[^，。！？；\n]{1,20}的[，、]?\s*是|这是一场关于[^。！？\n]{1,25}的|本质上是一场)"),
    ("C03", "机械序列过渡词（首先/其次/此外/最后/第X维度）", r"(?:(?:^|[。！？；\n]\s*)(?:首先|其次|此外|最后)[，、]|第一点[，、：]|第二点[，、：]|第[一二三四]个(?:层面|维度))"),
    ("C04", "“想象一下/试想一下”命令读者脑补", r"(?:想象一下|试想一下)"),
    ("C05", "标榜直率的口头禅（说白了/坦白讲等）", r"(?:说白了|讲真[，。]|说实话|恕我直言|坦白讲)"),
    ("C06", "“很多人一开始/第一次”模板开场", r"(?:很多人一开始|很多人第一次)"),
    ("C07", "标尺不明的模糊评价词", r"(?:有点轻|有点硬|太虚|不够实|落地太软)"),
    ("C08", "行业口头黑话（接住/落盘/打法/最稳/拿捏）", r"(?:接住|落盘|打法|最稳|拿捏)"),
    ("C09", "预设读者情绪的控场引导（别急/先别慌等）", r"(?:别急[，。]|先别慌|让我们暂停一下)"),
    ("C10", "以说话者气势代替事实", r"(?:我敢说|我必须强调|请记住这句话)"),
    ("C11", "营销式承诺句（你只需要…就能/从此告别）", r"(?:你只需要[^。！？\n]{1,25}就能|从此告别|彻底摆脱)"),
    ("C18", "空泛时代背景开篇套话", r"(?:在当今[^，。\n]{0,15}时代|在[^，。\n]{1,15}浪潮下|随着[^，。\n]{1,18}快速发展|在[^，。\n]{2,15}的今天)"),
    ("C18", "宏大套语堆砌（前所未有/日新月异/时代洪流）", r"(?:前所未有|日新月异|时代洪流|深刻变革)"),
    ("C19", "AI高频粘合过渡词（值得注意的是/无独有偶/与此同时等）", r"(?:值得一提的是|值得注意的是|需要指出的是|不难发现|无独有偶|与此同时)"),
    ("C20", "总结陈词与废话垫词（总而言之/综上所述/归根结底/换句话说）", r"(?:综上所述|总而言之|由此可见|归根结底|换句话说)"),
    ("C21", "“这不仅是……更是……”拔高句", r"这不仅是[^。！？\n]{1,35}更是"),
    ("C22", "报幕式章节过渡或假悬念", r"(?:上一(?:篇|节)我们|下一(?:篇|节)(?:将|继续)|本节就讲到这里|答案究竟是什么)"),
    ("C24", "大厂黑话与生造飞轮模型", r"(?:赋能|抓手|闭环|拉齐|底层逻辑|顶层设计|认知跃迁|价值进化|颗粒度|心智占领|转化心智|增长飞轮|组合拳)"),
    ("C25", "AI伪文艺特稿评论腔大词", r"(?:时代的褶皱|命运的回响|肌理|场域|叩问|救赎|宿命感|叙事|织体|锚点)"),
    ("C26", "社交媒体流行心理标签词", r"(?:精神内耗|内耗|破防|治愈|松弛感|情绪价值)"),
    ("S03", "空洞程度副词或抽象情绪修饰", r"(?:极其|无比|深刻地|巨大的焦虑|令人震撼|难以言喻)"),
]

FINANCE_LEDGER_RULE = (
    "C12",
    "非真实财务场景严禁使用“算账/几笔账/这笔账/账面/冷账”类比",
    r"(?:算[一二三两几]笔账|有几笔账|先算[^，。\n]{0,6}账|算清[^，。\n]{0,8}账|算账|这笔账|时间账|精力账|认知账|情绪账|试错账|冷账|账不是这么算|账面)",
)

WARN_WORDS_RULES = [
    ("C13-C14", "全称或无限时域词（核查是否有事实边界，可改用“多半/往往/不少”）", r"(?:所有|任何|全部|无一例外|永远|绝不|再也不会)"),
    ("C15", "AI高频确定性垫词（删去通常更干净）", r"(?:毫无疑问|毋庸置疑|显而易见|不可否认|事实上|某种程度上|某种意义上)"),
    ("C16", "极值或夸张修饰（核查是否可还原为具体程度白描）", r"(?:史上最|顶级|一劳永逸|100%|百分之百|零门槛|零成本|指数级|颠覆一切|无可替代|彻底)"),
    ("C17", "手指读者的命令式第二人称（严防爹味）", r"(?:你要学会|你应该|你必须|你要明白)"),
]


def count_chinese_chars(s: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", s))


def audit_text(raw_text: str, allow_finance: bool = False) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []

    lines = raw_text.splitlines()
    body_paragraphs: list[str] = []
    headings: list[str] = []

    in_code_block = False
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not stripped:
            continue

        if stripped.startswith("#"):
            headings.append((idx, stripped))
            continue

        # Check S09: Body bullet lists or numbered lists
        if re.match(r"^[-*•]\s+\S+", stripped) and stripped not in ("* * *", "---"):
            errors.append(f"[S09] 第 {idx} 行正文使用了项目符号列表（严禁 Bullet Points）：{stripped[:36]}")
        elif re.match(r"^\d+[.、．]\s*\S+", stripped) and not re.match(r"^\d+\.\d+\s+", stripped):
            errors.append(f"[S09] 第 {idx} 行正文使用了编号列表（应化入自然段叙述）：{stripped[:36]}")

        # Check standalone section dividers (e.g. 一 / 二 / 三 / 01 / 02)
        if re.match(r"^(?:[一二三四五六七八九十]+|0[1-9]|[1-9])$", stripped):
            continue

        body_paragraphs.append((idx, stripped))

    clean_text = "\n".join(p for _, p in body_paragraphs)
    full_check_text = "\n".join([h for _, h in headings] + [p for _, p in body_paragraphs])

    # Run hard regex checks line-by-line for accurate line numbers
    active_hard_rules = list(HARD_ERROR_RULES)
    if not allow_finance:
        active_hard_rules.append(FINANCE_LEDGER_RULE)

    in_code_block = False
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not stripped:
            continue

        for code, desc, pattern in active_hard_rules:
            for m in re.finditer(pattern, stripped):
                errors.append(f"[{code}] 第 {idx} 行命中禁区「{desc}」：…{m.group(0)}…")

        # S06: Zero exclamation marks & zero ellipses
        line_no_img = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", stripped)
        if "！" in line_no_img or "!" in line_no_img:
            errors.append(f"[S06] 第 {idx} 行出现感叹号（全文须零感叹号）：{stripped[:40]}")
        if "……" in stripped or "..." in stripped or "…" in stripped:
            errors.append(f"[S06] 第 {idx} 行出现省略号（全文须零省略号）：{stripped[:40]}")

        # B19: Half-width punctuation adjacent to Chinese characters
        for m in re.finditer(r"[\u4e00-\u9fff][,:;?!]|[,:;?!][\u4e00-\u9fff]", stripped):
            errors.append(f"[B19] 第 {idx} 行中文正文混入英文半角标点：…{m.group(0)}…")

        # Contextual warnings
        for code, desc, pattern in WARN_WORDS_RULES:
            for m in re.finditer(pattern, stripped):
                warnings.append(f"[{code}] 第 {idx} 行含「{m.group(0)}」—— {desc}")

    # S07: Double quotation marks check
    quoted_spans = re.findall(r"“([^”\n]+)”", full_check_text)
    if quoted_spans:
        warnings.append(
            f"[S07] 全文共使用 {len(quoted_spans)} 处双引号：{quoted_spans[:8]} —— 请逐一确认均为真实人物对话或严格原文直引，严禁给普通概念加强调引号！"
        )

    total_cn_chars = count_chinese_chars(clean_text)

    # S07: Em-dash check
    dash_count = full_check_text.count("——")
    max_allowed_dashes = max(2, int((total_cn_chars / 2000.0) * 2 + 0.99))
    if dash_count > max_allowed_dashes:
        errors.append(f"[S07] 破折号（——）出现 {dash_count} 处，超出配额上限（每2000字≤2处），请改用逗号或句号断开。")
    elif dash_count > 0:
        warnings.append(f"[S07] 破折号（——）出现 {dash_count} 处（配额内，若能用逗号/句号断开更佳）。")

    # S09: Bold count check
    bold_spans = re.findall(r"\*\*([^*]+)\*\*", clean_text)
    if len(bold_spans) > 3:
        warnings.append(f"[S09] 正文微加粗共 {len(bold_spans)} 处（建议控制在全篇最核心的 2～3 句以内）。")

    # S08: Subheading structure check
    if len(headings) > 1:
        subheadings = headings[1:]
        for h_idx, h_text in subheadings:
            clean_h = re.sub(r"^#+\s*", "", h_text)
            if not re.match(r"^(?:[一二三四五六七八九十]+|0[1-9]|[1-9])$", clean_h):
                warnings.append(
                    f"[S08] 第 {h_idx} 行存在文字小标题「{clean_h}」：按文风规范，1500字内宜一气呵成不分节，1800字以上仅用极简数字（一/二/三 或 01/02/03）留白分节。"
                )

    # S08: Single-sentence paragraphs & consecutive single-line check
    para_sentence_counts = []
    single_sentence_paras = 0
    consecutive_single = 0
    max_consecutive_single = 0
    for p_idx, p_text in body_paragraphs:
        p_no_bold = p_text.replace("**", "")
        sents = [s.strip() for s in re.split(r"[。！？]", p_no_bold) if count_chinese_chars(s) > 0]
        para_sentence_counts.append(len(sents))
        if len(sents) <= 1:
            single_sentence_paras += 1
            consecutive_single += 1
            max_consecutive_single = max(max_consecutive_single, consecutive_single)
        else:
            consecutive_single = 0

    if max_consecutive_single >= 3:
        errors.append(f"[S08] 出现连续 {max_consecutive_single} 段“一句一行”碎段，违反段落块面铁律。")
    elif single_sentence_paras > 4:
        warnings.append(f"[S08] 单句独立成段共 {single_sentence_paras} 处（建议每篇限 1～4 处关键重音）。")

    # S01: Clause length acoustic check (8-15 chars target)
    clean_no_md = re.sub(r"\*\*", "", clean_text)
    clauses = [c.strip() for c in re.split(r"[。！？；，、：]", clean_no_md) if count_chinese_chars(c) > 0]
    clause_lengths = [count_chinese_chars(c) for c in clauses]

    avg_clause = round(statistics.mean(clause_lengths), 1) if clause_lengths else 0.0
    short_ratio = (
        round(sum(1 for x in clause_lengths if x <= 16) / len(clause_lengths) * 100, 1)
        if clause_lengths
        else 0.0
    )
    long_clauses = [(count_chinese_chars(c), c) for c in clauses if count_chinese_chars(c) > 22]

    if avg_clause > 16.5:
        warnings.append(f"[S01] 平均分句偏长（当前 {avg_clause} 字，目标 8～15 字短句碎步），请进一步拆短。")
    if len(long_clauses) > max(2, len(clauses) // 15):
        top_long = sorted(long_clauses, reverse=True)[:4]
        formatted_long = "；".join(f"({ln}字)「{txt}」" for ln, txt in top_long)
        warnings.append(f"[S01] 检测到 {len(long_clauses)} 处超 22 字长分句，建议拆短：{formatted_long}")

    sentences = [s.strip() for s in re.split(r"[。！？]", clean_no_md) if count_chinese_chars(s) > 0]
    sent_lengths = [count_chinese_chars(s) for s in sentences]
    burstiness = (
        round(statistics.stdev(sent_lengths) / statistics.mean(sent_lengths), 2)
        if len(sent_lengths) >= 3 and statistics.mean(sent_lengths) > 0
        else 0.0
    )
    if len(sent_lengths) >= 5 and burstiness < 0.22:
        warnings.append(f"[S01] 整句长度波动率偏低（变异系数 {burstiness} < 0.22），句子过于整齐匀速，需增加长短错落。")

    metrics = {
        "total_cn_chars": total_cn_chars,
        "paragraphs": len(body_paragraphs),
        "single_sentence_paras": single_sentence_paras,
        "sentences": len(sentences),
        "clauses": len(clauses),
        "avg_clause_chars": avg_clause,
        "short_clause_pct_le16": short_ratio,
        "long_clauses_gt22": len(long_clauses),
        "sentence_burstiness_cv": burstiness,
        "bold_count": len(bold_spans),
        "quote_count": len(quoted_spans),
        "dash_count": dash_count,
    }
    return errors, warnings, metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="专属文风红笔质检扫描器")
    parser.add_argument("file", help="待检查的文稿路径（传 - 则从标准输入读取）")
    parser.add_argument("--allow-finance", action="store_true", help="全文确属真实财务核算/财报预算主题时放行“账”字")
    args = parser.parse_args()

    if args.file == "-":
        text = sys.stdin.read()
    else:
        path = Path(args.file)
        if not path.exists():
            print(f"找不到文件: {path}", file=sys.stderr)
            return 2
        text = path.read_text(encoding="utf-8")

    errors, warnings, metrics = audit_text(text, allow_finance=args.allow_finance)

    print("=== 专属文风红笔质检报告 ===")
    print(
        f"字数(汉字): {metrics['total_cn_chars']} | 段落: {metrics['paragraphs']} (单句段: {metrics['single_sentence_paras']}) | "
        f"平均分句长: {metrics['avg_clause_chars']}字 (≤16字占 {metrics['short_clause_pct_le16']}%, >22字共 {metrics['long_clauses_gt22']}处) | "
        f"句长波动CV: {metrics['sentence_burstiness_cv']} | 微加粗: {metrics['bold_count']}处 | 引号: {metrics['quote_count']}处 | 破折号: {metrics['dash_count']}处"
    )
    print("-" * 60)

    if errors:
        print(f"❌ 发现 {len(errors)} 处硬性禁区违规（必须全部清零后方可交付）：")
        for err in errors:
            print(f"  - {err}")
    else:
        print("✅ 硬性禁区扫描：0 违规（通过）")

    if warnings:
        print(f"\n⚠️  共有 {len(warnings)} 项语境与声学复核提示（请逐条确认）：")
        for w in warnings:
            print(f"  - {w}")
    else:
        print("✅ 语境与声学指标：全部处于理想区间")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
