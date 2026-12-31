# Quickstart

This page takes a first-time user from an empty directory to a passing check in about
ten minutes. First it writes the records of a tiny project with the commands that write
records. Then it uses the sample repository that ships with babregen, plants three
typical faults into it, and resolves them on the command line.

## 1. Install

babregen needs Python 3.13 or later and has no dependencies:

```bash
pip install babregen
babregen --version
```

Inside an existing project, `uv add --dev babregen` does the same, and `uv run babregen`
starts it.

## 2. Write the first records

The project `acme` has one module, `acme.util`, and one evaluation of it: a test that
judges any implementation of the module through its public names and carries the marker
`pytest.mark.regen`. These commands create the project:

```bash
mkdir acme && cd acme
mkdir -p src/acme tests
cat > src/acme/__init__.py <<'EOF'
"""Acme."""
EOF
cat > src/acme/util.py <<'EOF'
"""Small helpers for amounts."""


def clamp(value: int, low: int, high: int) -> int:
    """Limit value to the range from low to high."""
    return max(low, min(value, high))
EOF
cat > tests/test_regen_eval_util.py <<'EOF'
import pytest

from acme.util import clamp

pytestmark = pytest.mark.regen


def test_clamp_limits_the_value():
    assert clamp(15, 0, 10) == 10
EOF
```

`babregen init` drafts the architecture record from the tree. The record names the
package, the directory that holds it, which subpackage or module imports which, and what a
change at each pace needs. Review the draft: remove an edge that should not exist, and the
check names the import that uses it. `babregen help example architecture` prints a
complete, commented model, and `babregen help ID` explains a check ID. Prose in a record is
wrapped over several lines and needs no backslash.

```bash
babregen init
babregen check
```

```
wrote regen/architecture.toml
next: babregen unit acme.util
regen check: 0 units, 0 errors, 0 warnings
```

At any time `babregen` without a command leads on: it names the command that the project
still needs, and when a study is possible it walks the study.

Nothing is recorded yet. `unit` drafts the record of a module from the tree: the
summary from its docstring, the public names, the imports and the files that use it. The
evaluation file `tests/test_regen_eval_util.py` is listed under `evaluations`, because it
carries the name the durable evaluations of a unit have. The draft fails the check until
the first intent item is written, so it never passes unreviewed. A module without an
evaluation file gets a first one from `unit`, with a test for each public name that fails
until it is written.

```bash
babregen unit util
```

```
wrote regen/units/util.toml
next: write the intent items and evaluations, then run babregen check
still open (babregen check will report):
regen/units/util.toml:4: error INTENT01 declares no intent item (a unit without intent cannot be regenerated)
tests/test_regen_eval_util.py:8: warning COMPACT05 acme.util: evaluation 'test_clamp_limits_the_value' is not linked to any intent item
```

An intent item says what must stay true for any implementation, and why. A decision record
says why the module is the way it is. Both commands take the prose as options, check every
name before they write, and create or append without touching existing text:

```bash
babregen add decision why-clamp --title "Values are clamped in one place" \
    --driver "Three modules had their own copy of the range check." \
    --decision "acme.util.clamp is the only place that limits a value." \
    --approved-by maintainer
babregen add intent util --scope clamp --invariant "clamp(v, lo, hi) lies between lo and hi" \
    --reason "Callers use the result as an index." \
    --evaluation test_clamp_limits_the_value --decision why-clamp
babregen check
```

```
wrote regen/decisions/why-clamp.toml
next: cite it from an intent item (babregen add intent UNIT --decision why-clamp) or from `decisions` of architecture.toml, then run babregen check
still open (babregen check will report):
regen/decisions/why-clamp.toml:1: warning COMPACT06 no intent item references this decision
wrote regen/units/util.toml
next: run babregen check
regen check: 1 units, 0 errors, 0 warnings
```

The warning after `add decision` went away when the intent item cited the decision. A wrong
name is refused with the likely one: `--evaluation test_clamp_limit_the_value` ends with
`a similar name exists: 'test_clamp_limits_the_value'` and writes nothing. The unit is
regenerable: `babregen deletion-test util` says so, and `babregen why --bundle util` prints the
bundle that a model would receive to write it again. Leave the directory before the next step:

```bash
cd ..
```

## 3. Build the sample repository

The sample repository is one package, `samplepkg`, with the subpackages `core` and
`app`, one regenerable unit `samplepkg.core.calc`, one decision and one evaluation
file. On its own it passes the check. The script below writes it to `/tmp/babregen-demo`
and plants three faults that a maintainer meets in practice: a forbidden import from
`core` into `app`, which also closes an import cycle, a script that uses the unit
without being declared as a consumer, and a documentation page that is declared as a
consumer but no longer mentions the unit.

```bash
cat > /tmp/demo.py <<'EOF'
from pathlib import Path
from babregen import make_sample_repo

root = make_sample_repo("/tmp/babregen-demo")
(root / "src/samplepkg/core/bad.py").write_text(
    '"""Helper."""\n\nfrom samplepkg.app import main\n'
)
(root / "scripts").mkdir(exist_ok=True)
(root / "scripts/use_it.py").write_text("from samplepkg.core import calc\n")
(root / "docs/guide.qmd").write_text("nothing here\n")
print(root)
EOF
python /tmp/demo.py
```

The three faults yield four findings:

```bash
babregen --root /tmp/babregen-demo check
```

