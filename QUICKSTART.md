# Quickstart

This page takes a first-time user from an empty directory to a passing check in about
ten minutes. It uses the sample repository that ships with babregen, plants three
typical faults into it, and resolves them on the command line.

## 1. Install

babregen needs Python 3.13 or later and has no dependencies:

```bash
uv venv --python 3.13 ~/babregen-venv
source ~/babregen-venv/bin/activate
uv pip install babregen
babregen --version
```

Inside an existing project, `uv add --dev babregen` does the same.

## 2. Build the example repository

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

## 3. Find and fix each fault

COMPILE02 points at `src/samplepkg/core/bad.py` and COMPILE04 at `regen/architecture.toml`. The architecture file allows
`core` no imports inside the package, and the import also closes a cycle with `app`,
which imports `core`. The file is a stray helper, so delete it:

```bash
rm /tmp/babregen-demo/src/samplepkg/core/bad.py
```

DELETE01 says that `scripts/use_it.py` uses the unit without being declared. A consumer that
the unit record does not know is a gap in the blast radius: if the unit were regenerated,
nobody would know to re-run the script. Declare it with `add-consumer`, which appends
one `[[consumers]]` block to the unit record `regen/units/core.calc.toml`, infers the kind
from the path, and prints what the check says about the record afterwards:

```bash
babregen --root /tmp/babregen-demo add-consumer core.calc scripts/use_it.py --note "example script"
```

```
wrote regen/units/core.calc.toml
regen/units/core.calc.toml:21: warning COMPACT07 consumer docs/guide.qmd no longer references the unit
next: run babregen check
```

The command never rewrites what is in the record, checks that the file exists and that it is not
declared yet, and has `--dry-run` to show the block first. `babregen explain DELETE01` says what
the finding meant.

COMPACT07 is the opposite case: `docs/guide.qmd` is declared as a consumer, but the page no
longer mentions the unit. Either the declaration is stale and goes, or the page lost a
sentence. Here the page lost its sentence, so restore it:

```bash
printf '# Guide\n\nUse `samplepkg.core.calc` to add numbers.\n' > /tmp/babregen-demo/docs/guide.qmd
```

`check --strict` makes warnings fail the check too.

## 4. Watch the check pass

```bash
babregen --root /tmp/babregen-demo check; echo "exit $?"
```

```
regen check: 1 units, 0 errors, 0 warnings
exit 0
```

## 5. Deletion test: is the unit regenerable?

```bash
babregen --root /tmp/babregen-demo deletion-test samplepkg.core.calc
```

Before step 3 the verdict read "NOT regenerable yet" with one gap, the undeclared script.
Now it reads "regenerable", and the blast radius lists four dependents, all declared: the
application module, the documentation page, the evaluation file and the script. The
command `babregen context samplepkg.core.calc` prints the bundle a model would receive to
write the unit again, without the implementation.

## 6. Mutate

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

`babregen compact` lists compaction candidates (the stale consumer of step 3 showed up
there before the fix), `babregen measures` shows pace, intent coverage and specification
size per unit, slow units first,
`babregen new-unit` drafts a record for a module without one, `babregen add-intent` and
`babregen new-decision` write an intent item and a decision record from the text you give
them, `babregen explain ID` and `babregen example KIND` teach the format, `babregen score`
judges a candidate module, and `babregen local` regenerates a unit with a model that LM Studio
serves on this machine. `local` starts from a clean working tree, needs the options
`--model-sha256`, `--context-length` and `--protocol` (an active decision record), and
archives the run under `regen/runs/`; every archived candidate can be scored again with
`babregen score` (see the page on scoring and regeneration).

The schema of the TOML files, the check IDs and the tutorials are in the
documentation at <https://advm1.gm.fh-koeln.de/~bartz/babregen/>.
