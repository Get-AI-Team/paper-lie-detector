<p align="center"><img src="assets/banner.svg" alt="论文测谎仪：是手滑，还是造假？" width="100%"></p>

<p align="center"><b>简体中文</b> · <a href="README.en.md">English</a> · <a href="https://get-ai-team.github.io/paper-lie-detector/">网站</a></p>

**论文测谎仪**是一套开源的 AI agent skill。给它一篇论文，它会查数字、图片、原始数据和参考文献，然后逐条告诉你：这处问题是**手滑**，还是**手滑解释不了**。

查论文问题的工具不少，大多停在“这里有异常”。可是贴错一张图和 P 一张图，后果完全不同。这个项目想把后面这一步也做好：每条异常先当成失误去解释，解释不通才升级，并写明还差什么证据。

由 [Get Run](https://get-apikey.com/) 发起，MIT 许可，欢迎一起改进。

## 看个例子

我们编了[一篇假论文](examples/demo/paper.md)，在里面埋了笔误、标错的单位、正常的共用对照，也埋了真正的造假。论文说下面四张照片来自四只不同的动物：

<p align="center"><img src="examples/demo/fig2.png" alt="示例论文图 2，四个面板的合成荧光照片" width="460"></p>

看出来了吗？D 是 A 左右翻转、再调低对比度得到的。贴错文件，不会顺手把照片翻过来。

| 发现 | 判定 | 为什么 |
| --- | --- | --- |
| 表 1 的均值 5.92，28 只动物的整数评分算不出来 | 🟡 手滑 | 摘要写的是 5.29，t 值也只和 5.29 对得上，是两位数字写反了 |
| 表 2 的 p 值和“SD”对不上 | 🟡 手滑 | 把“SD”当成 SEM 重算，两个 p 都对上了，是标签写错 |
| 图 3A 和图 2A 是同一张照片 | 🟢 正常 | 图注写明了共用对照 |
| p = .041，重算是 .074 | 🟠 说不清 | 单侧检验也算不出 .041，而且错误让结论变成了显著 |
| 图 2D 是图 2A 的镜像 | 🔴 手滑解释不了 | 翻转、调对比度、改标签，至少要动三次手 |
| 两组独立动物，20 行里 18 行恰好差 3.10 | 🔴 手滑解释不了 | 独立测量不会这样 |

完整的[检查报告](examples/demo/report.md)由 agent 在没看过[答案](examples/demo/answers.md)的情况下写成。

## 真实案例

用同一套 skill 重跑两篇已有学校通报、也已撤稿的论文，数据和命令都公开：

- **同济大学 / *Nature***：两个不同的实验，35 个数，个个恰好差 5。
- **南开大学 / *Nature Cancer***：两组独立的测量，8 行里有 7 行小数点后八位完全一样。

[完整过程](examples/cases/china.md)里有官方结论、重跑命令、判定理由，以及哪些结论不能下。结论早已公布，所以这不是盲测。英文版 README 用的是另外两个[美国案例](examples/cases/us.md)。

## 安装

最省事的办法，是把这段话发给你的 agent：

```
帮我安装「论文测谎仪」skill：从 https://github.com/Get-AI-Team/paper-lie-detector 下载 skills 目录里的 6 个文件夹，原样放进你的 skill 目录。如果已有同名的，先问我再覆盖。装好后告诉我怎么用，再问我要查哪篇论文。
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

**Get Run 桌面端**：把本仓库克隆到本地，在“设置 → 导入 → 技能”里选择 `skills` 文件夹，导入后在技能列表中启用。

需要 Python 3.10 以上。查图片和读 Excel 还需要 [uv](https://docs.astral.sh/uv/)，它会自动装依赖；查图片还要用能看图的模型。

## 使用

直接说就行：

- “查一下这篇论文有没有造假：`paper.pdf`”
- “我下周投稿，帮我自查一遍数据和图”
- “图 2D 和图 2A 好像是同一张，这算失误还是造假？”
- “这份参考文献里有没有 AI 编的？”

| skill | 做什么 |
| --- | --- |
| [paper-lie-detector](skills/paper-lie-detector/SKILL.md) | 总入口：安排检查、复核、出报告 |
| [oops-or-fraud](skills/oops-or-fraud/SKILL.md) | 判断一处异常是手滑还是造假 |
| [check-paper-stats](skills/check-paper-stats/SKILL.md) | 均值、SD、百分比、p 值、置信区间能不能同时成立 |
| [check-paper-images](skills/check-paper-images/SKILL.md) | 图片有没有重复使用、翻转、旋转、局部复制 |
| [check-paper-data](skills/check-paper-data/SKILL.md) | 原始数据里有没有复制的痕迹和不自然的关系 |
| [check-paper-refs](skills/check-paper-refs/SKILL.md) | 文献是否存在、DOI 对不对、有没有撤稿 |

## 怎么区分手滑和造假

| 等级 | 意思 |
| --- | --- |
| 🟢 正常 | 有写明的或行业通行的理由 |
| 🟡 手滑 | 一步失误就能解释，而且有别的证据支持 |
| 🟠 说不清 | 两种解释都站得住，写明要什么材料才能分开 |
| 🔴 手滑解释不了 | 试过的失误解释都不成立，且有硬证据 |

判断时看五个方面：要不要动手才能做到、错误是不是总帮到结论、有几处、合不合自然规律、作者怎么回应。完整步骤见 [oops-or-fraud](skills/oops-or-fraud/SKILL.md)，常见情形见[对照表](skills/oops-or-fraud/references/patterns.md)。

## 用之前请知道

- **🔴 不等于“造假”的认定。** 论文里看不出人的动机。是否构成学术不端，要由所在单位、期刊或主管部门调查。
- **没查出问题，不等于论文没问题。** 精心编造的数据可以通过所有这些检查。
- **目前不查**：抄袭和文字重复率、代写、署名争议。Western blot 单个条带的重复，主要靠模型看图，程序帮不上多少。
- **只写现象，不写人。** 公开质疑之前，请回原文核对，并先问作者或期刊。捏造事实举报他人，举报人也要担责。
- **未公开的稿子要保密。** 查文献时会把参考文献的标题、作者和 DOI 发给 Crossref 和 doi.org，脚本不会发送正文。你用的 AI 模型会读到全文，请确认这符合期刊和单位的规定。

## 参与

最想要的是**误报案例**和**各学科的正常惯例**，它们直接决定会不会冤枉人。做法见 [CONTRIBUTING.md](CONTRIBUTING.md)。

检查方法来自前人的公开研究：GRIM（Brown & Heathers）、statcheck（Nuijten 等）、图片重复的分类（Bik 等）、INSPECT-SR，以及 Crossref 收录的 Retraction Watch 撤稿数据。同类开源项目里，[scrutiny](https://cran.r-project.org/package=scrutiny) 的统计检查更全，[PaperConan](https://github.com/zixixr/paperconan) 专攻原始数据，值得一起用。

## 关于 Get Run

[Get Run](https://get-apikey.com/) 提供 macOS、Windows、Linux 桌面 AI 智能体与模型 API，可连接模型、MCP 与 Skills。本项目不依赖 Get Run，任何支持 skill 的 agent 都能用。
