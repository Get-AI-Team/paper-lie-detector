<p align="center"><img src="assets/banner.en.svg" alt="Paper Lie Detector: one skill to check for research misconduct" width="100%"></p>

<p align="center"><a href="README.md">简体中文</a> · <b>English</b> · <a href="https://get-ai-team.github.io/paper-lie-detector/en/">Website</a></p>

**One skill to check for research misconduct.** Give it a paper and it checks the numbers, figures, raw data and references, then tells you for each problem whether it looks like an **honest slip** or something **a slip can't explain**.

Plenty of tools stop at "this looks odd". But pasting the wrong image and doctoring an image are very different things. Here, every anomaly is first treated as a mistake. It is escalated only when no ordinary mistake fits, and the report says what evidence would settle it.

Started by [Get Run](https://get-apikey.com/). MIT licensed. The skill is written in Chinese; your agent will answer in your language.

## An example

We made up [a fake paper](examples/demo/paper.md) and planted typos, a mislabelled unit, a legitimate shared control, and real fabrication. The paper says these four photos come from four different animals:

<p align="center"><img src="examples/demo/fig2.png" alt="Figure 2 of the demo paper: four synthetic fluorescence panels" width="460"></p>

D is A, mirrored and with the contrast lowered. Pasting the wrong file doesn't flip the photo.

| Finding | Verdict | Why |
| --- | --- | --- |
| Table 1 mean of 5.92 is impossible for 28 integer scores | 🟡 Slip | The abstract says 5.29, and the t value only fits 5.29: two digits were swapped |
| Table 2 p values don't match the "SD" | 🟡 Slip | Treat "SD" as SEM and both p values fit: wrong label |
| Fig. 3A and Fig. 2A are the same photo | 🟢 Fine | The legend declares a shared control |
| p = .041, recomputed as .074 | 🟠 Unclear | A one-sided test doesn't give .041 either, and the error makes the result significant |
| Fig. 2D is a mirror image of Fig. 2A | 🔴 Not a slip | Flipped, contrast changed, relabelled: at least three deliberate steps |
| Two independent groups differ by exactly 3.10 in 18 of 20 rows | 🔴 Not a slip | Independent measurements don't do that |

An agent wrote the full [report](examples/demo/report.md) (in Chinese) without seeing the [answer key](examples/demo/answers.md).

## Real cases

We ran this skill on two retracted papers. The data and the commands are public:

- **The *PNAS* honesty study**: miles driven are spread evenly from 0 to 50,000 and then stop dead, and half the starting readings are in a second font with almost no round numbers.
- **"Evil Genius?" in *Psychological Science***: 13 rows break the sort order, all in one group and all in the direction the paper needed.

The [write-up](examples/cases/us.md) gives the official outcome, how to rerun the checks, the reasoning, and what the data can't show. The outcomes were already public, so this isn't a blind test. The Chinese README uses two [cases from China](examples/cases/china.md).

## Install

The easiest way is to send this to your agent:

```
Install the Paper Lie Detector skill for me: download the skills/paper-lie-detector folder from https://github.com/Get-AI-Team/paper-lie-detector and put it, unchanged, in your skills directory. If it already exists, ask me before overwriting. Then tell me how to use it and ask which paper I want to check. The skill is written in Chinese; always reply to me in English.
```

Or install them yourself:

**Claude Code**

```
/plugin marketplace add Get-AI-Team/paper-lie-detector
/plugin install paper-lie-detector@get-run
```

**Codex, Cursor and other agents**

```bash
npx skills add Get-AI-Team/paper-lie-detector
```

**Get Run desktop**: clone this repository, open Settings → Import → Skills, choose the `skills` folder, then enable "paper-lie-detector".

Requires Python 3.10+. Image checks and Excel files also need [uv](https://docs.astral.sh/uv/), which installs the dependencies. Image checks need a model that can see images.

## Use

Just ask:

- "Check this paper for fabrication: `paper.pdf`"
- "I'm submitting next week. Check my data and figures."
- "Figures 2A and 2D look like the same photo. Mistake or fraud?"
- "Are any of these references made up by AI?"

You install one skill, and it decides which checks to run:

| Checks | What it looks for |
| --- | --- |
| [Numbers](skills/paper-lie-detector/references/check-stats.md) | Can the means, SDs, percentages, p values and intervals all be true? |
| [Figures](skills/paper-lie-detector/references/check-images.md) | Reused, flipped, rotated or cloned image regions |
| [Raw data](skills/paper-lie-detector/references/check-data.md) | Copied blocks and unnatural relationships |
| [References](skills/paper-lie-detector/references/check-refs.md) | Do they exist, match their DOI, and remain unretracted? |

## Before you use it

- **🔴 is not a finding of fraud.** A paper can't show intent. Misconduct is for institutions, journals and regulators to determine.
- **No findings doesn't mean the paper is sound.** Carefully fabricated data can pass every check here.
- **Not covered**: plagiarism, ghostwriting, authorship disputes. Reuse of single Western blot bands depends mostly on the model's eyes.
- **Describe the figure, not the person.** Go back to the original and ask the authors or the journal before going public.
- **Keep unpublished manuscripts confidential.** Reference checks send titles, authors and DOIs to Crossref and doi.org. The scripts never send the text, but your AI model will read all of it, so check that your journal and institution allow that.

## Contributing

False positives and field-specific conventions are the most useful contributions, because they keep people from being wrongly accused. See [CONTRIBUTING.md](CONTRIBUTING.md).

The methods come from published work: GRIM (Brown & Heathers), statcheck (Nuijten et al.), image duplication categories (Bik et al.), INSPECT-SR, and Retraction Watch data via Crossref. Related projects worth using alongside this one: [scrutiny](https://cran.r-project.org/package=scrutiny) for a fuller set of statistical checks, and [PaperConan](https://github.com/zixixr/paperconan) for source data.

## About Get Run

[Get Run](https://get-apikey.com/) offers an AI desktop agent for macOS, Windows and Linux, plus a model API. This project doesn't depend on Get Run and works with any agent that supports skills.
