# babregen

babregen checks the knowledge about a Python package, kept as TOML records in a tracked
`regen/` tree, against the source tree, and regenerates a module from that knowledge. It is
the successor of spotregen: version 0.0.1 starts from spotregen 0.15.0, and spotregen gets
no further release.

The idea is Chad Fowler's Regenerative Software: code is disposable, the knowledge around it
is the asset. A module is safely replaceable when it can be deleted and rebuilt from
knowledge that lives outside its implementation.

* Standard library only: zero runtime dependencies, Python 3.13 or later.
* It never imports the modules it describes; it reads the source with `ast`.
* A deterministic static check, `babregen check`, for CI and `make guard`, with text or
  JSON output.
* Commands that write records without rewriting them, and `help`, which teaches
  the format, reports, measures, a judge for a candidate module and one driver for a local
  model.

## Install

```bash
pip install babregen
```

or, as a development dependency of a project:

```bash
uv add --dev babregen
```

`babregen --version` prints the version; `python -m babregen` works as well.

## The first records in ten minutes

In a project with `src/acme/util.py` and an evaluation in `tests/test_regen_eval_util.py`,
let the commands draft and write the records:

```bash
babregen init
babregen unit util
babregen add decision why-clamp --title "Values are clamped in one place" \
    --driver "Three modules had their own copy of the range check." \
    --decision "acme.util.clamp is the only place that limits a value." \
    --approved-by maintainer
babregen add intent util --scope clamp --invariant "clamp(v, lo, hi) lies between lo and hi" \
    --reason "Callers use the result as an index." \
    --evaluation test_clamp_limits_the_value --decision why-clamp
babregen check
```