```
src/samplepkg/core/bad.py:3: error COMPILE02 'core' imports 'samplepkg.app', but architecture.toml allows only []
regen/architecture.toml:12: error COMPILE04 new import cycle between 'app' and 'core' (not in known_cycles)
regen/units/core.calc.toml:1: error DELETE01 scripts/use_it.py depends on the unit but is not a declared consumer
regen/units/core.calc.toml:21: warning COMPACT07 consumer docs/guide.qmd no longer references the unit
regen check: 1 units, 3 errors, 1 warnings
```

The exit code is 1: the check fails. `--root DIR` selects the repository; without it
babregen searches upwards from the current directory for `regen/architecture.toml`.

## 4. Find and fix each fault

COMPILE02 points at `src/samplepkg/core/bad.py` and COMPILE04 at `regen/architecture.toml`. The architecture file allows
`core` no imports inside the package, and the import also closes a cycle with `app`,
which imports `core`. The file is a stray helper, so delete it:

```bash
rm /tmp/babregen-demo/src/samplepkg/core/bad.py
```

DELETE01 says that `scripts/use_it.py` uses the unit without being declared. A consumer that
the unit record does not know is a gap in the blast radius: if the unit were regenerated,
nobody would know to re-run the script. Declare it with `add consumer`, which appends
one `[[consumers]]` block to the unit record `regen/units/core.calc.toml`, infers the kind
from the path, and prints what the check says about the record afterwards:

```bash
babregen --root /tmp/babregen-demo add consumer core.calc scripts/use_it.py --note "example script"
```

```
wrote regen/units/core.calc.toml
next: run babregen check
still open (babregen check will report):
regen/units/core.calc.toml:21: warning COMPACT07 consumer docs/guide.qmd no longer references the unit
```

The command never rewrites what is in the record, checks that the file exists and that it is not
declared yet, and has `--dry-run` to show the block first. `babregen help DELETE01` says what
the finding meant.

COMPACT07 is the opposite case: `docs/guide.qmd` is declared as a consumer, but the page no
longer mentions the unit. Either the declaration is stale and goes, or the page lost a
sentence. Here the page lost its sentence, so restore it:

```bash
printf '# Guide\n\nUse `samplepkg.core.calc` to add numbers.\n' > /tmp/babregen-demo/docs/guide.qmd
```

`check --strict` makes warnings fail the check too.

## 5. Watch the check pass

```bash
babregen --root /tmp/babregen-demo check; echo "exit $?"
```

```
regen check: 1 units, 0 errors, 0 warnings
exit 0
```

## 6. Deletion test: is the unit regenerable?

```bash
babregen --root /tmp/babregen-demo deletion-test samplepkg.core.calc
```

Before step 4 the verdict read "NOT regenerable yet" with one gap, the undeclared script.
Now it reads "regenerable", and the blast radius lists four dependents, all declared: the
application module, the documentation page, the evaluation file and the script. The
command `babregen why --bundle samplepkg.core.calc` prints the bundle a model would receive to
write the unit again, without the implementation.

## 7. Mutate

`mutate` records the commit that it ran on, so the repository must be under git. Commit
the example, then run the analysis:

```bash
git -C /tmp/babregen-demo init -q
git -C /tmp/babregen-demo add .
git -C /tmp/babregen-demo -c user.name=demo -c user.email=demo@example.org commit -q -m demo
babregen --root /tmp/babregen-demo mutate samplepkg.core.calc --out /tmp/score.toml
```

The command runs the unit's evaluations against planted mutants and prints the progress
on stderr:

```
M001 killed (1 failed)
M002 killed (1 failed)
M003 SURVIVED (survived)
M004 SURVIVED (survived)
```

The job takes about a second on the sample. Both survivors sit in the private function
`_helper`, which no evaluation calls, and the exit code 1 says that a mutant survived.

## Where to go next

* Type `babregen` and follow it: it leads through a study of the units, in which a model
  writes each one anew from its records
  ([A study in the terminal](docs/tutorials/study.qmd)).
* `babregen check --compact` lists compaction candidates (the stale consumer of step 4 showed up
  there before the fix), and `babregen check --measures` shows pace, intent coverage and specification
  size per unit, slow units first.
* `babregen check --format json` prints the findings as one JSON document for CI, with the
  suggestion of a similar name as a field of its own.
* An editor that reads a JSON Schema completes the keys of a record and marks a wrong one while
  you type: [Editor support](https://bartzandbartz-research.github.io/babregen/docs/editor.html).
* `babregen score` judges a candidate module, and `babregen run` regenerates a unit with a
  model in LM Studio on this machine, which it finds and loads itself. `run` starts from a
  clean working tree, needs `--protocol` (an active decision record), and archives the run
  under `regen/runs/`; every archived candidate can be scored
  again with `babregen score` (see the page on scoring and regeneration).
* `babregen page` shows a study on a page in the browser, with the code, the records and the
  runs side by side:
  [A study on a page in the browser](https://bartzandbartz-research.github.io/babregen/docs/tutorials/study-page.html).
* The project `mathregen` in the repository
  [babregen-examples](https://github.com/bartzandbartz-research/babregen-examples) is a
  complete example to clone and run.
* Records written for spotregen 0.15 are converted once:
  [Coming from spotregen](https://bartzandbartz-research.github.io/babregen/docs/spotregen.html).

Every command, the schema, the check IDs and the tutorials are in the documentation at
<https://bartzandbartz-research.github.io/babregen/>.
