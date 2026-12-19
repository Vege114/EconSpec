# Can Formal Economic Specifications Improve the Reliability of AI-Assisted Economic Modeling?

**A paired pilot with six problems and two submissions per method**

[Protocol fixed with the engine](https://github.com/Vege114/EconSpec/blob/v1.3.0/docs/experiment-protocol.md) · [Questions](evidence/v1.4/public/questions.md) · [Submissions and audit trail](evidence/v1.4/) · [Independent reference code](../econspec/controls/holdout.py) · [Machine-readable results](evidence/v1.4/trials.json)

## Abstract

We compared direct Python implementation (A), a fixed declarative modeling toolkit (B), and the same toolkit with independent checks and Lean certificates where supported (C). Each of six fresh AI sessions solved the same six problems. Each method produced two complete first submissions. All 36 problem submissions met the numerical and economic criteria. All 72 binary judgments agreed with a key prepared before distribution. No method accepted a false claim. This ceiling leaves the relative error rates unidentified. The additional checkers in C provided inspectable evidence about some equilibrium conditions and required more time to run. In a separate check of a published numerical example, nine of twelve displayed cells agreed to the printed precision. Three totals agreed with sums of rounded components.

## Design

We first fixed [EconSpec v1.3.0](https://github.com/Vege114/EconSpec/tree/v1.3.0). We then selected new problem instances and prepared an independent answer key with three required economic features per problem. The [local manifest](evidence/v1.4/sealed/freeze.json) links the engine revision, brief, answers and reference code. It is a consistency check, without independent time attestation. A later release corrected comparison of near-zero cross-platform residuals in an unrelated trade record. All original submissions and timed runs used the frozen engine.

Each session received the same economic questions, output fields, its assigned directory and method constraints. No answers, author names, other submissions or grading feedback were supplied. Instructions limited file access, without operating-system isolation. Participants could self-test before handing in their first deliverable. “First submission” measures that deliverable. It does not measure the first private draft or the number of self-corrections. All sessions used the same AI system. Separate sessions may produce similar programs. We cannot rule out exposure to the papers during training.

A used only the Python standard library. B and C could read the frozen examples and public interface documentation, declare models programmatically and extract outputs. Engine changes and replacement solvers were excluded. B retained the built-in numerical or exact checks. C also tested economic conditions independently and ran Lean for the eligible exchange and production instances. A independently implemented checks as part of both submissions.

A problem passed if its submitted program ran again, each required numerical value matched the reference at absolute tolerance $10^{-9}$ or relative tolerance $10^{-8}$, and all three economic requirements were reflected in the implementation. [Review notes](../econspec/trial_data.json) identify source locations. The reviewer knew the method. For each problem the evaluator scored acceptance of a true and a false claim separately, with abstentions recorded explicitly. There were no evaluator edits, discarded submissions or replacement sessions. A separate control set perturbed one value per problem, accepted every false claim or withheld all answers. The scorer flagged all these changes.

## Tasks

| Problem | Economic distinction | Origin of the inputs |
| --- | --- | --- |
| E | A transfer changes endowments before trade. Two price normalizations describe the same allocation. | New endowments and shares, with normalization as in [Murphy (1995)](https://www.economicsnetwork.ac.uk/cheer/ch9_3/ch9_3p11.htm) |
| P | With a square-root technology the wage can rise while aggregate consumption falls. | New technology and labor pairs in a [single-owner production template](production-lean.md) |
| Q | Unilateral and joint quantity choices internalize different price effects. | Published cost and demand functions, [Miller and Pazgal (2002), Table 1](https://nmiller.web.illinois.edu/documents/research/relativeperformance.pdf#page=9) |
| S | A physical minimum costs its quantity times the endogenous price. | New exchange application of the expenditure system in [Hummels and Lee, Appendix A](https://back.nber.org/appendix/w23338/Appendix7.pdf#page=1) |
| V | Reimbursed fees and labor requirements have different resource consequences. | New policy comparison with [Dixit and Stiglitz (1977)](https://matthewturner.org/ec2410/readings/Dixit_Stiglitz_AER_1977.pdf#page=4) preferences and pricing |
| G | A transfer can change the set of voluntary contributors. | New application of the neutrality question in [Bergstrom, Blume and Varian (1986)](https://econweb.ucsd.edu/~jandreoni/PhilanthropyAndFundraising/Volume%201/7%20Bergstrom%20Blume%20Varian%201986.pdf#page=3) |

Only Q compares reported paper cells. In G, gifts satisfy $g_i=\max(0,w_i-G/a_i)$ with $G=1+\sum_i g_i$. Total provision is 6.4 both initially and after a transfer of two. A transfer of five removes the initial donor from the contributing set and raises provision to eight.

## Results

Each row below reports two complete submissions. Each session performed all six tasks. Outcomes from different sessions and problems have shared sources of variation. We report descriptive counts only.

| Method | First pass | Numeric fields | Omitted assumptions | False claims accepted | True claims accepted | Abstentions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 12/12 | 138/138 | 0/36 | 0/12 | 12/12 | 0 |
| B | 12/12 | 138/138 | 0/36 | 0/12 | 12/12 | 0 |
| C | 12/12 | 138/138 | 0/36 | 0/12 | 12/12 | 0 |

Each method passed all four certificate-eligible problem submissions and all eight others. Only C ran the kernel, with one exchange and two production instances per session. Those checks cover the bound instances of two theorem families. They do not certify the generic nonlinear solver, other problems or judgments about papers.

### Comparison with the printed table

For Q the two best-response equations have diagonal coefficients 4 and $11/5$, off-diagonal coefficient 1 and right-hand sides 1. Joint profit maximization doubles the off-diagonal coefficient. The two quantity pairs are $(2/13,5/13)$ and $(1/24,5/12)$. The archived comparisons use the five displayed decimal places, with half a unit in the final place as tolerance.

Nine cells pass. The three exceptions are Cournot aggregate quantity ($7/13$ compared with 0.53847), collusive aggregate quantity ($11/24$ compared with 0.45834), and collusive total profit ($11/48$ compared with 0.22916). In each case the printed total agrees with summing the two displayed components. This observation is compatible with intermediate rounding and does not establish the authors' calculation sequence.

### Reproduction costs

We ran each of six programs three times, starting a fresh interpreter for each run and rotating the start of the order after each pass. On arm64 macOS with Python 3.11.15 and Lean 4.24.0, the median wall time across six observations per method for the entire set of problems was 0.0176 s for A, 0.1254 s for B and 4.2473 s for C. The last includes three Lean checks per run. Aggregate program sizes were 21,654, 26,834 and 32,300 bytes respectively. C used an additional 21,488 bytes of separate inputs and archived 163,170 bytes of certificates. Inlined declarations count as program bytes. These measurements exclude AI generation, study design, tooling development, grading and reader time.

## Reproduce

From a trusted source tree, run

```sh
python3 -m econspec trials --questions
python3 -m econspec trials --submission docs/evidence/v1.4/submissions/A1/submission.json
python3 -m econspec replay docs/evidence/v1.4/trials.json
```

The first command prints the brief. The second scores only numbers and judgments. The third recomputes answers and scores using the archived data and assessments, without executing submitted programs. To repeat the original programs and kernel checks, install Lean 4.24.0 and use a full Git clone.

```sh
archive=$(mktemp -d)
git archive v1.3.0 econspec formal examples | tar -x -C "$archive"
python3 tools/check_trials.py --engine "$archive" --three
```

## Interpretation

The pilot shows that all three methods can produce auditable solutions to these small problems. It offers no evidence that one method reduces errors relative to another. The extra evidence in C is narrower than the full assignment. Future studies need harder unpublished tasks, more systems, independent blinded semantic reviewers, randomized assignment and sufficient variation in outcomes. These six released problems can now serve as regression cases.
