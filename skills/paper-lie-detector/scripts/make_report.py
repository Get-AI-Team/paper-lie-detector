#!/usr/bin/env python3
"""把批量检查的结果做成一个 HTML 报告：先总后分，左侧可以跳到概览和每一篇论文。

用法：python3 make_report.py 目录 [--lang zh|en] [--out 报告.html]
读取 目录/scan.json 和 目录/review.json，只用标准库。图片都嵌在文件里，可以单独发给别人。

review.json 由复核的人（或 agent）写：
{
  "headline": "一句话结论",
  "notice": "可选，显示在最上面的提醒",
  "summary": ["最要紧的几句"],
  "leads": {
    "p01-1": {"grade": "fabrication", "title": "一句话现象", "why": "矛盾在哪", "tried": "试过的失误解释，为什么不成立",
               "open": "还不能排除什么", "need": "拿到什么材料能定"},
    "x1": {"grade": "drop", "why": "为什么是误报"}
  },
  "extra": {"p03": [{"grade": "unclear", "title": "...", "where": "...", "why": "...", "need": "..."}]},
  "papers": {"p01": "这一篇的一句话小结"},
  "together": "几条合起来看",
  "next": ["下一步做什么"]
}
grade：fabrication 疑似伪造，falsification 疑似篡改，unclear 存疑，error 一般差错，cleared 可合理解释，drop 误报。
线索自带的 where 和 detail 是中文；报告用别的语言时，在这里写上同名字段就会替换掉。
没写到的线索在报告里标为“待复核”，不算结论。
"""
import argparse
import base64
import html
import json
import re
import sys
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

