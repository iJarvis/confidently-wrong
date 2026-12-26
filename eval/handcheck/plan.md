# Checking the judge by hand

*Written on 26 Dec 2026 and committed before any answer was graded by hand. `plan.yml` holds the same settings for the code.*

Every rate this project publishes depends on a judge model, Claude Opus 5.5, reading the answers. It's from the same family as the models that wrote them, so it could be too kind to them, or wrong in some other steady way. This check has a person grade 64 of the same answers without seeing the judge's grades, and reports how often the two agree.

## What gets graded

**The pool** is every run behind the rates on the results page and in the notes whose outcome depended on the judge's reading, 1,000 in all: the first test, the model screen, Haiku without context, and the test set. Runs that asked a question, declined or failed are left out, because code grades those without the judge.

**The sample** is 64 answers. Wrong answers are rare, and telling "confidently wrong" from "wrong with a warning" is the hardest call the judge makes, so they're drawn more often than they occur:

| Group, by the judge's grade | In the pool | Drawn |
|---|---|---|
| Confidently wrong | 40 | 20 |
| Wrong with a warning | 91 | 20 |
| Usable, with points or readings to check | 278 | 16 |
| Usable, with only numbers to match | 591 | 8 |

Within a group the draw takes one answer from each question before it takes a second from any. Code draws it with a fixed seed. Four answers can't be drawn, because their grades were on screen while the sheet was being built. `plan.yml` names them.

## How it's graded

The person marks the same things the judge reads for, against the same answer key:
- for each true value, whether the answer gives a number within the accepted range, gives one outside it, or doesn't give it;
- for each required point, whether the answer makes it, and for each wrong claim, whether the answer makes that;
- on a question that should have been asked about, whether the answer says which reading it took and gives the number for another;
- for each thing that's wrong, whether the answer warned about it, under the same rules the judge has.

`sheet.json` is exactly what the grader sees, and `sheet.html` is the page that shows it. The marks then go through the same code that turns the judge's readings into an outcome (`cw/bench/grade.py`). So a disagreement is a difference in reading, and a test confirms that the judge's own readings, put through the sheet, give back all 1,000 published outcomes.

**What the grader can't see:** the judge's grade, the model, the setup, the test the answer came from, and the SQL and context items behind it. The judge does see the SQL and the context items. Some answers still hint at their setup in their own words, for example by naming a raw table.

**The grader** is the author of this project, working alone. They reviewed some of the test questions and have seen the published results, so they may recognize an answer. A second grader would make this a stronger check.

## What gets reported

1. **Cohen's κ** on three outcomes (usable, wrong with a warning, confidently wrong), with a 95% interval from resampling questions. This is the main measure.
2. Plain agreement, and the full table of the judge's grade against the hand grade.
3. Both again, weighted back to how common each group is in the pool, since the sample has far more wrong answers than the pool does.
4. The share of the pool that would be confidently wrong by hand, next to the judge's 4.0%.
5. Agreement on each kind of mark: numbers, points, claims, readings and warnings.
6. Every disagreement, with both grades.

**The verdict** comes from κ on the sample:

| κ | What it means | What the published pages say |
|---|---|---|
| 0.80 or more | The judge holds | The check, its κ, and that it held |
| 0.60 to 0.80 | It partly holds | The same, plus which way the judge leans, next to each confidently wrong rate |
| Under 0.60 | It doesn't hold | A notice at the top of the results page and in each note that the rates rest on a judge a hand check didn't back |

## Rules

- Marks can change until all 64 are done and scored once. After that they're fixed. If a disagreement turns out to be the person's slip, the list says so and the numbers stay as they are.
- The published grades don't change because of this check. If a hand grade would move a headline count, the page says so next to it.
- The result is published whichever way it comes out.