A finding names the file, the line and, when one exists, the name you probably meant, and
`babregen help ID` says what an ID means. Prose in a record is wrapped over several lines
and needs no backslash. The complete walk-through, with a project that you build and a
sample repository that you break and repair, is the
[Quickstart](https://github.com/bartzandbartz-research/babregen/blob/main/QUICKSTART.md).

## A study in the terminal

A study asks whether a model can write the units of your project anew from their records
alone. Type `babregen` in the project: it does the next step and stops when it needs you,
to approve the plan and to judge what the machine cannot. Type it again and it goes on.
See [A study in the terminal](docs/tutorials/study.qmd).

## Commands

```bash
babregen init [--package NAME] [--dry-run]   # draft regen/architecture.toml from the source tree
babregen                             # walk a study to the next decision that is yours
babregen check [--strict] [--compact] [--measures] [--format json]
                                     # the static check: exit 1 on errors; on request the
                                     # compaction candidates and the measures of every unit
babregen unit MODULE [--pace P] [--dry-run]  # draft a unit record and a first evaluation file
babregen add decision ID --title T --driver T --decision T --approved-by NAME [--dry-run]
babregen add intent UNIT --scope T --invariant T --reason T [--evaluation NAME]... [--dry-run]
babregen add consumer UNIT REF [--kind K] [--note T] [--dry-run]
babregen add suggestion UNIT --origin O --scope T --invariant T --reason T [--dry-run]
                                     # a suggested intent item, no part of the bundle
babregen add intent UNIT --suggestion ID  # accept one suggestion as an intent item
babregen help ID                     # what a check means: a wrong and a right fragment, the fix
babregen help example KIND           # one complete, commented record of a kind
babregen help schema KIND [-o FILE]  # JSON Schema of architecture, unit or decision, for editors
babregen deletion-test UNIT          # blast radius and knowledge gaps
babregen why UNIT [--bundle] [-o FILE]  # the nodes behind the bundle of a unit, or the bundle
babregen stale [--order]             # the units that changed since their newest run
babregen graph [UNIT ...]            # the record graph, as JSON, DOT or Mermaid
babregen mutate UNIT [--out FILE]    # mutation score: planted mutants
babregen score UNIT FILE [--base REV] # judge a candidate module: evaluations, unit tests, dependents
babregen run UNIT --protocol ID      # regenerate a unit with a local model, which is
                                     # found and loaded in LM Studio
babregen trace RUN                   # the steps of one run as a tree, with their seconds
babregen coding prepare DIR RUN... -- ARGV...
                                     # code why rejected runs were rejected: steps prepare,
babregen coding intake DIR FILE      #   intake, check and report; the rater answers on one
babregen coding check DIR            #   offline page, one question for each cause, with the
babregen coding report DIR           #   suggestion of the proposer ARGV
babregen gate prepare DIR REPORT... -- ARGV...
                                     # rate the surviving mutants: steps prepare, intake, check
babregen gate intake DIR FILE        #   and report; one offline page, one question for each
babregen gate check DIR              #   group of mutants at one place; ARGV is the proposer
babregen gate report DIR             #   what the ratings say and the change each verdict asks for
babregen improve prepare DIR STUDY -- ARGV...
                                     # suggested evaluations for the gaps of a study and
babregen improve intake DIR FILE     #   sentences for evaluations that fail early, each checked
babregen improve apply DIR           #   before a person reads it; one commit for each accepted one
babregen rescore DIR [--out DIR]     # score the final candidate of archived runs again
babregen report DIR [--format json] [--html] [--figures DIR] [--summary-model M]
                                     # what a study directory holds, with recommendations
babregen add deviation DIR --clause N --text T [--id ID]
                                     # one block of deviations.toml of a study
babregen redraft [UNIT ...] [--at COMMIT] [--format json]
                                     # the draft of unit against the records of a commit
```

`--root DIR` selects the repository (default: search upwards for
`regen/architecture.toml`). A repository carries:

* `regen/architecture.toml`: the compilation target (allowed imports, accepted
  cycles, pace policy, conventions, scan directories).
* `regen/units/<stem>.toml`: one regenerable unit with intent, evaluations and
  consumers. The unit is `<package>.<stem>` and the module path follows from the name.
* `regen/decisions/<id>.toml`: provenance records.

`coding` and `gate` are the two human steps of a study; see [The two human
steps](docs/review.qmd).

babregen is a command line tool. The graphical interface is the separate package
babregen-slm (`babregen-slm start`), which shows the same steps as pages in a browser and
calls these commands.

`score`, `run` and `mutate` need a git repository with a commit; the project (the folder
with `regen/`) may be the repository itself or a subfolder of it. A git call that
does not answer within 60 seconds (600 for the checkout of the scoring worktree) ends the
command with exit code 2.

A command that writes a record only creates a file or appends one complete block; it never
rewrites existing text, checks the result with the strict loader first, prompts for nothing
and has `--dry-run`. The loaders are strict: a key outside the schema stops the tool with
exit code 2.

## The seven primitives

The tool presents Fowler's seven primitives. Each has a record artefact, a family of check
IDs named after it, and a command that a reader can run. A test reads the IDs from the
table of checks, so this table cannot go stale.

| primitive | record artefact | IDs | command |
|:--|:--|:--|:--|
| intent | `[[intent]]` of `regen/units/<stem>.toml` | `INTENT01`–`INTENT02` | `why --bundle` (section Intent) |
| compilation | `regen/architecture.toml`; unit `public` and `depends_on` | `COMPILE01`–`COMPILE08` | `check` |
| evaluation | evaluation files; unit `evaluations`, item `evaluations` | `EVAL01`–`EVAL05` | `mutate`, `score` |
| provenance | `regen/decisions/<id>.toml`; `regen/evidence/<id>.toml`; `regen/suggestions/<id>.toml`; `regen/runs/*/run.toml` | `PROV01`–`PROV16` | `why --bundle` (section Provenance), `check` |
| pace | unit `pace`; `[pace]` of `architecture.toml` | `PACE01`–`PACE04` | `check --measures` (column pace), `why --bundle` (the policy of the pace) |
| deletion | `[[consumers]]` of a unit | `DELETE01`–`DELETE03` | `deletion-test`, `score`, `run` |
| compaction | `known_cycles`; decision `status` | `COMPACT01`–`COMPACT07` | `check --compact` |

## Documentation and links

* Documentation: <https://advm1.gm.fh-koeln.de/~bartz/babregen/>, with
  [every command](https://advm1.gm.fh-koeln.de/~bartz/babregen/docs/commands.html), the
  [schema, the check IDs and what the tests pin](https://advm1.gm.fh-koeln.de/~bartz/babregen/docs/schema.html#sec-stability),
  [editor support](https://advm1.gm.fh-koeln.de/~bartz/babregen/docs/editor.html) and the
  tutorials.
* Records written for spotregen 0.15:
  [Coming from spotregen](https://advm1.gm.fh-koeln.de/~bartz/babregen/docs/spotregen.html).
* Example project, `mathregen`, to clone and run:
  <https://github.com/bartzandbartz-research/babregen-examples>.
* Design: [ADR 0001](https://github.com/bartzandbartz-research/babregen/blob/main/docs/adr/0001-babregen-package.md);
  for what it carries over, the
  [ADRs of spotregen 0.15.0](https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/tree/v0.15.0/docs/adr).
* Source and issues: <https://github.com/bartzandbartz-research/babregen>.

## How to cite

A publication that uses babregen cites the article that introduces the tool:

> Bartz-Beielstein, T., Klimm, M. S., and Hinterleitner, A. (2026). Regenerative Coding: Deleting Code Without Losing Knowledge? A Case Study with babregen and Local Small Language Models. arXiv:2610.17197. <https://doi.org/10.48550/arXiv.2610.17197>

The entry for BibTeX is the file
[CITATION.bib](https://github.com/bartzandbartz-research/babregen/raw/main/CITATION.bib) of the repository, to copy or to download:

```bibtex
@misc{bart26x,
  author        = {Bartz-Beielstein, Thomas and Klimm, Marcel Samuel and Hinterleitner, Alexander},
  title         = {Regenerative Coding: Deleting Code Without Losing Knowledge? {A} Case Study with {babregen} and Local Small Language Models},
  year          = {2026},
  eprint        = {2610.17197},
  archivePrefix = {arXiv},
  primaryClass  = {cs.SE},
  doi           = {10.48550/arXiv.2610.17197},
  url           = {https://arxiv.org/abs/2610.17197}
}
```

[How to cite](https://advm1.gm.fh-koeln.de/~bartz/babregen/docs/cite.html) of the documentation shows the same entry;
`CITATION.cff` holds it in the Citation File Format.

## Develop

```bash
make sync && make test-fast     # environment and fast tests
make verify                     # guard + lint + test + doc, the pre-release verification
```

See [CONTRIBUTING.md](https://github.com/bartzandbartz-research/babregen/blob/main/CONTRIBUTING.md)
and [RELEASING.md](https://github.com/bartzandbartz-research/babregen/blob/main/RELEASING.md).

## License

AGPL-3.0-or-later.