GRADES = ("fabrication", "falsification", "unclear", "todo", "error", "cleared")
SUSPECT = GRADES[:2]
FABRICATED = {"uniform_random", "constant_difference", "constant_ratio", "same_decimals", "repeated_run", "duplicate_rows"}  # 与 batch.py 一致
ZH = {
    "brand": "论文测谎仪", "overview": "概览", "cross": "跨论文", "scope": "范围和方法", "papers": "论文", "find": "找论文", "report": "公开论文检查报告",
    "fabrication": "疑似伪造", "falsification": "疑似篡改", "unclear": "存疑", "error": "一般差错", "cleared": "可合理解释", "todo": "待复核", "todo_fab": "待复核，数据伪造线索", "retracted": "已撤稿", "clean": "没有发现问题", "nofull": "没有全文，只查了撤稿记录",
    "all": "全部", "flagged": "需关注", "first": "重点问题", "together": "合起来看", "next": "下一步", "list": "全部论文", "wall": "每个方块是一篇论文，点开看详情",
    "lead_org": "这次从约 {total} 篇里查了 {n} 篇。其中一部分是特意挑出来的有撤稿、更正或关注记录的论文，所以这里的比例不能用来推算整个机构。",
    "lead_person": "找到 {found} 篇公开论文，查了 {n} 篇，其中 {full} 篇拿到了全文。",
    "auto": "自动筛查完成，{n} 条线索等待复核", "auto_none": "自动筛查完成，在查过的范围内没有发现线索",
    "todo_note": "还有 {n} 条线索没有复核。它们是程序找出的异常，可能是误报，不是结论。",
    "match": "为什么算进来", "coverage": "查了什么", "official": "官方记录", "notice": "看声明", "where": "位置", "saw": "现象", "why": "与原文的矛盾", "tried": "已排除的差错", "open": "尚不能排除", "need": "核实所需材料",
    "maybe": "可能的正常解释", "raw": "程序输出", "chance": "纯属巧合的概率约 {x}", "notfound": "在查过的范围内没有发现问题。", "nofull_long": "没有能公开下载的全文，这一篇只查了撤稿、更正和关注记录。",
    "prev": "上一篇", "nextp": "下一篇", "both": "涉及论文", "no_cross": "没有发现不同论文之间重复使用的图片或数据。",
    "c_text": "全文", "c_images": "图片", "c_tables": "表格", "c_data": "数据文件", "c_refs": "参考文献", "none": "没有", "u_images": "{n} 张", "u_tables": "{n} 张", "u_data": "{n} 个", "u_refs": "{n} 条有编号",
    "t_xml": "PMC 开放全文", "t_arxiv": "arXiv PDF", "t_pdf": "出版社开放 PDF", "sources": "论文从哪里找", "found_n": "{n} 篇", "failed": "没查成：{e}",
    "checked": "查了", "notchecked": "没查", "same": "同名但没算进来的",
    "same_note": "下面是姓名相同、但确认不了是同一个人的记录，没有算进报告。", "same_ax": "arXiv 上还有 {n} 篇同名论文，首页没有找到所给的单位，也没有共同的合作者，没有算进来。",
    "m": {"orcid": "本人的 ORCID 页面或论文里的 ORCID", "openalex": "OpenAlex 归到这位作者名下", "name_org": "同一位作者的姓名和单位都对得上", "initial_org": "姓、名字首字母和单位对得上", "org": "论文里有作者写了这个单位",
          "arxiv_orcid": "arXiv 作者页绑定了这个 ORCID", "arxiv_name": "arXiv 上姓名相同", "arxiv_page": "论文首页写了这个单位", "arxiv_coauthor": "姓名相同，且有两位以上共同的合作者", "rw_name_org": "撤稿库里姓名和单位都对得上", "rw_org": "撤稿库里写了这个单位"},
    "scope_did": ["撤稿、更正和关注记录（Retraction Watch）", "照片类图片（显微、电泳、CT 等）有没有重复使用，包括翻转、旋转、缩放，单篇之内和不同论文之间都比", "随文公开的数据表：有没有随机数特征、固定差值、整段重复、相同小数", "正文里写全的统计检验，重算 p 值；表格里的百分比和人数对不对得上", "是否引用了已撤稿的论文；引用的 arXiv 编号和题名对不对得上", "翻译洗稿留下的怪词、忘删的 AI 回复，以及 arXiv 管理员标注的文字重叠"],
    "scope_not": ["付费墙后面的全文。没有全文的论文只查了撤稿记录", "抄袭、代写、署名争议", "统计图和示意图是否雷同，没有公开的原始数据", "参考文献是否逐条真实存在（只核对了带 arXiv 编号的）"],
    "scope_not_images": "有 {n} 对相似度较低的图片没有来得及比", "levels": [["fabrication", "数据或结果的特征与真实测量不相容，指向凭空编造、随机生成或由别的数据推算而来。最高级。"], ["falsification", "真实材料被改动、挪用或有方向地取舍，单一失误无法解释。"], ["unclear", "多种解释均成立，现有材料不足以区分。"], ["error", "单一操作失误即可解释，且有独立证据支持。"], ["cleared", "有写明的或学科通行的理由。"]], "level": "等级说明", "hist": "把取值范围分成 20 段，每段有多少条记录。真实测量通常中间多、两头少。", "disclaimer": "本报告只描述论文材料中的现象，不认定任何人的动机或责任。没有发现问题，不等于论文没有问题。是否构成学术不端，由有权限的单位调查认定。",
    "same_name": "同名的人可能混进来，也可能漏掉。发现算错的论文，应当先去掉再看结论。", "made": "由开源 skill「论文测谎仪」生成", "by": "Get Run 支持的项目", "date": "检查日期", "year": "年份", "paper": "论文", "result": "结果", "unknown": "年份不详", "dropped": "复核时排除了 {n} 条误报。",
}
EN = {
    "brand": "Paper Lie Detector", "overview": "Overview", "cross": "Across papers", "scope": "Scope and method", "papers": "Papers", "find": "Find a paper", "report": "Check of published papers",
    "fabrication": "Suspected fabrication", "falsification": "Suspected falsification", "unclear": "Unresolved", "error": "Honest error", "cleared": "Accounted for", "todo": "To review", "todo_fab": "To review, possible fabrication", "retracted": "Retracted", "clean": "Nothing found", "nofull": "No full text, notices only",
    "all": "All", "flagged": "Flagged", "first": "Main findings", "together": "Taken together", "next": "Next steps", "list": "All papers", "wall": "Each square is one paper. Open it for details.",
    "lead_org": "This run covered {n} of about {total} papers. Some were picked because they carry a retraction, correction or concern, so the shares here say nothing about the institution as a whole.",
    "lead_person": "Found {found} public papers and checked {n}, {full} of them in full text.",
    "auto": "Automatic screening done, {n} leads to review", "auto_none": "Automatic screening done, no leads in what was checked",
    "todo_note": "{n} leads have not been reviewed. They are anomalies found by a program, may be false alarms, and are not conclusions.",
    "match": "Why it is included", "coverage": "What was checked", "official": "Official record", "notice": "Read the notice", "where": "Where", "saw": "What we see", "why": "Conflict with the paper", "tried": "Errors ruled out", "open": "Not ruled out", "need": "Evidence needed",
    "maybe": "Possible innocent reasons", "raw": "Program output", "chance": "chance of coincidence about {x}", "notfound": "Nothing found in what was checked.", "nofull_long": "No full text is openly available. Only retraction, correction and concern records were checked.",
    "prev": "Previous", "nextp": "Next", "both": "Papers involved", "no_cross": "No image or data reuse found between papers.",
    "c_text": "Full text", "c_images": "Images", "c_tables": "Tables", "c_data": "Data files", "c_refs": "References", "none": "None", "u_images": "{n}", "u_tables": "{n}", "u_data": "{n}", "u_refs": "{n} with an ID",
    "t_xml": "PMC open full text", "t_arxiv": "arXiv PDF", "t_pdf": "Publisher's open PDF", "sources": "Where papers came from", "found_n": "{n}", "failed": "failed: {e}",
    "checked": "Checked", "notchecked": "Not checked", "same": "Same name, not included",
    "same_note": "These records share the name but could not be tied to the same person. They are not part of this report.", "same_ax": "{n} more arXiv papers share the name, but neither the affiliation nor two known co-authors were found. They were left out.",
    "m": {"orcid": "On the person's ORCID record, or their ORCID is in the paper", "openalex": "OpenAlex lists it under this author", "name_org": "Name and affiliation match on the same author", "initial_org": "Surname, initial and affiliation match", "org": "An author gives this affiliation",
          "arxiv_orcid": "arXiv author page linked to this ORCID", "arxiv_name": "Same name on arXiv", "arxiv_page": "The affiliation is on the first page", "arxiv_coauthor": "Same name and at least two known co-authors", "rw_name_org": "Name and affiliation match in Retraction Watch", "rw_org": "Affiliation listed in Retraction Watch"},
    "scope_did": ["Retractions, corrections and concerns (Retraction Watch)", "Reuse of photographic images (microscopy, blots, scans), including flips, rotation and scaling, within each paper and across papers", "Published data files: random-number patterns, constant offsets, repeated runs, identical decimals", "Fully reported tests, with p values recomputed; percentages against counts in tables", "Citations of retracted papers; whether cited arXiv IDs match their titles", "Tortured phrases, leftover AI replies, and text overlap flagged by arXiv admins"],
    "scope_not": ["Full text behind paywalls. Those papers were only checked for notices", "Plagiarism, ghostwriting and authorship disputes", "Whether charts or diagrams are alike, and raw data that is not public", "Whether every reference exists (only those with arXiv IDs were checked)"],
    "scope_not_images": "{n} less similar image pairs were not compared", "levels": [["fabrication", "The data have features real measurement does not produce, pointing to invented, randomly generated or derived values. The most serious level."], ["falsification", "Real material was altered, relabelled or selectively changed, and no single error explains it."], ["unclear", "More than one explanation holds. The material available cannot separate them."], ["error", "One ordinary error explains it, and independent evidence supports that."], ["cleared", "There is a stated reason, or it is normal practice in the field."]], "level": "Levels", "hist": "Number of records in 20 equal ranges. Real measurements usually peak somewhere and thin out at both ends.", "disclaimer": "This report describes what is in the papers. It makes no finding about anyone's intent or responsibility. Nothing found does not mean nothing wrong. Only the bodies with authority can decide whether something is misconduct.",
    "same_name": "People who share a name can be mixed in, and papers can be missed. Remove any wrongly included paper before relying on the result.", "made": "Made with the open-source Paper Lie Detector skill", "by": "Supported by Get Run", "date": "Checked on", "year": "Year", "paper": "Paper", "result": "Result", "unknown": "No year", "dropped": "{n} false alarms were removed during review.",
}
KIND = {
    "image_reuse": ("两处图片重合", "Two image areas match"), "constant_difference": ("两列数字只差一个常数", "Two columns differ by a constant"), "constant_ratio": ("两列数字成固定比例", "Two columns keep a fixed ratio"),
    "uniform_random": ("数据像随机数一样均匀分布", "Data spread evenly, like random numbers"), "same_decimals": ("小数部分相同，整数不同", "Same decimals, different integers"), "repeated_run": ("整段数字重复", "A run of numbers repeats"), "duplicate_rows": ("整行重复", "Duplicate rows"), "arithmetic_run": ("数字等差排列", "Numbers in even steps"),
    "last_digit": ("末位数字分布异常", "Uneven last digits"), "round_numbers": ("整数过多", "Too many round numbers"), "sort_break": ("排序中有错位的行", "Rows out of sort order"), "mixed_font": ("同一列混用字体", "Mixed fonts in one column"),
    "percent": ("人数和百分比对不上", "Count and percentage disagree"), "p_value": ("重算的 p 值对不上", "Recomputed p value disagrees"), "tortured_phrase": ("正文里有洗稿常见的怪词", "Tortured phrases in the text"), "ai_leftover": ("正文里留有 AI 的回复", "Leftover AI reply in the text"),
    "arxiv_overlap": ("arXiv 标注了文字重叠", "arXiv flagged text overlap"), "cites_retracted": ("引用了已撤稿的论文", "Cites retracted papers"), "ref_mismatch": ("引用的 arXiv 编号对不上", "Cited arXiv IDs don't match"),
}
NATURE = {"Retraction": ("撤稿", "Retraction"), "Expression of concern": ("关注声明", "Expression of concern"), "Correction": ("更正", "Correction"), "Reinstatement": ("恢复发表", "Reinstatement"), "arXiv withdrawal": ("arXiv 撤回", "Withdrawn from arXiv")}
REASONS = {
    "Investigation by Journal/Publisher": "期刊或出版社调查", "Investigation by Company/Institution": "单位调查", "Investigation by Third Party": "第三方调查", "Investigation by ORI": "美国科研诚信办公室（ORI）调查",
    "Misconduct - Official Investigation(s) and/or Finding(s)": "官方调查或认定存在不端行为", "Misconduct by Author": "作者不端行为", "Falsification/Fabrication of Data": "篡改或伪造数据", "Falsification/Fabrication of Image": "篡改或伪造图片", "Falsification/Fabrication of Results": "篡改或伪造结果",
    "Manipulation of Images": "操纵图片", "Manipulation of Results": "操纵结果", "Duplication of/in Image": "图片重复", "Duplication of Data": "数据重复", "Duplication of/in Article": "重复发表", "Plagiarism of/in Article": "抄袭", "Euphemisms for Plagiarism": "文字重复（声明用语委婉）", "Euphemisms for Duplication": "内容重复（声明用语委婉）", "Euphemisms for Misconduct": "不端行为（声明用语委婉）", "Plagiarism of Text": "文字抄袭", "Plagiarism of Image": "图片抄袭", "Plagiarism of Data": "数据抄袭", "Duplication of Text": "文字重复", "Manipulation of Data": "操纵数据", "Salami Slicing": "拆分发表",
    "Unreliable Results and/or Conclusions": "结果或结论不可靠", "Unreliable Data": "数据不可靠", "Unreliable Image": "图片不可靠", "Concerns/Issues about Data": "数据存疑", "Concerns/Issues about Image": "图片存疑", "Concerns/Issues about Results and/or Conclusions": "结果或结论存疑",
    "Concerns/Issues about Referencing/Attributions": "引用存疑", "Concerns/Issues about Authorship/Affiliation": "署名或单位存疑", "Concerns/Issues about Peer Review": "同行评审存疑", "Compromised Peer Review": "同行评审被操纵", "Paper Mill": "论文工厂", "Rogue Editor": "编辑违规",
    "Computer-Aided Content or Computer-Generated Content": "计算机生成内容", "Notice - Limited or No Information": "声明没有说明原因", "Error in Data": "数据有误", "Error in Image": "图片有误", "Error in Analyses": "分析有误", "Error in Results and/or Conclusions": "结果或结论有误", "Error in Text": "文字有误", "Error in Methods": "方法有误", "Error in Materials": "材料有误", "Error in Cell Lines/Tissues": "细胞系或组织有误", "Contamination of Cell Lines/Tissues": "细胞系或组织被污染", "Contamination of Materials": "材料被污染", "Error by Journal/Publisher": "期刊或出版社的差错", "Duplication of Content through Error by Journal/Publisher": "期刊或出版社误重复刊登", "Error by Third Party": "第三方差错",
    "Concerns/Issues about Article": "论文存疑", "Concerns/Issues about Methods": "方法存疑", "Concerns/Issues about Third Party Involvement": "第三方参与存疑", "Concerns/Issues about Human Subject Welfare": "受试者保护存疑", "Concerns/Issues about Animal Welfare": "动物福利存疑", "Informed/Patient Consent - None/Withdrawn": "缺少知情同意", "False/Forged Authorship": "虚假署名", "False/Forged Affiliation": "虚假单位",
    "Ethical Violations by Author": "作者违反伦理", "Misconduct by Third Party": "第三方不端行为", "Misconduct by Company/Institution": "单位不端行为", "Lack of Approval from Author": "未经作者同意", "Lack of Approval from Third Party": "未经第三方同意", "Lack of Approval from Company/Institution": "未经单位同意", "Objections by Third Party": "第三方有异议", "Objections by Company/Institution": "单位有异议", "Copyright Claims": "版权问题", "Withdrawn to Publish in Different Journal": "撤回后另投他刊", "Taken from Dissertation/Thesis": "取自学位论文", "Civil Proceedings": "涉及民事诉讼", "Criminal Proceedings": "涉及刑事诉讼", "Legal Reasons and/or Threats": "法律原因", "Cites Retracted Work": "引用了已撤稿的论文", "Publishing Ban": "禁止发表", "Updated to Expression of Concern": "后来改为关注声明",
    "Original Data and/or Images not Provided and/or not Available": "提供不出原始数据或图片", "Results Not Reproducible": "结果无法重现", "Objections by Author(s)": "作者有异议", "Author Unresponsive": "作者未回应", "Breach of Policy by Author": "作者违反规定", "Lack of IRB/IACUC Approval and/or Compliance": "缺少伦理审批",
    "Withdrawn as Out of Date": "内容过时撤回", "Updated to Retraction": "后来改为撤稿", "Updated to Correction": "后来改为更正", "Legal Reasons/Legal Threats": "法律原因", "Conflict of Interest": "利益冲突", "Retract and Replace": "撤回并替换", "Removed": "已移除",
}
HIDE = {"Doing the Right Thing", "No Further Action", "Miscommunication with/by Author", "Miscommunication with/by Journal/Publisher", "Miscommunication with/by Third Party", "Date of Article and/or Notice Unknown", "Upgrade/Update of Prior Notice(s)", "Notice - Unable to Access via current resources", "Notice - Lack of", "Temporary Removal"}
LOADED = re.compile(r"造假|实锤|学术不端|欺骗|骗|(?<!疑似)(?<!数据)(伪造|篡改)|fraud|misconduct|faked|(?<!suspected )(fabricated|falsified)", re.I)

