# 查一个人或一个机构

给一个名字，把能公开找到的论文批量查一遍，最后出一份 HTML 报告：先是概览，再是每一篇，左侧导航可以跳转。

脚本负责找论文、下载和初筛，**你负责复核**。没有复核过的线索不是结论。

## 1. 先确认是谁

同名的人很多，拼音名尤其多。认错人，后面全错。

```bash
uv run scripts/batch.py who "Given Family" --org "University Name"   # 查人
uv run scripts/batch.py who --org "机构名"                            # 查机构
```

- 中文名先换成英文署名：拼音，两种顺序都试（`Xiaoming Wang`、`Wang Xiaoming`）。机构用英文全名，`who --org` 认中文，会给出英文名和 ROR 编号。
- 候选只有一个，或单位、领域都对得上，直接往下做。
- **有两个以上对得上的，列出姓名、单位、领域、篇数，请用户选。** 用户没给单位，又分不清时，也要问。
- 优先用 ORCID，其次 OpenAlex 编号，最后才是“姓名加单位”。换过单位的，几个单位用分号隔开写在 `--org` 里。

## 2. 找论文、下载

```bash
uv run scripts/batch.py fetch 目录 --orcid 0000-0000-0000-0000 --name "Given Family" --org "单位一; 单位二"
uv run scripts/batch.py fetch 目录 --org "University Name" --ror https://ror.org/xxxxxxxxx --max 100
```

来源：arXiv、PMC 开放全文、Europe PMC、ORCID、OpenAlex、出版社的开放 PDF，撤稿记录用 Retraction Watch。默认最多 60 篇，用 `--max`、`--from`、`--to` 调整。60 篇大约要几分钟，先告诉用户在做什么。

看输出里的 `sources`：有没查成的来源，报告里会写明。OpenAlex 提示额度用完时，可以等第二天，或请用户设 `OPENALEX_API_KEY`（免费）。

不绕付费墙，不用盗版站。用户自己有权限的 PDF，可以放进 `目录/papers/编号/paper.pdf` 再检查。

## 3. 检查

```bash
uv run scripts/batch.py check 目录
```

单篇查：图片重复，数据表里的随机数特征、固定差值、整段重复，p 值和百分比，撤稿文献，对不上的 arXiv 引用，洗稿怪词，arXiv 标注的文字重叠。**跨论文查**：不同论文之间重复使用的照片和数字，这是只看一篇时发现不了的。

结果在 `目录/scan.json`：`cross` 是跨论文的线索，`papers[].leads` 是每一篇的。

## 4. 复核

按这个顺序，直到全部看完：

1. **指向数据伪造的**：`uniform_random`、`constant_difference`、`same_decimals`、`constant_ratio`、`repeated_run`、`duplicate_rows`，以及跨论文的数字重复。
2. **跨论文的图片**。
3. 篇内的图片，没有 `hint` 的先看。
4. 其余。

每一条都要：打开原文，在 `目录/papers/编号/` 里；图片线索先看 `目录/evidence/` 里的对照图，再对图注；按 [verdict.md](verdict.md) 定级。线索多时，如果能开子 agent，按论文分给它们并行看，给它们 verdict.md 和对应的论文目录，由你汇总。

脚本常见的误报，判 `drop`：
- 局部放大图，同一视野的单通道与合成图，图注写明的共用对照。
- 电泳条带本来就相似，对齐后细节并不一致。
- 两篇是同一篇的不同版本，或者写明了用的是同一批样本、同一个队列。
- 两篇表格里引用了同一份参考值或基线结果。
- PDF 取字串行造成的 p 值和参考文献错误。

撤稿和更正是官方记录，直接引用原因。**撤稿不等于伪造**，很多是诚实的错误。

没有线索的论文，不用再逐篇通读，报告里会写明只做了自动检查。用户点名要细看的，按单篇的流程做。

## 5. 写 review.json，出报告

在 `目录/review.json` 里写复核结果，格式见 `scripts/make_report.py` 开头的说明，用用户的语言写。

```bash
python3 scripts/make_report.py 目录 --lang zh     # 或 en
```

- 等级写英文代号：`fabrication` 疑似伪造，`falsification` 疑似篡改，`unclear` 存疑，`error` 一般差错，`cleared` 可合理解释，`drop` 误报。
- `headline` 一句话说清查了什么、最要紧的是什么。例如“48 篇中，2 篇的数据疑似伪造，1 篇的图片疑似篡改”。
- `warnings` 里的提醒逐条改掉。
- 报告是单个文件，存在用户电脑上。把路径告诉用户，对话里只说最要紧的几条。

## 底线

- **给论文定级，不给人定级。** 不打“诚信分”，不写“此人造假”，不给机构排名。
- 一篇论文有很多作者。不推断是哪位作者造成的。
- 机构的抽样不是随机的（有撤稿记录的会优先选进来），不能从比例推算整个机构。
- 只用公开的学术记录。不查、不写与论文无关的个人信息。
- 不替用户把报告发到网上。用户要公开时，提醒他们先请作者或期刊回应；对具名的人公开未经认定的指控，可能要承担法律责任。
