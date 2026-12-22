---
name: check-paper-refs
description: 核对论文的参考文献：文献是否真实存在、DOI 与标题是否一致、引用的文章是否已撤稿，也能查出 AI 编造的文献。用户给出参考文献列表、怀疑引用是假的、投稿前想核对文献时使用。Verify that cited references exist, match their DOIs and have not been retracted; catches hallucinated citations.
---

# 查参考文献

脚本 [scripts/check_refs.py](scripts/check_refs.py) 只需要 Python 和网络。它会把文献的标题、作者、DOI 发给 Crossref 和 doi.org；未公开的稿子先征得用户同意。

## 步骤

1. **整理成 JSON**，照抄原文，不要顺手改错：
   ```json
   [{"id": "3", "title": "The GRIM Test", "author": "Brown", "year": 2017, "doi": "10.1177/1948550616673876"}]
   ```
2. **运行**，`--paper-date` 填论文的发表或投稿时间：
   ```bash
   python3 scripts/check_refs.py refs.json --paper-date 2024-05
   ```
3. **按结果处理**：

| status | 接下来 |
| --- | --- |
| `ok` | 不用管 |
| `retracted` | 看 `timing`。撤稿早于本文，才需要追问；再看正文是不是在把它当撤稿案例讨论 |
| `concern` | 读更正或关注声明，看是否影响被引用的内容 |
| `title_mismatch` | 有 `title_exists_as` 就是 DOI 抄错；没有就继续查 |
| `doi_not_found` | 同上。DOI 没注册不等于文章不存在 |
| `not_in_crossref` | 换数据库查：PubMed、OpenAlex、Google Scholar；中文文献查知网、万方；图书查图书馆目录 |
| `check_manually` | 打开 DOI 链接核对标题 |
| `lookup_failed` | 重试。没查到结果，不能算问题 |

4. **看正文用它支撑什么**。撤稿或查无此文的文献，如果撑着主要结论，要单独写一条；正文里根本没有引用到它，就写明“只出现在文献表”，影响很小，不必和数据问题并列。

5. **关键引用要读原文**。支撑主要结论的几条，打开摘要或全文，看原文是不是真的这么说。引用张冠李戴比 DOI 写错严重得多，脚本查不出来。

## 什么时候可以说“查无此文”

至少三个来源都查不到（Crossref 之外再查两个，其中一个要覆盖该文献的语种和类型），而且期刊那一年那一卷的目录里也没有。期刊本身都查不到，就写明这一点。报告里列出查过哪些地方。

多条文献查无此文，通常是 AI 生成后没有核对。照实写现象，定级交给 `oops-or-fraud`。
