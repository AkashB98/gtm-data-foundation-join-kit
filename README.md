# gtm-data-foundation-join-kit

**A GTM source-of-truth model is a join, and joins lie in three predictable ways. This kit builds the join from synthetic CRM, product-usage, and billing tables, plants each failure, prices it in the KPI it bends — and shows a join contract that refuses to publish the model when the join fans out.**

Every GTM / RevOps / analytics-engineering team eventually owns the same model: CRM accounts in the middle, product usage on one side, billing on the other, joined into the one table every dashboard reads. The model rarely breaks loudly. The same account shows up under a variant key and its usage silently drops out of the join. Usage arrives at user grain instead of account grain and the join fans out, counting pipeline once per usage row. Billing lands in euros and pounds and gets summed as if it were dollars. Each failure bends exactly one headline KPI, in one direction. This kit makes the bending visible, class by class — and gates publication on it.

> **Synthetic data only.** Every account, amount, and number is fabricated by a seeded generator. No real company, CRM, or customer data is used anywhere.

Stdlib-only Python. Zero network, zero API keys, zero dependencies. Deterministic: seed 42 everywhere, integer dollars (no floats in stored amounts), fixed integer FX ratios, and a byte-stable eval report.

## What this proves about the author

- **GTM data foundations** — the CRM + usage + billing source-of-truth model modelled the way analytics engineers and RevOps teams actually argue about it: canonical keys, declared grain, one currency, and a publish gate.
- **Join engineering** — defect classes defined operationally at the join (keys, grain, currency), detectors that recover every planted defect exactly, and cleaning — key normalization, pre-aggregation, FX conversion — that provably restores the truth.
- **KPI impact framing** — each defect is priced in the one KPI leadership reads from it: active accounts, pipeline coverage, or an NRR proxy, with direction and magnitude.
- **Contract thinking** — a join contract with explicit fan-out and orphan-rate thresholds that BLOCKS publication instead of letting a bent model ship to dashboards.

## The three sources and the clean model

| Source | Grain | Key | Carries |
|---|---|---|---|
| CRM | 1 row / account | `account_id` (canonical) | pipeline USD, baseline ARR USD, segment |
| Product usage | 1 row / account | `account_key` | active users, sessions |
| Billing | 1 row / account | `account_key` | amount + its currency |

The seeded generator (seed 42) creates **120 accounts**. Clean truth: **pipeline coverage 0.8276** ($4,138,000 pipeline against a $5,000,000 quota), **107 active accounts** (≥ 5 active users), **NRR proxy 1.028529** ($2,299,380 billing over baseline ARR).

The naive join is the one a trusting dashboard applies: exact-key LEFT JOIN, one joined row per usage match. The KPI formulas (in `metrics.py`) are deliberately the standard ones — pipeline summed over *joined rows*, active accounts as a *distinct* count, the NRR proxy from *distinct-account* billing sums — which is exactly why each defect class bends one KPI and not the others.

## The headline: fan-out inflates pipeline coverage by 33.30% — and the contract blocks it

Each class is injected alone; the table reads its KPI WITH the defect vs after this kit's cleaning (which restores the clean value exactly, in every row):

| Defect class | KPI | WITH | CLEANED | Distortion |
|---|---|---|---|---|
| key-mismatch | active accounts | 97 | 107 | **−10 accounts (−9.35%)** |
| grain-fan-out | pipeline coverage | 1.1032 | 0.8276 | **+0.2756 (+33.30%)** |
| currency-skew | NRR proxy | 1.013057 | 1.028529 | **−0.015472 (−1.50%)** |
| **all three combined** | pipeline coverage | 1.1032 | 0.8276 | **+0.2756 (+33.30%)** |

- **Grain fan-out** (12 accounts, 24 extra usage rows): the largest-pipeline accounts get duplicated usage rows, so the join produces 144 rows instead of 120 and the row-level pipeline sum counts those accounts three times. Coverage reads 1.1032 against a true 0.8276 — a team reading that dashboard believes quota is covered when it is not. This is the dangerous direction: it flatters.
- **Key mismatch** (10 usage rows): active accounts are re-keyed with variant keys (lower-cased, trailing space). The exact-key join misses them, so 10 genuinely active accounts vanish from the active count. Pipeline and billing are untouched — the damage is exactly the accounts a growth team would go looking for.
- **Currency skew** (10 billing rows): billing is re-denominated into EUR / GBP, whose stored amounts are numerically smaller than the USD value. Summed as USD, billing reads low and the NRR proxy sags by 1.50% — expansion looks weaker than it is.

Combined, the three classes plant **32 defects** and pull pipeline coverage from 0.8276 to 1.1032 while active accounts drop to 97 and the NRR proxy drops to 1.010718. The detector finds all 32, and cleaning restores every KPI exactly.

## The join contract: the publish gate

Detection alone does not stop a bent model from shipping; the contract does. `check_contract` computes two rates over the sources and **refuses to publish** (`publishable: false`, CLI exit 1) when either exceeds its threshold:

