# Pull request comments

perfgate can publish its verdict as one sticky pull request comment that is
updated on every new commit. Measuring and commenting are separate workflows,
because the measuring job executes untrusted pull request code.

## Why two workflows

| | Stage 1: `pull_request` | Stage 2: `workflow_run` |
|---|---|---|
| Runs | base and PR builds, perfgate measurement | comment renderer only |
| Code source | pull request merge commit | default branch |
| Token | read-only `contents: read` | `pull-requests: write`, `actions: read` |
| Secrets | none (none for forks at all) | only the job token |
| Output | artifact `perfgate-<attempt>` with JSON/Markdown | one comment |

A single `pull_request_target` workflow that builds the PR would hand a write token
to PR code; that pattern is avoided deliberately. Stage 2 never checks out or
executes PR code and treats the downloaded artifact as untrusted input:

- the pull request number is taken from the `workflow_run` event (same-repository
  PRs) or found by head owner/branch (fork PRs), and must still point at the
  measured `head_sha`; a stale run never overwrites a newer result;
- `comparison.json` is validated against the expected shape, numbers must be
  finite, and internally inconsistent verdicts are rejected and shown as invalid;
- all text from the artifact (page names, issues) is escaped: no HTML, links,
  table breaks or `@mentions`; symbolic links and files over 1 MB are ignored;
- the explanatory text and the policy summary come from the trusted renderer,
  not from the artifact's `comparison.md`;
- the comment is found by a hidden marker *and* the bot author, so a user cannot
  plant a comment that the workflow would then overwrite.

