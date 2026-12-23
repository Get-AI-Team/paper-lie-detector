<p align="center"><img src="assets/banner.svg" alt="论文测谎仪：输入一个名字，一键排查学术不端" width="100%"></p>

<p align="center"><b>简体中文</b> · <a href="README.en.md">English</a> · <a href="https://get-ai-team.github.io/paper-lie-detector/">网站</a></p>

**输入一个名字，一键排查学术不端。** 学者或机构都可以。它会自动找出公开论文，逐篇检查数据、图片和参考文献，再把不同论文放在一起比对，最后生成一份可以逐篇查看的 HTML 报告。

<p align="center"><a href="https://get-ai-team.github.io/paper-lie-detector/demo/"><img src="site/img/report.zh.webp" alt="示例报告的概览页：左侧是论文导航，右侧是结论和各等级的篇数" width="860"></a></p>

<p align="center"><a href="https://get-ai-team.github.io/paper-lie-detector/demo/">打开示例报告</a>（人物、机构、论文和数据全部虚构）</p>

只有一篇论文也能查。每条异常都先用单一操作失误去解释，解释不通、又有硬证据，才列为疑似伪造或疑似篡改，并写明还缺什么证据。

由 [Get Run](https://get-apikey.com/) 发起，MIT 许可，欢迎一起改进。

## 查一位学者或一个机构

直接告诉你的 agent：

- “查一下 ×× 大学的 ××× 有没有学术不端”
- “把这个机构近五年的论文排查一遍，出一份报告”

它会按这个顺序做：

1. **确认身份。** 有同名的先请你选。有 ORCID 最准。
2. **找论文。** 检索 arXiv、PMC、Europe PMC、ORCID 和 OpenAlex，下载开放的全文、原图和数据表。默认最多 60 篇，可以调。
3. **逐篇检查，再跨论文比对。** 同一张照片换了标签用在另一篇里，两项研究的表格里出现同一段数字，只看一篇时发现不了。
4. **复核。** 程序给出的只是线索，agent 回到原文逐条核对，剔除误报。数据伪造和随机生成的线索排在最前面。
5. **出报告。** 单个 HTML 文件，先总后分，左侧导航可以跳到概览和每一篇。文件存在你的电脑上，不会自动公开。

撤稿和更正直接引用 [Retraction Watch](https://gitlab.com/crossref/retraction-watch-data) 的记录，首次使用要下载约 70 MB。不绕付费墙。想自己跑脚本，见[完整流程](skills/paper-lie-detector/references/batch.md)。

## 单篇论文的例子

我们编了[一篇假论文](examples/demo/paper.md)，在里面埋了笔误、标错的单位、正常的共用对照，也埋了伪造的数据和改过的图片。论文说下面四张照片来自四只不同的动物：

<p align="center"><img src="examples/demo/fig2.png" alt="示例论文图 2，四个面板的合成荧光照片" width="460"></p>

D 是 A 左右翻转、再调低对比度得到的。贴错文件，不会顺手把照片翻过来。

| 发现 | 等级 | 依据 |
| --- | --- | --- |
| 两组独立动物，20 行里 18 行恰好差 3.10 | 🔴 疑似伪造 | 独立测量不会这样 |
| 图 2D 是图 2A 的镜像 | 🟠 疑似篡改 | 翻转、调对比度、改标签，至少要三步操作 |
| p = .041，重算是 .074 | 🟡 存疑 | 单侧检验也算不出 .041，而且错误让结论变成了显著 |
| 表 1 的均值 5.92，28 只动物的整数评分算不出来 | 🔵 一般差错 | 摘要写的是 5.29，t 值也只和 5.29 对得上，是两位数字写反了 |
| 表 2 的 p 值和“SD”对不上 | 🔵 一般差错 | 把“SD”当成 SEM 重算，两个 p 都对上了，是标签写错 |
| 图 3A 和图 2A 是同一张照片 | 🟢 可合理解释 | 图注写明了共用对照 |

完整的[检查报告](examples/demo/report.md)由 agent 在没看过[答案](examples/demo/answers.md)的情况下写成。

## 真实案例

用这个 skill 重跑两篇已有学校通报、也已撤稿的论文，数据和命令都公开：

- **同济大学 / *Nature***：两个不同的实验，35 个数，个个恰好差 5。
- **南开大学 / *Nature Cancer***：两组独立的测量，8 行里有 7 行小数点后八位完全一样。

[完整过程](examples/cases/china.md)里有官方结论、重跑命令、判定理由，以及哪些结论不能下。结论早已公布，所以这不是盲测。英文版 README 用的是另外两个[美国案例](examples/cases/us.md)。

## 安装

最省事的办法，是把这段话发给你的 agent：

```
帮我安装「论文测谎仪」skill：把 https://github.com/Get-AI-Team/paper-lie-detector 里的 skills/paper-lie-detector 文件夹原样下载到你的 skill 目录。如果已有同名的，先问我再覆盖。装好后告诉我怎么用，再问我要查哪位学者、哪个机构，还是哪篇论文。
```

也可以自己装：

**Claude Code**

```
/plugin marketplace add Get-AI-Team/paper-lie-detector
/plugin install paper-lie-detector@get-run
```

**Codex、Cursor 等其他 agent**

```bash
npx skills add Get-AI-Team/paper-lie-detector
```

**Get Run 桌面端**：把本仓库克隆到本地，在“设置 → 导入 → 技能”里选择 `skills` 文件夹，导入后启用“paper-lie-detector”。

需要 Python 3.10 以上。查学者和机构、查图片、读 Excel 还需要 [uv](https://docs.astral.sh/uv/)，它会自动装依赖；查图片要用能看图的模型。

## 使用

查学者和机构见上文。查单篇，直接说就行：

- “查一下这篇论文有没有造假：`paper.pdf`”
- “我下周投稿，帮我自查一遍数据和图”
- “图 2D 和图 2A 好像是同一张，这算差错还是造假？”
- “这份参考文献里有没有 AI 编的？”

只装一个 skill，查哪一项由它自己安排：

| 查什么 | 具体看 |
| --- | --- |
| [数字](skills/paper-lie-detector/references/check-stats.md) | 均值、SD、百分比、p 值、置信区间能不能同时成立 |
| [图片](skills/paper-lie-detector/references/check-images.md) | 有没有重复使用、翻转、旋转、局部复制 |
| [原始数据](skills/paper-lie-detector/references/check-data.md) | 有没有随机生成、复制的痕迹和不自然的关系 |
| [参考文献](skills/paper-lie-detector/references/check-refs.md) | 是否存在、DOI 对不对、有没有撤稿 |

## 怎么定级

| 等级 | 意思 |
| --- | --- |
| 🔴 疑似伪造 | 数据特征与真实测量不相容，指向编造、随机生成或由别的数据推算。最高级，最先复核 |
| 🟠 疑似篡改 | 真实材料被改动、挪用或有方向地取舍，单一失误无法解释 |
| 🟡 存疑 | 多种解释均成立，写明要什么材料才能分开 |
| 🔵 一般差错 | 单一操作失误即可解释，而且有独立证据支持 |
| 🟢 可合理解释 | 有写明的或学科通行的理由 |

判断时看五个方面：要不要动手才能做到、错误是不是总帮到结论、有几处、合不合自然规律、作者怎么回应。完整步骤见[定级方法](skills/paper-lie-detector/references/verdict.md)，常见情形见[对照表](skills/paper-lie-detector/references/patterns.md)。

## 用之前请知道

- **“疑似”不等于认定。** 论文里看不出人的动机。是否构成学术不端，要由所在单位、期刊或主管部门调查。
- **没查出问题，不等于论文没问题。** 精心编造的数据可以通过所有这些检查。付费墙后的论文拿不到全文，只能查撤稿记录。
- **同名的人很多。** 报告只收身份对得上的论文，对不上的单独列出。看报告前，先确认查的是不是这个人。
- **目前不查**：抄袭和文字重复率、代写、署名争议。Western blot 单个条带的重复，主要靠模型看图，程序帮不上多少。
- **给论文定级，不给人定级。** 不打诚信分，不给学者和机构排名。公开质疑之前，请回原文核对，并先问作者或期刊。捏造事实举报他人，举报人也要担责。
- **会发出去什么。** 查学者和机构时，姓名、机构名和论文编号会发给 arXiv、NCBI、Europe PMC、ORCID、OpenAlex、ROR 和出版社网站。查文献时，参考文献的标题、作者和 DOI 会发给 Crossref 和 doi.org。脚本不会发送正文。
- **未公开的稿子要保密。** 你用的 AI 模型会读到全文，请确认这符合期刊和单位的规定。

## 参与

最想要的是**误报案例**和**各学科的正常惯例**，它们直接决定会不会冤枉人。做法见 [CONTRIBUTING.md](CONTRIBUTING.md)。

检查方法来自前人的公开研究：GRIM（Brown & Heathers）、statcheck（Nuijten 等）、图片重复的分类（Bik 等）、INSPECT-SR，以及 Crossref 收录的 Retraction Watch 撤稿数据。同类开源项目里，[scrutiny](https://cran.r-project.org/package=scrutiny) 的统计检查更全，[PaperConan](https://github.com/zixixr/paperconan) 专攻原始数据，值得一起用。

## 关于 Get Run

[Get Run](https://get-apikey.com/) 提供 macOS、Windows、Linux 桌面 AI 智能体与模型 API，可连接模型、MCP 与 Skills。本项目不依赖 Get Run，任何支持 skill 的 agent 都能用。