- **fan-out rate** = extra usage rows beyond one per account / total usage rows — threshold **0.02**. The combined dirty sources sit at **0.166667** and are **BLOCKED**; the clean control sits at 0.0 and publishes.
- **orphan rate** = usage + billing rows whose normalized key matches no CRM account / total source rows — threshold **0.02**. The orphan rate lives *only* here, as a contract threshold; it is not a headline defect class.

Cleaning (normalize keys → pre-aggregate usage to account grain → convert billing to USD) brings both rates to zero, and the cleaned model publishes with the true KPIs.

## The three defect classes (and only these)

1. **key-mismatch** — a usage or billing key that is not the canonical CRM id but normalizes to one (trim + upper-case). Repair: normalize the key.
2. **grain-fan-out** — more than one usage row for the same account in an account-grain table. Repair: pre-aggregate usage to account grain *before* the join.
3. **currency-skew** — a billing amount denominated in a non-USD currency that would be summed as USD. Repair: convert with the fixed FX table (EUR × 6/5, GBP × 5/4 — integer-exact on this kit's amounts).

**Deliberately NOT in scope:** late-arriving usage and timestamp skew — a separate, already-shipped kit in this portfolio owns time-based defects; this kit's scope is the three join classes above, stated plainly rather than padded. Orphan rows are handled only as the contract threshold described above.

## Quickstart

```bash
python3 demo.py                      # clean publishes -> defects -> BLOCKED -> cleaned -> restored (exit 0)
python3 cli.py table                 # the KPI impact table above
python3 cli.py table --format json   # same, machine-readable
python3 cli.py findings              # finding counts on the combined dirty sources
python3 cli.py metrics               # clean-source headline KPIs
python3 cli.py check                 # join contract on clean sources (exit 0, publishable)
python3 cli.py check --dirty         # join contract on dirty sources (exit 1, BLOCKED)
python3 run_evals.py                 # 8/8 golden evals -> eval_report.json
python3 run_tests.py                 # 11 tests (or: python3 -m unittest discover -s tests -v)
```

## Evals

`python3 run_evals.py` → **8/8 golden evals**, report at `eval_report.json` (md5 `06b89bcbad726effd23d7a2e3fac038c`, byte-identical across repeated runs):

- **E1** determinism — the clean sources are identical across generations
- **E2** exact planted recovery per class — detector findings equal the planting record, class by class
- **E3** cleaning restores the clean KPIs exactly, per class
- **E4** distortion direction per class — mismatch drops active accounts, fan-out *inflates* pipeline coverage (+33.30%), skew drops the NRR proxy
- **E5** combined sources — all 32 findings recovered by class, KPIs restored
- **E6** scope guard — the defect-class list is exactly the three classes
- **E7** join contract — clean publishes, fan-out blocks, an over-threshold orphan rate blocks, cleaned sources publish again
- **E8** hand-checked KPIs — a 3-account fixture computed by hand matches the code

## Architecture

| Module | Job |
|---|---|
| `gtm_join_kit/model.py` | The three source tables, the joined row, FX table, quota, contract thresholds, the three-class list |
| `gtm_join_kit/generator.py` | Seeded clean sources + one injector per defect class, each returning its planting record |
| `gtm_join_kit/detect.py` | The three detectors, `clean_sources` (normalize / pre-aggregate / convert), and `check_contract` (the publish gate) |
| `gtm_join_kit/metrics.py` | The naive exact-key join, the three KPI formulas, and the WITH-vs-CLEANED impact table |
| `gtm_join_kit/cli.py` / `cli.py` | `table` / `findings` / `metrics` / `check` commands |
| `demo.py` | One-command proof: clean publishes, dirty is BLOCKED, cleaned restores and publishes |
| `run_evals.py` | The 8 golden evals and the byte-stable report |

## Honest limits

- **One join shape.** Real GTM models join more sources, at mixed grains, with slowly changing dimensions and merged accounts. The detectors are written for this CRM + usage + billing shape; porting them means re-deciding canonical keys and grain per source.
- **The FX table is fixed and the amounts are cooperative.** Real currency handling needs dated rates and rounding policy; here rates are fixed integer ratios and amounts are chosen divisible, so conversion is exact — the kit says so rather than pretending FX is trivial.
- **Fan-out repair assumes duplicated rows are copies.** Pre-aggregation dedupes to one usage row per account, which is right for the duplicated-row pattern planted here. A real user-grain usage table needs a genuine rollup (sums / distinct counts), not a dedupe — the contract's fan-out gate is what forces that conversation before publication.
- **Magnitudes are properties of the seeded targets.** Fan-out was aimed at the largest-pipeline accounts precisely so the inflation is large; a real model's distortion depends on which accounts fan out.

## POC framing

As a proof of concept for a GTM / RevOps / analytics team, this maps directly onto a real engagement: point the three detectors and the join contract at the team's own CRM, usage, and billing extracts, produce the WITH-vs-CLEANED table for their KPIs, and put the contract in front of publication — the first conversation is no longer "can we trust the dashboard?" but "coverage is overstated by a third, here is the class causing it, and the gate that stops it shipping again." The synthetic sources stand in for the extracts so the method can be evaluated end-to-end without touching a real CRM.

## License

MIT — see `LICENSE`.