CSS = """
:root{color-scheme:only light;--bg:#fff;--soft:#f5f7f7;--ink:#14191d;--mute:#5b6771;--line:#e2e7e9;--fabrication:#b4231a;--falsification:#dd6b20;--unclear:#a88a12;--error:#3f7fa6;--cleared:#1c8a70;--todo:#7b8790;--clean:#d5dcdf;--retracted:#14191d}
*{box-sizing:border-box;min-width:0}html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;-webkit-font-smoothing:antialiased;display:grid;grid-template-columns:308px minmax(0,1fr)}
a{color:inherit;text-underline-offset:.22em;text-decoration-thickness:1px;text-decoration-color:color-mix(in srgb,currentColor 35%,transparent)}a:hover{text-decoration-color:currentColor}
:focus-visible{outline:2px solid var(--ink);outline-offset:2px;border-radius:4px}
h1,h2,h3,p,ul,ol,dl,dd,figure{margin:0;padding:0}ul,ol{list-style:none}h1,h2,h3{font-weight:600;line-height:1.3;text-wrap:balance}
nav{position:sticky;top:0;height:100vh;display:flex;flex-direction:column;border-right:1px solid var(--line);background:var(--soft);font-size:14px;line-height:1.5}
nav>div{padding:26px 22px 14px}nav .who{font-size:19px;font-weight:600;line-height:1.35;overflow-wrap:anywhere}nav .sub{color:var(--mute);margin-top:4px}
nav .top{padding:0 12px 14px;border-bottom:1px solid var(--line)}nav a{display:flex;gap:10px;align-items:baseline;padding:7px 10px;border-radius:7px;text-decoration:none}
nav a:hover{background:color-mix(in srgb,var(--ink) 5%,transparent)}nav a.on{background:var(--bg);box-shadow:0 0 0 1px var(--line);font-weight:600}nav a .n{margin-left:auto;color:var(--mute);font-weight:400;font-variant-numeric:tabular-nums}
nav .tools{padding:14px 22px 8px;display:grid;gap:10px}nav input{font:inherit;font-size:16px;width:100%;height:38px;padding:0 12px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink)}
.chips{display:flex;gap:6px}.chips button{font:inherit;cursor:pointer;padding:4px 12px;border:1px solid var(--line);border-radius:14px;background:none;color:var(--mute)}.chips button[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:var(--bg)}
nav ol{overflow-y:auto;flex:1;padding:4px 12px 24px}nav li a span:last-child{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.dot{flex:none;width:10px;height:10px;border-radius:2px;background:var(--c);transform:translateY(1px)}.nofull{--c:transparent!important;box-shadow:inset 0 0 0 1.5px var(--clean)}
.fabrication{--c:var(--fabrication)}.falsification{--c:var(--falsification)}.unclear{--c:var(--unclear)}.error{--c:var(--error)}.cleared{--c:var(--cleared)}.todo{--c:var(--todo)}.clean{--c:var(--clean)}.retracted{--c:var(--retracted)}
main{padding:clamp(28px,5vw,72px) max(5vw,20px) 80px}main>section{max-width:980px;margin-inline:auto;scroll-margin-top:120px}.card{scroll-margin-top:24px}.js main>section{display:none}.js main>section.on{display:block}
.eyebrow{color:var(--mute);font-size:15px}h1:lang(zh),h2:lang(zh),h3:lang(zh){word-break:keep-all;overflow-wrap:anywhere}figure svg{display:block;width:100%;height:auto}h1{font-size:clamp(28px,3.7vw,44px);line-height:1.22;margin-top:10px}section[id^=p] h1{font-size:clamp(24px,2.7vw,33px)}h2{font-size:24px;margin:clamp(44px,5vw,64px) 0 18px}h3{font-size:19px}
.lead{margin-top:18px;max-width:44em;color:var(--mute)}.say{margin-top:18px;max-width:44em;display:grid;gap:10px;font-size:17px}
.warn{margin-top:22px;padding:14px 18px;border-radius:10px;background:var(--soft);max-width:52em}
.counts{display:flex;flex-wrap:wrap;gap:18px 34px;margin-top:34px}.counts li{display:grid;gap:2px}.counts b{font-size:34px;line-height:1.1;font-weight:600;font-variant-numeric:tabular-nums}.counts span{display:flex;gap:8px;align-items:center;font-size:14px;color:var(--mute)}
.wall{display:flex;gap:clamp(3px,.7vw,9px);align-items:flex-end;margin-top:30px;padding-bottom:8px;overflow-x:auto}.wall div{flex:1 1 0;min-width:26px;display:flex;flex-direction:column-reverse;gap:4px;align-items:stretch}
.wall a{display:block;height:20px;border-radius:3px;background:var(--c);transition:transform .15s}.wall a:hover{transform:scale(1.12)}.wall a.r{box-shadow:inset 0 -6px 0 var(--ink)}.wall span{order:-1;font-size:12px;color:var(--mute);text-align:center;font-variant-numeric:tabular-nums;margin-top:4px}
.small{font-size:14px;color:var(--mute)}
.first li{display:grid;grid-template-columns:9.5em minmax(0,1fr);gap:18px;padding-block:15px;border-top:1px solid var(--line)}.first li:last-child{border-bottom:1px solid var(--line)}.first a{font-weight:600}.first p{font-size:14px;color:var(--mute);margin-top:2px}
.tag{color:var(--c);font-weight:600;font-size:15px}
table{width:100%;border-collapse:collapse;font-size:15px}th{font-weight:400;color:var(--mute);text-align:left;font-size:14px}td,th{padding:11px 14px 11px 0;border-top:1px solid var(--line);vertical-align:top}thead th{border-top:0}td:first-child{white-space:nowrap;color:var(--mute);font-variant-numeric:tabular-nums}td:last-child{width:12em}
.meta{margin-top:14px;color:var(--mute);font-size:15px;display:flex;flex-wrap:wrap;gap:4px 18px}
.official{margin-top:28px;padding:20px 24px;border-radius:12px;background:var(--ink);color:#fff}.official b{font-size:18px}.official p{margin-top:4px;opacity:.86;font-size:15px}
.card{padding-block:30px;border-top:1px solid var(--line)}.card h3{margin-top:4px;font-size:21px}.card dl{margin-top:16px;display:grid;gap:10px}.card dl div,.facts div{display:grid;grid-template-columns:8.2em minmax(0,1fr);gap:16px}.card dt,.facts dt{color:var(--mute);font-size:15px}.card dd{overflow-wrap:anywhere;white-space:pre-line}
figure{margin-top:20px}figure img{display:block;max-width:100%;height:auto;border:1px solid var(--line);border-radius:8px}figcaption{margin-top:9px;font-size:14px;color:var(--mute)}
.nums{width:auto;margin-top:18px;font-variant-numeric:tabular-nums}.nums td,.nums th{text-align:right;padding:5px 0 5px 28px;color:var(--ink)}.nums td:first-child,.nums th:first-child{padding-left:0;color:var(--ink)}.nums td:last-child{width:auto}
details{margin-top:14px;font-size:14px;color:var(--mute)}summary{cursor:pointer}details p{margin-top:6px;overflow-wrap:anywhere}
.facts dt.tag{color:var(--c)}.facts{display:grid;gap:8px;font-size:15px}.bul{display:grid;gap:8px;max-width:48em}.bul li{padding-left:18px;position:relative}.bul li:before{content:"";position:absolute;left:2px;top:.75em;width:5px;height:5px;border-radius:50%;background:var(--clean)}
.pager{display:flex;justify-content:space-between;gap:24px;margin-top:64px;padding-top:20px;border-top:1px solid var(--line);font-size:15px}.pager a{max-width:46%}.pager a:last-child{margin-left:auto;text-align:right}
.end{margin-top:64px;padding-top:20px;border-top:1px solid var(--line);font-size:14px;color:var(--mute);display:grid;gap:6px;max-width:54em}
.burger{display:none}
@media(max-width:900px){body{display:block}nav{position:sticky;height:auto;z-index:2;border-right:0;border-bottom:1px solid var(--line)}nav>div:first-child{padding:12px 20px;display:flex;align-items:center;gap:12px}nav .sub{display:none}nav .who{font-size:16px}.burger{display:block;margin-left:auto;font:inherit;padding:7px 16px;border:1px solid var(--line);border-radius:18px;background:var(--bg);color:var(--ink)}
.js nav:not(.open)>:not(:first-child){display:none}nav ol{max-height:52vh}html:not(.js) nav{position:static}.first li,.card dl div,.facts div{grid-template-columns:1fr;gap:2px}td:last-child{width:8em}}
@media print{body{display:block}nav{display:none}.js main>section{display:block;break-after:page}.official{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}
"""
JS = """
{const d=document,$=(s,r=d)=>r.querySelector(s),A=(s,r=d)=>[...r.querySelectorAll(s)];d.documentElement.classList.add('js');
const nav=$('nav'),show=()=>{let id=decodeURIComponent(location.hash.slice(1))||'overview',e=d.getElementById(id),s=e&&e.closest('main>section')||$('#overview');
A('main>section').forEach(x=>x.classList.toggle('on',x===s));A('nav a').forEach(a=>{const on=a.hash==='#'+s.id;a.classList.toggle('on',on);on?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current');if(on&&a.closest('ol'))a.scrollIntoView({block:'nearest'})});
nav.classList.remove('open');requestAnimationFrame(()=>e&&e!==s?e.scrollIntoView({behavior:'instant'}):scrollTo({top:0,behavior:'instant'}))};
addEventListener('hashchange',show);show();
let only=false;const f=$('#q'),run=()=>{const q=f.value.trim().toLowerCase();A('nav ol li').forEach(l=>{l.hidden=(only&&!l.dataset.f)||!l.textContent.toLowerCase().includes(q)})};f.oninput=run;
A('.chips button').forEach((b,i)=>b.onclick=()=>{only=!!i;A('.chips button').forEach(x=>x.setAttribute('aria-pressed',x===b));run()});
$('.burger').onclick=()=>nav.classList.toggle('open')}
"""


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def text(s):
    """允许 review 里写数组。"""
    return esc("；".join(map(str, s)) if isinstance(s, list) else s)