The verdict is computed by code that the pull request can modify (stage 1 runs
the PR's workflow file). The comment is therefore advisory. A pull request author
with write access to the workflow can fake a quiet result; enforce merges with
branch protection on the measuring job and review workflow changes.

## Setting it up in another repository

1. Copy [examples/github/perfgate-measure.yml](../examples/github/perfgate-measure.yml)
   to `.github/workflows/perfgate.yml`. Adapt the build/start step: both versions
   must be built and served on two ports before the perfgate step. The example is
   pinned to the v0.1.0 release commit; pin later releases by full commit SHA too.
2. Copy [examples/github/perfgate-comment.yml](../examples/github/perfgate-comment.yml)
   to `.github/workflows/perfgate-comment.yml`. `workflows:` must match the
   measuring workflow's `name:`.
3. Merge both to the default branch. GitHub only starts `workflow_run` workflows
   from the default branch, so the first comment appears on pull requests opened
   or updated after the merge.
4. Optionally mark the `measure` job as a required status check. It exits 1 on a
   detected regression and 2 on invalid measurements (see [user guide](user-guide.md)).

Several measurements (pages, matrix jobs) in one run are combined into one
comment when their artifact names match `perfgate*-<attempt>` (the root action
uploads `<artifact-name>-<attempt>`). For separate comments per workflow, set a
different `comment-key` in each comment workflow.

Inputs of `SlavaDoroshenko/perfgate/comment`:

| Input | Default | Meaning |
|---|---|---|
| `github-token` | job token | needs `pull-requests: write` and `actions: read` |
| `artifact-pattern` | `perfgate*-<attempt>` | artifacts to download from the measuring run |
| `comment-key` | `default` | distinguishes several sticky comments |
| `dry-run` | `false` | render to the job summary without posting |

Output `status` is `regression`, `no_regression_detected` or `inconclusive`; it
is empty when commenting was skipped. Stage 2 succeeds regardless of the verdict.

## Comment contents

- headline verdict over all comparisons: any regression → "Performance regression
  detected"; otherwise any invalid or missing report → "Inconclusive"; otherwise
  "No regression detected";
- measured commit, link to the measuring run and per-report artifact links;
- per metric: base and PR median, change (absolute and relative, or "zero base"),
  95% bootstrap interval of the median change, raw one-sided p-value and the
  decision: regression / significant within margin / above margin but not
  significant / no change detected;
- measurement issues when the comparison was rejected as invalid;
- rare long tasks, when `tail.json` holds a warning (see below);
- built assets, when the report directory contains `assets.json` (see below);
- a short reminder of how to read the result and its limits.

## Built assets

A same-commit comparison can raise a correct alarm when two builds of one commit
differ (in the [Phanpy pilot](external-pilot-2026-11-06.md#trace-of-the-offset) one
build shipped an extra 56 KB chunk). To show such differences next to the verdict,
pass the two build output directories to the root action:

```yaml
- uses: SlavaDoroshenko/perfgate@6eac19c58f8004530db91a094edc57866cb14dfe # v0.1.0
  with:
    base-url: http://127.0.0.1:4173/
    pr-url: http://127.0.0.1:4174/
    base-dist: base/dist
    pr-dist: pr/dist
```

`scripts/assets/diff.mjs` then writes `assets.json` into the report directory and
the comment gains a "Built assets" section: gzip totals per type (JS, CSS, images,
fonts, other) for base and PR, and the files that differ most, collapsed when
there are more than five. Files are matched by path with content hashes removed
(`index-BmXy3_aZ.js`, `main.3f2a1b9c.chunk.js` → `index-[hash].js`,
`main.[hash].chunk.js`); a file is unchanged when its bytes are equal, or equal
after masking the hashes it references. Several files with one hash-free name
(e.g. multiple `index-[hash].js`) are paired by identical content first and the
rest are shown as one group. Source maps and `.gz`/`.br` copies are skipped.
Asset names come from the PR build and are escaped like all other artifact text.
The section is descriptive: sizes never change the verdict, and a large size
difference with no regression (or the reverse) is possible.

## Rare long tasks

The gate compares medians, so a few loads with a long main-thread stall do not move
it. The action, the Docker image (`perfgate tail <report dir>`) and the GitLab
template therefore also write `tail.json`. Per page, the threshold is the base median
TBT plus max(100 ms, 20% of it); the page is warned when at least two PR loads are above
the threshold and no base load is (`scripts/tail_exceedance.py`). Only warned pages
appear in the comment, as an advisory table: the threshold, how many loads of each side
exceeded it, the slowest PR load and the median change. The verdict and the exit code
never depend on it.

Evaluated on new data after the rule was fixed
([follow-up cohort](followup-2026-11-25.md#b2-count-rule-for-rare-long-tasks)): 133 of
150 jobs with three 800 ms stalls in twenty PR loads were warned (89%); no false warning
in 100 unchanged jobs without competing load and in 100 with the competing load on
separate CPUs; 5 of 200 unchanged jobs under competing load on shared CPUs, all on the
fastest runner CPU. Most misses were stalls that ended after the TBT window on that CPU.
A missing note is therefore no evidence that there are no stalls.

Until 0.1.0 the note used a one-sided Welch test on mean TBT; it warned only 63–67% of
the same stalled jobs because the slow loads inflate the variance the test divides by.
The comment still renders a `tail.json` of the old schema.

Without the action:

```sh
analysis/.venv/bin/python scripts/tail/tail-note.py results/my-comparison
```

## Built assets, without the action

```sh
node scripts/assets/diff.mjs --base base/dist --pr pr/dist --out results/my-comparison/assets.json
```

## Local preview

```sh
node scripts/comment/cli.mjs render --reports results/my-comparison
```

`--reports` accepts any directory tree containing perfgate report directories
(`comparison.json`, `execution.json`, `refs.json` from `compare-refs`,
`assets.json`). `--base-dist DIR --pr-dist DIR` diffs two build outputs on the fly
for reports without their own `assets.json`.

## Verification status

The renderer and the GitHub/GitLab API request sequences are covered by tests
with a fake HTTP client (`node --test scripts/comment/*.test.mjs`). The workflows
were checked as YAML only: `workflow_run` cannot run before the files reach the
default branch, so a hosted end-to-end comment has not been observed yet. In this
repository, `compare-smoke-comment.yml` is the stage 2 for `compare-smoke` and is
the intended first hosted check once merged; its injected case is expected to
produce a "regression" section.
