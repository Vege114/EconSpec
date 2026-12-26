# EconSpec

[中文](README.md) · [Download v3.3.3](https://github.com/Vege114/EconSpec/archive/refs/tags/v3.3.3.zip) · [Model library](docs/catalog.md) · [Research pilot in English](docs/trials-en.md)

**I started EconSpec so researchers could ask an economic question and have AI build a general equilibrium model to explore it.** Given the objectives and constraints of households and firms, EconSpec can already derive equilibrium conditions, solve the model and save the assumptions and results so others can reproduce the analysis.

[Blind trial on 25 new problems](docs/evidence/fresh25/README.md) · [Compare EconSpec and direct Python](docs/evidence/fresh25/reader.html) · [100 sessions](docs/evidence/fresh25/sessions.csv) (Chinese)

[Delivery and proof diagnostics](docs/evidence/compact/diagnosis/README.md) · [Paired results](docs/evidence/compact/README.md) · [Offline case viewer](docs/evidence/compact/reader.html) · [Development data](docs/evidence/compact/development.md) · [Worked examples](docs/delivery/modeling.md) · [Evidence checks](docs/delivery/sources.md) · [Paired follow-up design](docs/compact-protocol.md) (Chinese)

## Start with a question

For a comparison across scenarios, run `python3 -m econspec delivery example` to print a working Python program. [Multi-scenario delivery](docs/delivery/README.md) links reported numbers to solver outputs, replays each scenario and keeps independent review separate. The first-turn instructions and sample question are in Chinese.

Run `python3 -m econspec ask "Who gains if the pension contribution rate rises from 10% to 15%?" > draft.json`. Review the rates, timing, financing and welfare measure. Use `python3 -m econspec ask --draft draft.json --confirm --output output/pension` to save a [cohort report](docs/ask.md). The local parser handles a limited set of questions. See also the [task automation experiment](docs/automation.md).

Run `python3 -m econspec claim examples/pension_claim.json` to test a [cohort welfare claim](docs/dynamic-claims.md). The record distinguishes grid observations, outward-rounded bounds and separate [conditional Lean proofs](docs/pension-proof.md). The [New Keynesian example](docs/new-keynesian.md) compares monetary impulse responses under two price reset probabilities.

[Best-response checks](docs/optimality.md) test each agent at each first-order candidate. A [Melitz experiment](docs/melitz.md) tracks exit, entry into exporting and welfare when shipping costs fall.

The [finite-horizon language](docs/dynamic.md) expands decisions on observed histories. Try [aggregate risk](docs/rbc.md), [public investment and debt](docs/fiscal-growth.md) or the separate [Aiyagari solver](docs/aiyagari.md) for household risk.

[Replicate a published Solow worksheet](docs/shaaf.md) from documented inputs and compare it with a separately programmed calculation. [Romer growth](docs/romer.md) separates the original balanced growth equations from a new wage subsidy experiment.

[Fit annual US accounts](docs/estimation.md) and see how two equally good fits can reverse the pension welfare ranking. [Trace carbon revenues](docs/climate.md) from producers to households or [package several experiments](docs/research-package.md) for offline review.

**Who gains when empty return trips are subsidized?** The [festival shuttle study](docs/shuttle.md) uses an engine frozen before the question was written. None of the five planned comparisons reversed sign when demand became more persistent. A separate search found [four reversals among 21 tested values](docs/evidence/v3.0/exploration/signs.svg). The [offline archive](docs/evidence/v3.0/portable.zip) includes the exact v2.6.0 wheel. To start a new study with v3.0, run `econspec study build docs/evidence/v3.0/study.json --output new-study`, then `econspec study verify new-study`. See [portable ZIP delivery](docs/portable-study.md).

**Can a modeling tool improve first-submission reliability?** Two AI systems answered 360 new tasks in 2,160 sessions. On fully specified tasks, direct Python submissions passed 332 of 480 times. The workflows requiring EconSpec v2.6.0 and EconSpec plus independent checks each passed once in 480 attempts. Tool use and replay requirements were major obstacles. The comparison covers entire workflows. Separate AI sessions on one machine performed the masked reviews and replication. See the [working paper](docs/methods-paper.md) ([PDF](docs/evidence/protocol-v2/working-paper.pdf)), [paired results](docs/evidence/protocol-v2/exhibits/paired.csv), [offline viewer](docs/evidence/protocol-v2/reader.html) and [replication archive](docs/evidence/protocol-v2/README.md).

## Try an experiment

**To read a finished report**, unzip the [source archive](https://github.com/Vege114/EconSpec/archive/refs/tags/v3.3.3.zip) and open `docs/evidence/v2.0/knowledge_growth/index.html` in your browser. The two CSV files next to it contain the time series and comparisons. This works offline without Python.

**To change the assumptions**, use Python 3.11 or later. Open a terminal in the folder that contains `pyproject.toml`. On Windows, replace `python3` with `py -3`. The core lab runs from source using the Python standard library.

```sh
python3 -m econspec serve --open --page paths
```

Keep the terminal open. If the browser does not open, follow the local address printed there. Add `--port 0` to pick a free port. Press Ctrl+C in the terminal to stop. The lab, reports and most detailed guides are in Chinese. The library accepts English searches, and the model files and API use English field names.

## Why would investment fall before a subsidy starts?

In the [first model](examples/knowledge_growth.json), households learn at date 0 that the government will reimburse 25% of innovation computing costs in periods 3 through 6. They can change investment today. A lump-sum tax pays for the subsidy each period.

1. Under **研发算力投入** (R&D computing), compare the green line with the dashed orange baseline. Investment at date 0 falls from 0.09705 to 0.09576. Jump to **补贴生效** (start) to see it rise to 0.12922 at date 3.
2. Click **补贴退出** (end) and select **期初知识** (beginning-of-period knowledge). At date 7, knowledge is about 10.54% above baseline. From this point on, both stocks grow by about 1.7055% per period. The proportional gap persists.
3. Select **立即永久** (permanent from date 0) under **情景**. The comparison table reports long-run growth of about 4.1537%. The headline still describes your original policy.

These results depend on perfect foresight, spillovers, patent income, the assumed technology and financing. The parameters illustrate a mechanism. Interpreting the results as a real-world forecast would require calibration and empirical evidence.

## Reproduce the result

Run these from the source folder. Give `--output` a directory that does not exist yet.

```sh
python3 -m econspec paths examples/knowledge_growth.json --output output/knowledge
python3 -m econspec verify-report output/knowledge
python3 -m econspec replay output/knowledge/record.json
```

Expect `reproduced` and four verified files for the report. The last command checks the record alone. Replay establishes agreement with a new calculation. It cannot establish authorship or validate the economic assumptions.

You can also use Python to shorten the policy to two periods, then check the resulting allocation against the original equations.

```python
from econspec import call_tool

model = call_tool("search_library", {"id": "knowledge_growth"})["example"]
model["policy"]["duration"] = 2
solution = call_tool("solve_equilibrium", {"model": model})
path = solution["candidate"]
assert path["tail"]["start"] == 5
audit = call_tool("verify_knowledge_growth", {"model": model, "candidate": path})
assert audit["valid"]
print(path["path"][5]["knowledge"])  # about 1.14474
```

## Pick a question

| Question | Command after `python3 -m econspec` | Where to look |
| --- | --- | --- |
| Does transferring income always raise the same price? | `demo` | [Exchange](docs/model.md). The default price rises from 1 to 29/25. Changing expenditure shares can reverse the sign. |
| How much does a household save when it expects a productivity gain? | `paths examples/ramsey.json` | [Consumption and saving](docs/ramsey.md). Compare date 0 and date 4. |
| Which generation benefits from a pension reform? | `paths examples/generations.json` | [Overlapping generations](docs/olg.md). Separate initial retirees from the first working cohort. |
| Where do welfare and sharing improve together? | `verify-report docs/evidence/v1.1/regions` | [Grid results](docs/regions.md) and [continuous intervals](docs/enclosures.md). The two analyses have different coverage. |
| Who receives a subsidy when capacity binds? | `solve examples/instrument_mix.json` | [Permit rents and taxes](docs/instruments.md), [households](docs/households.md) and [financing](docs/financing.md). |
| How do I write my own objectives and constraints? | `compile examples/economic_system.json` | [Model language](docs/system.md). A first-order candidate needs a separate sufficiency argument. |
| Which replication results differ from the paper? | `reproduce` | [Tables, figures and discrepancies](docs/replication.md) and [independent controls](docs/benchmarks.md). |

Search the 69 library entries by mechanism, paper, solution method or proof coverage. The following commands also work from an installed package without an `examples` folder.

```sh
python3 -m econspec library 'international trade' --category model
python3 -m econspec library --id compute_trade --record > trade.json
python3 -m econspec replay trade.json
```

## Install the command or connect a client

For a reusable local installation on macOS or Linux, run the following in the source folder. On Windows use `py -3 -m venv .venv`, then use `.venv\Scripts\python.exe` and `.venv\Scripts\econspec.exe`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/econspec demo
```

- Install `'.[mcp]'` in place of `.` to get the optional [MCP stdio server](docs/mcp.md). Configure the client to launch the installed `econspec-mcp`. Use `python3 -m econspec tools` to inspect the 65 local tools. The question templates cover specific policy problems. Review the proposed assumptions before solving.
- [Lean 4.24.0](formal/README.md) is optional. A generated proof starts as `unchecked`. A successful kernel check applies only to the stated theorem and assumptions. The [growth proof](docs/growth-proof.md) covers long-run conditions. The numerical transition path has [separate checks](docs/growth-audit.md).
- The [modeling pilot](docs/trials-en.md) compared three methods on six tasks with two submissions per method. All 36 passed. The sample cannot distinguish the methods' error rates.

[Detailed guide](docs/guide.md) · [Evidence formats](docs/records.md) · [Build and test](docs/testing.md) · [Change log](CHANGELOG.md)