class Report:
    def __init__(self, scan, review, folder, lang):
        self.s, self.r, self.dir, self.zh, self.t = scan, review, folder, lang == "zh", ZH if lang == "zh" else EN
        self.papers = scan["papers"]
        self.by = {p["id"]: p for p in self.papers}
        self.dropped = 0
        self.found = {p["id"]: self.pick(p.get("leads") or [], p["id"]) for p in self.papers}
        self.cross = self.pick(scan.get("cross") or [], None)
        self.touch = defaultdict(list)
        for c in self.cross:
            for i in c["papers"]:
                self.touch[i].append(c)

    def pick(self, leads, pid):
        out = []
        for x in leads:
            v = self.r.get("leads", {}).get(x["id"]) or {}
            if v.get("grade") == "drop":
                self.dropped += 1
                continue
            out.append({**x, **v, "grade": v.get("grade", "todo")})
        for k, v in enumerate((self.r.get("extra") or {}).get(pid) or [], 1) if pid else []:
            out.append({"id": f"{pid}-e{k}", "type": "", **v})
        return sorted(out, key=lambda x: (GRADES.index(x["grade"]), x.get("type") not in FABRICATED, not x.get("strong", True)))

    def pulled(self, p):
        return any(n["nature"] in ("Retraction", "arXiv withdrawal") for n in p.get("notices") or [])

    def state(self, p):
        """一篇论文的总状态：先看疑似伪造和篡改，再看是否撤稿，然后是其余等级。"""
        got = sorted({x["grade"] for x in self.found[p["id"]] + self.touch[p["id"]]} - {"cleared"}, key=GRADES.index)
        if self.pulled(p) and not (got and got[0] in SUSPECT):
            return "retracted"
        return got[0] if got else "clean" if p["got"]["text"] else "nofull"

    def tag(self, x):
        return self.t["todo_fab" if x["grade"] == "todo" and x.get("type") in FABRICATED else x["grade"]]

    def kind(self, x):
        return KIND.get(x.get("type"), ("", ""))[0 if self.zh else 1]

    def title(self, x):
        return x.get("title") or self.kind(x) or x.get("where") or x["id"]

    def dot(self, state):
        return f'<span class="dot {state}"></span>'

    def image(self, x):
        f = (self.dir / x["view"]).resolve() if x.get("view") else None
        if not f or not f.is_relative_to(self.dir.resolve()) or not f.is_file():
            return ""
        mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp"}.get(f.suffix[1:].lower())
        caps = " / ".join(c[:220] for c in x.get("captions") or [] if c)
        return f'<figure><img alt="{esc(x.get("where"))}" src="data:image/{mime};base64,{base64.b64encode(f.read_bytes()).decode()}"><figcaption>{esc(caps)}</figcaption></figure>' if mime else ""

    def bars(self, x):
        """二十等分的人数分布。"""
        b = x.get("bins") or []
        if not b:
            return ""
        top, (lo, hi) = max(b), x["range"]
        rects = "".join(f'<rect x="{i * 45 + 1}" y="{170 - 160 * n / top:.1f}" width="42" height="{160 * n / top:.1f}" rx="2"><title>{n}</title></rect>' for i, n in enumerate(b))
        return (f'<figure><svg viewBox="0 0 900 196" role="img" aria-label="{esc(self.t["hist"])}"><g fill="var(--c)">{rects}</g><path d="M0 170.5H900" stroke="var(--line)"/><g fill="var(--mute)" font-size="15"><text x="0" y="191">{lo:,.4g}</text>'
                f'<text x="900" y="191" text-anchor="end">{hi:,.6g}</text></g></svg><figcaption>{esc(self.t["hist"])}</figcaption></figure>')

    def numbers(self, x):
        rows = x.get("pairs") or []
        if not rows:
            return ""
        a, _, b = (x.get("where") or "").partition(" 与 ")
        return '<table class="nums"><thead><tr><th>A</th><th>B</th></tr></thead><tbody>' + "".join(f"<tr><td>{esc(p)}</td><td>{esc(q)}</td></tr>" for p, q in rows[:8]) + "</tbody></table>" + (f'<p class="small">A：{esc(a)}<br>B：{esc(b)}</p>' if b else "")

    def card(self, x, papers=False):
        t, rows = self.t, []
        if papers:
            rows.append((t["both"], "<br>".join(f'<a href="#{esc(i)}">{esc(self.by[i]["title"])}</a>（{esc(self.by[i]["year"])}）' for i in dict.fromkeys(x["papers"]))))
        rows += [(t["where"], esc(x.get("where"))), (t["saw"], esc(x.get("detail")) if self.zh or x["grade"] != "todo" and not re.search(r"[\u4e00-\u9fff]", x.get("detail") or "") else "")]
        rows += [(t[k], text(x.get(k))) for k in ("why", "tried", "open", "need")]
        if x["grade"] == "todo" and self.zh:
            rows.append((t["maybe"], text(([x["hint"]] if x.get("hint") else []) + (x.get("innocent") or []))))
        more = ""
        if x.get("expected_by_chance") is not None:
            more = f'<p class="small" style="margin-top:14px">{esc(t["chance"].format(x=x["expected_by_chance"]))}</p>'
        if not self.zh and re.search(r"[\u4e00-\u9fff]", x.get("detail") or ""):
            more += f'<details><summary>{t["raw"]}</summary><p lang="zh">{esc(x["detail"])}</p></details>'
        return (f'<article class="card {x["grade"]}" id="{esc(x["id"])}"><p class="tag">{self.tag(x)}</p><h3>{esc(self.title(x))}</h3><dl>'
                + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows if v) + f"</dl>{self.image(x)}{self.bars(x)}{self.numbers(x)}{more}</article>")

    def notices(self, p):
        out, t = "", self.t
        for n in p.get("notices") or []:
            name = NATURE.get(n["nature"], (n["nature"],) * 2)[0 if self.zh else 1]
            why = [REASONS.get(r, r) if self.zh else r for r in n.get("reasons") or [] if r not in HIDE]
            link = f' <a href="https://doi.org/{esc(urllib.parse.quote(n["doi"], safe="/"))}">{t["notice"]}</a>' if n.get("doi") else ""
            out += f'<b>{esc(name)}{"，" if self.zh and n.get("date") else " " if n.get("date") else ""}{esc(n.get("date"))}</b><p>{esc(("、" if self.zh else "; ").join(why))}{link}</p>'
        return f'<div class="official"><p style="margin:0 0 6px">{t["official"]}</p>{out}</div>' if out else ""

    def links(self, p):
        out = []
        if p.get("doi"):
            out.append(f'<a href="https://doi.org/{esc(urllib.parse.quote(p["doi"], safe="/"))}">DOI {esc(p["doi"])}</a>')
        if p.get("arxiv"):
            out.append(f'<a href="https://arxiv.org/abs/{esc(urllib.parse.quote(p["arxiv"], safe="/"))}">arXiv {esc(p["arxiv"])}</a>')
        if p.get("pmcid"):
            out.append(f'<a href="https://pmc.ncbi.nlm.nih.gov/articles/{esc(urllib.parse.quote(p["pmcid"]))}/">{esc(p["pmcid"])}</a>')
        return "".join(f"<span>{x}</span>" for x in out)

    def paper(self, i):
        p, t = self.papers[i], self.t
        got, found, cross = p["got"], self.found[p["id"]], self.touch[p["id"]]
        cards = "".join(self.card(x) for x in found) + "".join(self.card(x, True).replace(f'id="{esc(x["id"])}"', "", 1) for x in cross)
        none = "" if cards else f'<p class="lead">{t["notfound"] if got["text"] else t["nofull_long"]}</p>'
        note = (self.r.get("papers") or {}).get(p["id"])
        cover = [(t["c_text"], t.get(f't_{got["text"]}', "") or t["none"])] + [(t[f"c_{k}"], t[f"u_{k}"].format(n=n) if n else t["none"]) for k, n in (("images", got["images"]), ("tables", got.get("tables", 0)), ("data", got["data"]), ("refs", got.get("refs_checked", 0)))]
        cover = cover if got["text"] else cover[:1]
        cover.append((t["match"], "；".join(t["m"].get(m, m) for m in p["matches"]) if self.zh else "; ".join(t["m"].get(m, m) for m in p["matches"])))
        around = [(self.papers[j], t[k]) if 0 <= j < len(self.papers) else None for j, k in ((i - 1, "prev"), (i + 1, "nextp"))]
        pager = "".join(f'<a href="#{esc(q["id"])}"{" style=margin-left:auto;text-align:right" if k == t["nextp"] else ""}>{k}<br><span class="small">{esc(q["title"][:90])}</span></a>' for q, k in filter(None, around))
        notes = [n for n in got["notes"] if self.zh]
        return (f'<section id="{esc(p["id"])}"><p class="eyebrow">{esc(p["journal"] or "")}{"，" if self.zh else ", "}{esc(p["year"] or t["unknown"])}</p><h1>{esc(p["title"])}</h1><p class="meta">{self.links(p)}</p>'
                + (f'<p class="say">{esc(note)}</p>' if note else "") + self.notices(p) + none + f'<div style="margin-top:34px">{cards}</div>'
                + f'<h2>{t["coverage"]}</h2><dl class="facts">' + "".join(f"<div><dt>{k}</dt><dd>{esc(v)}</dd></div>" for k, v in cover) + "</dl>"
                + (f'<ul class="bul small" style="margin-top:16px">{"".join(f"<li>{esc(n)}</li>" for n in notes[:8])}</ul>' if notes else "") + f'<div class="pager">{pager}</div></section>')

    def overview(self):
        t, s, r = self.t, self.s, self.r
        state = {p["id"]: self.state(p) for p in self.papers}
        c = Counter(state.values())
        todo = sum(x["grade"] == "todo" for x in [*self.cross, *(y for v in self.found.values() for y in v)])
        c["retracted"] = sum(map(self.pulled, self.papers))
        n, full = len(self.papers), sum(bool(p["got"]["text"]) for p in self.papers)
        head = r.get("headline") or (t["auto"].format(n=todo) if todo else t["auto_none"])
        org = s["subject"]["kind"] == "org"
        lead = t["lead_org" if org else "lead_person"].format(found=s["found"], n=n, full=full, total=f'{s["total_estimate"]:,}')
        counts = "".join(f'<li><b>{c[k]}</b><span>{self.dot(k)}{t[k]}</span></li>' for k in ("fabrication", "falsification", "retracted", "unclear", "todo", "error", "clean", "nofull") if c[k])
        years = defaultdict(list)
        for p in self.papers:
            years[p["year"] or 0].append(p)
        known = [y for y in years if y]
        cols = list(range(min(known), max(known) + 1)) if known and max(known) - min(known) < 45 else sorted(known)
        cols = ([0] if 0 in years else []) + cols
        order = ("fabrication", "falsification", "retracted", "unclear", "todo", "error", "clean", "nofull")
        wall = "".join("<div>" + f'<span>{y % 100:02d}</span>'.replace(">00<", ">–<" if not y else ">00<") + "".join(f'<a class="{state[p["id"]]}{" r" if self.pulled(p) else ""}" href="#{esc(p["id"])}" title="{esc(p["title"])}" aria-label="{esc(p["title"])}，{t[state[p["id"]]]}"></a>' for p in sorted(years.get(y, []), key=lambda p: order.index(state[p["id"]]))) + "</div>" for y in cols)
        top = sorted([(x, x["papers"][0], True) for x in self.cross] + [(x, k, False) for k, v in self.found.items() for x in v], key=lambda z: (GRADES.index(z[0]["grade"]), z[0].get("type") not in FABRICATED, not z[2], not z[0].get("strong", True)))
        top = [z for z in top if z[0]["grade"] in GRADES[:4]][:10]
        first = "".join(f'<li class="{x["grade"]}"><span class="tag">{self.tag(x)}</span><div><a href="#{esc(x["id"])}">{esc(self.title(x))}</a><p>{esc(" / ".join(self.by[i]["title"] for i in dict.fromkeys(x["papers"])) if cr else self.by[pid]["title"])}</p></div></li>' for x, pid, cr in top)
        rows = "".join(f'<tr><td>{esc(p["year"] or "–")}</td><td><a href="#{esc(p["id"])}">{esc(p["title"])}</a><br><span class="small">{esc(p["journal"])}</span></td><td>{self.dot(state[p["id"]])} {t[state[p["id"]]]}</td></tr>' for p in self.papers)
        out = f'<section id="overview"><p class="eyebrow">{esc(s["subject"]["name"])}{"，" if self.zh else ", "}{t["report"]}</p><h1>{esc(head)}</h1>' + (f'<p class="warn">{esc(r["notice"])}</p>' if r.get("notice") else "")
        if r.get("summary"):
            out += '<div class="say">' + "".join(f"<p>{esc(x)}</p>" for x in r["summary"]) + "</div>"
        out += f'<p class="lead">{esc(lead)}</p>' + (f'<p class="warn">{esc(t["todo_note"].format(n=todo))}</p>' if todo and r.get("headline") or todo else "")
        out += f'<ul class="counts">{counts}</ul><div class="wall">{wall}</div><p class="small">{t["wall"]}</p>'
        if first:
            out += f'<h2>{t["first"]}</h2><ul class="first">{first}</ul>'
        if r.get("together"):
            out += f'<h2>{t["together"]}</h2><p style="max-width:46em">{text(r["together"])}</p>'
        if r.get("next"):
            out += f'<h2>{t["next"]}</h2><ul class="bul">{"".join(f"<li>{esc(x)}</li>" for x in r["next"])}</ul>'
        out += f'<h2>{t["list"]}</h2><table><thead><tr><th>{t["year"]}</th><th>{t["paper"]}</th><th>{t["result"]}</th></tr></thead><tbody>{rows}</tbody></table>'
        return out + f'<div class="end"><p>{t["disclaimer"]}</p><p>{t["date"]}{"：" if self.zh else ": "}{esc(s["date"])}</p><p><a href="https://get-ai-team.github.io/paper-lie-detector/{"" if self.zh else "en/"}">{t["made"]}</a> <a href="https://get-apikey.com/?utm_source=paper-lie-detector&amp;utm_medium=report">{t["by"]}</a></p></div></section>'

    def scope(self):
        t, s = self.t, self.s
        li = lambda xs: '<ul class="bul">' + "".join(f"<li>{esc(x)}</li>" for x in xs) + "</ul>"
        skipped = (s.get("image_stats") or {}).get("pairs_skipped", 0)
        out = f'<section id="scope"><p class="eyebrow">{esc(s["subject"]["name"])}</p><h1>{t["scope"]}</h1><h2>{t["checked"]}</h2>{li(t["scope_did"])}<h2>{t["notchecked"]}</h2>{li(t["scope_not"] + ([t["scope_not_images"].format(n=skipped)] if skipped else []))}'
        out += f'<h2>{t["level"]}</h2><dl class="facts">' + "".join(f'<div class="{k}"><dt class="tag">{t[k]}</dt><dd>{esc(v)}</dd></div>' for k, v in t["levels"]) + "</dl>"
        out += f'<h2>{t["sources"]}</h2><dl class="facts">' + "".join(f'<div><dt>{esc(x["name"])}</dt><dd>{esc(t["found_n"].format(n=format(x["count"], ",")) if x["ok"] else t["failed"].format(e=x["error"]))}</dd></div>' for x in s["sources"]) + "</dl>"
        out += f'<p class="lead">{t["same_name"]}</p>' + (f'<p class="lead">{t["dropped"].format(n=self.dropped)}</p>' if self.dropped else "")
        if s.get("same_name_records") or s.get("arxiv_unconfirmed_total"):
            out += f'<h2>{t["same"]}</h2>'
            if s.get("same_name_records"):
                out += f'<p class="small">{t["same_note"]}</p><ul class="bul small" style="margin-top:12px">' + "".join(f'<li>{esc(x["title"])}<br>{esc(x["institution"][:160])}</li>' for x in s["same_name_records"][:20]) + "</ul>"
            if s.get("arxiv_unconfirmed_total"):
                out += f'<p class="small" style="margin-top:14px">{t["same_ax"].format(n=s["arxiv_unconfirmed_total"])}</p>'
        return out + f'<div class="end"><p>{t["disclaimer"]}</p></div></section>'

    def html(self):
        t, s = self.t, self.s
        nav = "".join(f'<li{" data-f=1" if st not in ("clean", "nofull") else ""}><a href="#{esc(p["id"])}">{self.dot(st)}<span>{esc(p["year"] or "")} {esc(p["title"])}</span></a></li>' for p in self.papers for st in [self.state(p)])
        cross = f'<section id="cross"><p class="eyebrow">{esc(s["subject"]["name"])}</p><h1>{t["cross"]}</h1><div style="margin-top:30px">{"".join(self.card(x, True) for x in self.cross) or "<p class=lead>" + t["no_cross"] + "</p>"}</div></section>'
        name = esc(s["subject"]["name"])
        return (f'<!DOCTYPE html>\n<html lang="{"zh-CN" if self.zh else "en"}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><meta name="referrer" content="no-referrer">'
                f'<title>{name}{"：" if self.zh else ": "}{t["report"]}</title><style>{CSS}</style></head><body><nav aria-label="{t["papers"]}"><div><div><p class="who">{name}</p><p class="sub">{esc(s["subject"].get("org") if s["subject"]["kind"] == "person" and s["subject"].get("org") else t["report"])}</p></div><button class="burger" type="button">{t["papers"]}</button></div>'
                f'<div class="top"><a href="#overview">{t["overview"]}</a><a href="#cross">{t["cross"]}<span class="n">{len(self.cross)}</span></a><a href="#scope">{t["scope"]}</a></div>'
                f'<div class="tools"><input id="q" type="search" placeholder="{t["find"]}" aria-label="{t["find"]}"><div class="chips"><button type="button" aria-pressed="true">{t["all"]} {len(self.papers)}</button><button type="button" aria-pressed="false">{t["flagged"]}</button></div></div><ol>{nav}</ol></nav>'
                f'<main>{self.overview()}{cross}{"".join(self.paper(i) for i in range(len(self.papers)))}{self.scope()}</main><script>{JS}</script></body></html>\n')


