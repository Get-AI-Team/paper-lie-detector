<p align="center"><img src="assets/banner.en.svg" alt="Paper Lie Detector: one name, their open papers checked" width="100%"></p>

<p align="center"><a href="README.md">简体中文</a> · <b>English</b> · <a href="https://get-ai-team.github.io/paper-lie-detector/en/">Website</a></p>

**One name. Their open papers, checked.** Give it a researcher or an institution. It finds their open papers, screens the data, figures and references for signs of misconduct, compares the papers with each other, and builds an HTML report you can browse paper by paper.

<p align="center"><a href="https://get-ai-team.github.io/paper-lie-detector/en/demo/"><img src="site/img/report.en.webp" alt="Overview page of the sample report: a list of papers on the left, the conclusion and counts by level on the right" width="860"></a></p>

<p align="center"><a href="https://get-ai-team.github.io/paper-lie-detector/en/demo/">Open the sample report</a> (the person, institution, papers and data are all fictional)</p>

It checks single papers too. Every anomaly is first tested against ordinary errors. It is marked as suspected fabrication or falsification only when no single error fits and there is hard evidence, and the report says what evidence is still missing.

Started by [Get Run](https://get-apikey.com/). MIT licensed. The skill is written in Chinese; your agent will answer in your language.

## Check a researcher or an institution

Tell your agent:

- "Check the papers of Jane Doe at Example University for misconduct"
- "Screen this institute's papers from the last five years and give me a report"

It then works through these steps:

1. **Confirm the identity.** If several people share the name, it asks you to choose. An ORCID iD works best.
2. **Find the papers.** It searches arXiv, PMC, Europe PMC, ORCID and OpenAlex and downloads open full texts, original figures and data files. The default limit is 60 papers, and you can change it.
3. **Check each paper, then compare them.** One photo relabelled in another paper, or the same run of numbers in two studies, can't be seen by reading one paper at a time.
4. **Review.** The scripts only produce leads. The agent goes back to each paper and removes false alarms. Signs of fabricated or randomly generated data come first.
5. **Build the report.** It is a single HTML file with the overview first and a sidebar that jumps to each paper. It stays on your computer and isn't published anywhere.

Retractions and corrections are quoted from [Retraction Watch](https://gitlab.com/crossref/retraction-watch-data), a download of about 70 MB the first time. It never bypasses paywalls. To run the scripts yourself, see the [full workflow](skills/paper-lie-detector/references/batch.md) (in Chinese).

## A single paper

We made up [a fake paper](examples/demo/paper.md) and planted typos, a mislabelled unit, a legitimate shared control, fabricated data and an altered image. The paper says these four photos come from four different animals:

<p align="center"><img src="examples/demo/fig2.png" alt="Figure 2 of the demo paper: four synthetic fluorescence panels" width="460"></p>

D is A, mirrored and with the contrast lowered. Pasting the wrong file doesn't flip the photo.

| Finding | Level | Why |
| --- | --- | --- |
| Two independent groups differ by exactly 3.10 in 18 of 20 rows | 🔴 Suspected fabrication | Independent measurements don't do that |
| Fig. 2D is a mirror image of Fig. 2A | 🟠 Suspected falsification | Flipped, contrast changed, relabelled: at least three separate steps |
| p = .041, recomputed as .074 | 🟡 Unresolved | A one-sided test doesn't give .041 either, and the error makes the result significant |
| Table 1 mean of 5.92 is impossible for 28 integer scores | 🔵 Honest error | The abstract says 5.29, and the t value only fits 5.29: two digits were swapped |
| Table 2 p values don't match the "SD" | 🔵 Honest error | Treat "SD" as SEM and both p values fit: wrong label |
| Fig. 3A and Fig. 2A are the same photo | 🟢 Accounted for | The legend declares a shared control |

An agent wrote the full [report](examples/demo/report.md) (in Chinese) without seeing the [answer key](examples/demo/answers.md).

## Real cases

We ran this skill on two retracted papers. The data and the commands are public:

- **The *PNAS* honesty study**: miles driven are spread evenly from 0 to 50,000 and then stop dead, and half the starting readings are in a second font with almost no round numbers.
- **"Evil Genius?" in *Psychological Science***: 13 rows break the sort order, all in one group and all in the direction the paper needed.

The [write-up](examples/cases/us.md) gives the official outcome, how to rerun the checks, the reasoning, and what the data can't show. The outcomes were already public, so this isn't a blind test. The Chinese README uses two [cases from China](examples/cases/china.md).

## Install

The easiest way is to send this to your agent:

```
Install the Paper Lie Detector skill for me: download the skills/paper-lie-detector folder from https://github.com/Get-AI-Team/paper-lie-detector and put it, unchanged, in your skills directory. If it already exists, ask me before overwriting. Then tell me how to use it and ask which researcher, institution or paper I want to check. The skill is written in Chinese; always reply to me in English.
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

Requires Python 3.10+. Checking a researcher or institution, image checks and Excel files also need [uv](https://docs.astral.sh/uv/), which installs the dependencies. Image checks need a model that can see images.

## Use

For a researcher or institution, see above. For a single paper, just ask:

- "Check this paper for fabrication: `paper.pdf`"
- "I'm submitting next week. Check my data and figures."
- "Figures 2A and 2D look like the same photo. Error or misconduct?"
- "Are any of these references made up by AI?"

You install one skill, and it decides which checks to run:

| Checks | What it looks for |
| --- | --- |
| [Numbers](skills/paper-lie-detector/references/check-stats.md) | Can the means, SDs, percentages, p values and intervals all be true? |
| [Figures](skills/paper-lie-detector/references/check-images.md) | Reused, flipped, rotated or cloned image regions |
| [Raw data](skills/paper-lie-detector/references/check-data.md) | Signs of random generation, copied blocks and unnatural relationships |
| [References](skills/paper-lie-detector/references/check-refs.md) | Do they exist, match their DOI, and remain unretracted? |

## Levels

| Level | Meaning |
| --- | --- |
| 🔴 Suspected fabrication | The data have features real measurement doesn't produce. They look invented, randomly generated or derived. The highest level, reviewed first |
| 🟠 Suspected falsification | Real material was altered, relabelled or selectively changed, and no single error explains it |
| 🟡 Unresolved | More than one explanation holds. The report says what would separate them |
| 🔵 Honest error | One ordinary error explains it, and independent evidence agrees |
| 🟢 Accounted for | There is a stated reason, or it is normal practice in the field |

## Before you use it

- **"Suspected" is not a finding.** A paper can't show intent. Misconduct is for institutions, journals and regulators to determine.
- **No findings doesn't mean the paper is sound.** Carefully fabricated data can pass every check here, and papers behind a paywall are only checked for retractions.
- **Many people share a name.** The report includes only papers that match the person's identity and lists the rest separately. Confirm it is the right person before you rely on it.
- **Not covered**: plagiarism, ghostwriting, authorship disputes. Reuse of single Western blot bands depends mostly on the model's eyes.
- **It grades papers, not people.** There are no integrity scores and no rankings of researchers or institutions. Go back to the original and ask the authors or the journal before going public.
- **What gets sent out.** Searching for a researcher or institution sends names, institutions and paper IDs to arXiv, NCBI, Europe PMC, ORCID, OpenAlex, ROR and publishers' sites. Reference checks send titles, authors and DOIs to Crossref and doi.org. The scripts never send the text of a paper.
- **Keep unpublished manuscripts confidential.** Your AI model will read all of the text, so check that your journal and institution allow that.

## Contributing

False positives and field-specific conventions are the most useful contributions, because they keep people from being wrongly accused. See [CONTRIBUTING.md](CONTRIBUTING.md).

The methods come from published work: GRIM (Brown & Heathers), statcheck (Nuijten et al.), image duplication categories (Bik et al.), INSPECT-SR, and Retraction Watch data via Crossref. Related projects worth using alongside this one: [scrutiny](https://cran.r-project.org/package=scrutiny) for a fuller set of statistical checks, and [PaperConan](https://github.com/zixixr/paperconan) for source data.

## About Get Run

[Get Run](https://get-apikey.com/) offers an AI desktop agent for macOS, Windows and Linux, plus a model API. This project doesn't depend on Get Run and works with any agent that supports skills.
