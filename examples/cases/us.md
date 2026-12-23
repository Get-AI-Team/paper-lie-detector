# US cases

Both papers were retracted, and the data behind them are public.

Before you read on:

- The outcomes were already known, so **this is not a blind test**.
- 🔴 suspected fabrication and 🟠 suspected falsification are this tool's levels. They describe the data and are not a finding of misconduct. Where one exists, it was made by the institution, and we link to it.
- Data Colada found these problems first. We checked whether this skill finds them too.
- We describe data, not people.

Run the commands from the root of this repository. You need [uv](https://docs.astral.sh/uv/). The script prints its messages in Chinese; your agent will explain them in your language.

## Case 1

### A study of honesty, with mileage no real drivers would produce

**Paper**: [Signing at the beginning makes ethics salient and decreases dishonest self-reports in comparison to signing at the end](https://doi.org/10.1073/pnas.1209746109), *PNAS*, 2012. This case is about Study 3, a field experiment with 13,488 customers of a car insurer.

**Outcome**

- [The editors retracted the paper in September 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8463784/), noting that [Data Colada](https://datacolada.org/98) had "provided evidence to question the validity of the data in the article".
- [The authors all agreed the data appeared to be fraudulent](https://retractionwatch.com/2021/09/14/highly-criticized-paper-on-dishonesty-retracted/) and asked for a retraction. Four of the five said they played no part in collecting the data. The fifth, who dealt with the insurer, [said they did not fabricate it](https://thecrimson.com/article/2021/9/1/hbs-research-submitted-for-retraction).
- Who fabricated the data has not been publicly established.

**Run it**

```bash
curl -L https://osf.io/download/wph5v/ -o /tmp/driving.xls
uv run --with xlrd skills/paper-lie-detector/scripts/check_data.py /tmp/driving.xls
uv run --with xlrd examples/cases/mileage.py /tmp/driving.xls
```

**What it found**

The first command reports three things that matter here:

- `uniform_random`: miles driven, the difference between the two readings, can't be told apart from uniform random numbers (n = 13,488, from 8 to 49,997, Kolmogorov–Smirnov p = .82).
- `mixed_font`: the starting readings for the first car are in two fonts, 6,744 cells in Cambria and 6,744 in Calibri.
- `round_numbers`: 14.4% of the starting readings are multiples of 100. In the later readings it is 1.1%, about what chance gives.

It also flags uneven last digits, which is the same rounding seen another way, and repeats between the first car and the all-cars total. Those repeats are normal: many customers have only one car.

The second command shows the distribution in detail:

- **Miles driven are flat.** Each 5,000-mile bin from 0 to 50,000 holds between 1,298 and 1,400 customers.
- **They stop at 50,000.** The highest value is 49,997.
- **Only one font has round numbers.** 1,275 of the Calibri readings are multiples of 1,000, against 5 in Cambria.

**Level: 🔴 suspected fabrication**

- **The conflict**: the paper presents these as odometer readings reported by customers.
- **Errors we tested**
  - Two files were merged, which explains the fonts. That doesn't explain why customers in one file round their numbers and those in the other don't.
  - Extreme values were trimmed. That explains the cutoff but not the flat shape below it.
  - The readings cover different lengths of time. That spreads the values out, but it doesn't make 500 miles as common as 40,000.
- **Not ruled out**: the file was damaged or partly simulated before the authors received it.
- **What would settle it**: the insurer's original records.

## Case 2

### Thirteen rows out of order, all pointing the same way

**Paper**: [Evil Genius? How Dishonesty Can Lead to Greater Creativity](https://doi.org/10.1177/0956797614520714), *Psychological Science*, 2014. This case is about Study 4.

**Outcome**

- [Retracted in July 2023](https://doi.org/10.1177/09567976231187595). The journal's site blocks automated access, so we could not read the notice itself.
- A Harvard Business School committee [found one of the authors responsible for research misconduct](https://www.thecrimson.com/article/2024/3/15/gino-harvard-investigation-report). Harvard [revoked the author's tenure in 2025](https://www.nbcnews.com/news/us-news/harvard-revokes-tenure-professor-famous-ethics-studies-first-time-80-y-rcna209108).
- The author denies the allegations and sued. A judge dismissed the defamation claims and let claims about breach of contract proceed.

**Run it**

```bash
curl -L "https://datacolada.org/appendix/111/data%20DAC%20Study_4%20PS.sav.csv" -o /tmp/study4.csv
python3 skills/paper-lie-detector/scripts/check_data.py /tmp/study4.csv
```

**What it found**

`sort_break`: the file is sorted by whether people cheated, then by how many uses for a newspaper they came up with. Of 178 rows, 165 are in order and at least 13 are not.

- All 13 are among the 43 cheaters. The other 135 rows are perfectly sorted. If misplaced rows were spread at random, the chance of this would be about 1 in 100 million.
- All 13 scores are higher than their position allows, which helps the paper's claim. If errors were equally likely to go up or down, the chance of that would be about 1 in 8,000.
- Cheaters average 8.33 uses and the others 6.52 (p < .0001). Without the 13 rows, cheaters average 7.57 (p = .031).

The script also reports `repeated_run` between `timeUses_1` and `timeUses_2`. That is harmless: they look like the times of the first and last click on a page, which are the same for anyone who clicked once.

**Level: 🟠 suspected falsification**

- **The conflict**: the paper treats these as the scores participants earned.
- **Errors we tested**
  - Rows added later would sit at the end of the group, not throughout it.
  - A second sort key would also disturb the 135 rows in the other group.
  - Honest corrections made after sorting would go both ways and appear in both groups.
- **Not ruled out**: a one-sided batch of corrections that was never documented.
- **What would settle it**: the original survey export. [Data Colada's analysis](https://datacolada.org/111) goes further and estimates what the 13 values were before.

**What this can't show**: who changed the file, or why.