def problems(scan, review):
    """review.json 里不能发布的写法。返回（错误，提醒）。"""
    bad, warn = [], []
    known = {x["id"]: p for p in scan["papers"] for x in p.get("leads") or []} | {x["id"]: None for x in scan.get("cross") or []}
    ids = {p["id"]: p for p in scan["papers"]}
    items = [(k, v, known.get(k)) for k, v in (review.get("leads") or {}).items()] + [(f"extra {k} 第 {i} 条", v, ids.get(k)) for k, vs in (review.get("extra") or {}).items() for i, v in enumerate(vs, 1)]
    bad += [f"leads 里的 {k} 在 scan.json 里不存在" for k in review.get("leads") or {} if k not in known]
    bad += [f"{part} 里的 {k} 不是论文编号" for part in ("extra", "papers") for k in review.get(part) or {} if k not in ids]
    for k, v, p in items:
        g = v.get("grade")
        if g not in (*SUSPECT, "unclear", "error", "cleared", "drop"):
            bad.append(f"{k} 的 grade 不对：{g}")
        elif g in SUSPECT and not all(v.get(f) for f in ("title", "why", "tried", "open", "need")):
            bad.append(f"{k} 判为 {g}，必须写全 title、why、tried、open、need")
        elif g != "drop" and not v.get("title"):
            bad.append(f"{k} 缺 title")
        if LOADED.search(json.dumps({k: x for k, x in v.items() if k != "grade"}, ensure_ascii=False)) and not (p and p.get("notices")):
            warn.append(f"{k} 用了定性的词，但这篇没有官方记录。只写现象，或写成“疑似伪造”“疑似篡改”")
    if LOADED.search(json.dumps([review.get(x) for x in ("headline", "summary", "together")], ensure_ascii=False)):
        warn.append("总结里有定性的词。只有引用官方结论时才能用，并写明是谁认定的；其余写成“疑似”")
    return bad, warn


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--lang", choices=("zh", "en"), default="zh")
    ap.add_argument("--out", help="默认是 目录/report.html")
    a = ap.parse_args(argv)
    d = Path(a.folder)
    scan = json.loads((d / "scan.json").read_text(encoding="utf-8"))
    f = d / "review.json"
    review = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    bad, warn = problems(scan, review)
    if bad:
        sys.exit("review.json 有问题：\n- " + "\n- ".join(bad))
    r = Report(scan, review, d, a.lang)
    out = Path(a.out) if a.out else d / "report.html"
    out.write_text(r.html(), encoding="utf-8")
    left = [x["id"] for x in [*r.cross, *(y for v in r.found.values() for y in v)] if x["grade"] == "todo"]
    print(json.dumps({"report": str(out.resolve()), "size_kb": out.stat().st_size // 1000, "papers": len(r.papers), "not_reviewed": left[:40], "not_reviewed_total": len(left), "warnings": warn}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
