#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# walkthrough.sh: the tutorial "babregen step by step" (docs/tutorials/step-by-step.qmd),
# run in a terminal instead of a Quarto page.
#
# The script builds the package mathregen in a temporary git repository, in the stages of
# the tutorial, and runs the real babregen, pytest and git commands there. Every command
# is printed after a "$", followed by its output; the commands of babregen, pytest and the
# script of the package also print their exit code. The section titles are those of the
# tutorial, so the two can be read side by side. The files of each stage are copied from
# the folder mathregen/ of the repository babregen-examples, which the script clones at
# the tag named in examples_ref below; planted faults exist only in the temporary
# repository.
#
# Usage:
#   walkthrough.sh              pause after every section (Enter continues)
#   walkthrough.sh --no-pause   run through without pauses, e.g. as a smoke test
#   walkthrough.sh --keep       keep the temporary directory at the end
#
# Needs uv and git. uv installs Python 3.13 or later, babregen and pytest from PyPI into
# the temporary repository, in the versions of the lock file of the example; nothing
# outside the temporary directory is changed. Two environment variables:
#   BABREGEN_EXAMPLES=<path>   use this checkout of babregen-examples, do not clone
#   BABREGEN_SRC=<path>        test this checkout of babregen, not the release on PyPI
#
# The model run of the tutorial is not repeated: it needs a local model server, and a
# language model is not deterministic. The script reads its archive in
# mathregen/regen/runs/ of the examples.
#
# Exit status: 0 if every command ended with the exit code that the tutorial shows, 1 if
# one did not, 2 for a wrong option.

set -u

examples_url=https://gitlab.git.nrw/thomas.bartz-beielstein/babregen-examples.git
# The pinned state of the example: the tag names the babregen release it was checked against.
examples_ref=babregen-v0.11.0

pause=1
keep=0
for arg in "$@"; do
    case $arg in
        --no-pause) pause=0 ;;
        --keep) keep=1 ;;
        -h | --help) sed -n '5,33p' "$0" | cut -c3-; exit 0 ;;
        *) echo "unknown option: $arg (see --help)" >&2; exit 2 ;;
    esac
done
[ -t 0 ] || pause=0

tmp=$(mktemp -d "${TMPDIR:-/tmp}/mathregen-XXXXXX")
tmp=$(cd "$tmp" && pwd -P)
repo=$tmp/mathregen
cleanup() {
    if [ "$keep" = 1 ]; then echo "The directory is kept: $tmp"; else rm -rf "$tmp"; fi
}
trap cleanup EXIT

if [ -n "${BABREGEN_EXAMPLES:-}" ]; then
    examples=$(cd "$BABREGEN_EXAMPLES" && pwd -P) || exit 1
else
    examples=$tmp/babregen-examples
    git -c advice.detachedHead=false clone --quiet --branch "$examples_ref" "$examples_url" "$examples" || exit 1
fi
src=$examples/mathregen
runs=$src/regen/runs
[ -f "$src/regen/architecture.toml" ] || { echo "$examples is not a checkout of babregen-examples" >&2; exit 1; }

mkdir "$repo"
cd "$repo" || exit 1
git init -q

# The environment of the commands, as in the tutorial: the package is not installed but
# found on PYTHONPATH, as the judge of babregen does, and the output has no colour.
export PYTHONPATH=$repo/src PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 NO_COLOR=1
unset VIRTUAL_ENV FORCE_COLOR PY_COLORS CLICOLOR_FORCE
py=$repo/.venv/bin/python
failures=0

# -- helpers ----------------------------------------------------------------------------

babregen() { "$py" -m babregen "$@"; }
pytest() { "$py" -m pytest -p no:cacheprovider "$@"; }
python() { "$py" "$@"; }

started=0
section() {
    if [ "$pause" = 1 ] && [ "$started" = 1 ]; then
        printf '\n[Enter: next section] '
        read -r _
    fi
    started=1
    printf '\n========== %s ==========\n\n' "$1"
}

note() { printf '# %s\n' "$@"; }

# run COMMAND: print the command line and run it.
run() {
    printf '$ %s\n' "$1"
    eval "$1"
}

# expect CODE COMMAND [FILTER]: print the command line, run it, pipe its output through
# FILTER if one is given, print its exit code and count a difference from CODE, the exit
# code that the tutorial shows for the same command.
expect() {
    local want=$1 cmd=$2 filter=${3:-} got
    if [ -n "$filter" ]; then
        printf '$ %s | %s\n' "$cmd" "$filter"
        eval "$cmd" 2>&1 | eval "$filter"
        got=${PIPESTATUS[0]}
    else
        printf '$ %s\n' "$cmd"
        eval "$cmd"
        got=$?
    fi
    printf '[exit %s]\n' "$got"
    if [ "$got" != "$want" ]; then
        failures=$((failures + 1))
        printf '!!! the tutorial shows exit %s here\n' "$want"
    fi
}

# add PATH...: copy files or directories of mathregen/ into the repository, without the
# environment, the caches and the archive of the model runs.
add() {
    local rel f
    for rel in "$@"; do
        (cd "$src" && find "$rel" -type f) | while IFS= read -r f; do
            case "/$f/" in
                */.venv/* | */__pycache__/* | */.pytest_cache/* | */.ruff_cache/* | */runs/*) ;;
                *) mkdir -p "$(dirname "$f")" && cp "$src/$f" "$f" ;;
            esac
        done
    done
}

# edit FILE OLD NEW: replace every OLD in FILE by NEW; FILE must contain OLD.
edit() {
    note "edit $1: '$2' -> '$3'"
    "$py" - "$@" <<'EOF'
import sys
path, old, new = sys.argv[1:4]
with open(path, encoding="utf-8") as f:
    text = f.read()
if old not in text:
    sys.exit(f"{old!r} not in {path}")
with open(path, "w", encoding="utf-8") as f:
    f.write(text.replace(old, new))
EOF
}

commit() {
    run "git add -A && git -c user.name=mathregen -c user.email=mathregen@example.org commit -q -m '$1'"
    git log --oneline -1
}

# reset: back to the last commit, without changes and untracked files.
reset() { run "git reset -q --hard && git clean -q -fd"; }

# -- the tutorial -------------------------------------------------------------------------

section "The package skeleton"
note "The tutorial creates the package with:" \
    "    uv init --lib mathregen && cd mathregen && uv add --dev pytest ruff babregen" \
    "Here the files are copied from mathregen/ of babregen-examples, with the lock file," \
    "and uv installs the environment."
add pyproject.toml Makefile README.md .gitignore uv.lock
run "cat pyproject.toml"
run "uv sync --no-install-project --quiet"
if [ -n "${BABREGEN_SRC:-}" ]; then
    run "uv pip install --quiet --python .venv/bin/python -e '$BABREGEN_SRC'"
fi
expect 0 "babregen --version"

section "Two functions and their unit tests"
add src scripts tests/test_fibonacci.py tests/test_primes.py
run "git ls-files --others --exclude-standard | sort"
run "cat src/mathregen/fibonacci.py"
note "The module for the primes has a private helper, _is_prime."
run "sed -n '1,16p;38,46p' src/mathregen/primes.py"
run "cat src/mathregen/__init__.py"
expect 0 "python scripts/table.py"
expect 0 "pytest -q"

section "The architecture"
add regen/architecture.toml
note "The decision records that the file names are written in section 'Decisions'."
edit regen/architecture.toml 'decisions = ["regen-protocol", "regen-protocol-qwen4"]' 'decisions = []'
run "cat regen/architecture.toml"
expect 0 "babregen check"

section "A unit record, drafted by the tool"
expect 0 "babregen new-unit fibonacci --pace fast"
run "cat regen/units/fibonacci.toml"
expect 1 "babregen check"
note "What a check ID means:"
expect 0 "babregen explain INTENT01"

section "Evaluations and intent"
add tests/test_regen_eval_fibonacci.py
run "cat tests/test_regen_eval_fibonacci.py"
note "The draft is replaced by the finished record."
add regen/units/fibonacci.toml
run "cat regen/units/fibonacci.toml"
note "The prose is wrapped inside \"\"\" without a backslash. babregen folds it: a line" \
    "break and the blanks around it load as one space. The reason of FIB-1, as it is in" \
    "the file and as it is loaded:"
run "python -c \"import tomllib; from babregen.spec import fold; r = tomllib.load(open('regen/units/fibonacci.toml', 'rb'))['intent'][0]['reason']; print(r.strip()); print('--'); print(fold(r))\""
expect 1 "babregen check"

section "Decisions"
add regen/decisions
run "cat regen/decisions/indexing-conventions.toml"
note "The records of the second unit, primes, and the full architecture file."
add tests regen/units regen/decisions regen/architecture.toml
expect 0 "babregen check"
expect 0 "pytest -q -m regen"
note "Help in the editor: the JSON Schema of every kind of record, and the file that binds" \
    "each schema to its records."
run "mkdir regen/schemas"
for kind in architecture unit decision; do
    expect 0 "babregen schema $kind -o regen/schemas/$kind.schema.json"
done
add .taplo.toml .vscode
run "sed -n '7,\$p' .taplo.toml"
commit "mathregen 0.1.0 with its regen records"

section "What the check catches"
note "A script that uses nth_prime, and an import of the Fibonacci module in primes."
run "printf 'from mathregen.primes import nth_prime\n\nprint([nth_prime(n) for n in range(1, 21)])\n' > scripts/first_primes.py"
run "printf '\nfrom mathregen.fibonacci import fibonacci\n' >> src/mathregen/primes.py"
expect 1 "babregen check"
reset
note "The fix: drop the import, and declare the script as a consumer of primes. The" \
    "command appends the block; --dry-run prints it and writes nothing."
run "printf 'from mathregen.primes import nth_prime\n\nprint([nth_prime(n) for n in range(1, 21)])\n' > scripts/first_primes.py"
expect 0 "babregen add-consumer primes scripts/first_primes.py --note 'prints the first twenty primes' --dry-run"
expect 0 "babregen add-consumer primes scripts/first_primes.py --note 'prints the first twenty primes'"
expect 0 "babregen check"
reset
note "A misspelled evaluation name in intent item FIB-3:"
edit regen/units/fibonacci.toml '"test_a_bool_index_raises_type_error"' '"test_a_bool_index_raises_typeerror"'
expect 1 "babregen check"
note "The same findings as one JSON document, for a script or a CI job:"
expect 1 "babregen check --format json"
reset

section "The deletion test"
expect 0 "babregen deletion-test fibonacci"
note "The bundle, the input of an author who writes the module again: its headings,"
run "babregen context fibonacci > ../bundle.md && grep '^#' ../bundle.md"
note "its public contract, where the body of the function is replaced by ...,"
run "sed -n '/^## Public contract/,/^## Durable evaluations/p' ../bundle.md | sed '\$d'"
note "and the loop of the implementation, which is in the module but not in the bundle:"
run "grep -c 'previous + current' src/mathregen/fibonacci.py ../bundle.md"

section "How good are the evaluations?"
expect 0 "babregen measures"
expect 0 "babregen mutate fibonacci --timeout 10"
note "Suppose the evaluation for bool had been forgotten:"
run "sed -i.bak '/def test_a_bool_index_raises_type_error/,\$d' tests/test_regen_eval_fibonacci.py && rm tests/test_regen_eval_fibonacci.py.bak"
expect 1 "babregen mutate fibonacci --timeout 10" "grep -v 'killed ('"
reset
note "The survivors of primes are equivalent mutants in the private helper."
expect 1 "babregen mutate primes --timeout 5" "grep -v 'failed)'"

section "Regeneration"
note "A candidate written by hand. The three candidates of the example are committed first."
add candidates
commit "three candidates to judge"
note "Fast doubling, an algorithm that the architecture leaves open:"
run "cat candidates/fibonacci_doubling.py"
expect 0 "babregen score fibonacci candidates/fibonacci_doubling.py --out ../runs/fibonacci_doubling"
note "The closed formula, the shortcut that intent item FIB-2 warns about:"
run "cat candidates/fibonacci_binet.py"
expect 1 "babregen score fibonacci candidates/fibonacci_binet.py --out ../runs/fibonacci_binet"
note "A sieve for primes: the unit tests import _is_prime and fail, the evaluations decide."
expect 0 "babregen score primes candidates/primes_sieve.py --out ../runs/primes_sieve"
run "grep -E '^(accepted|rule|unit_tests_(passed|errors)) =' ../runs/primes_sieve/run.toml"

note "" "A candidate written by a model. The model run is not repeated here. It was made once," \
    "with commands of the form" \
    "    babregen local UNIT --model M --model-sha256 H --context-length N --protocol ID ..." \
    "The active protocol record, which the runs name:"
run "sed -n '1,22p' regen/decisions/regen-protocol-qwen4.toml"
note "The archive of the runs, in mathregen/regen/runs of the examples. It holds two sets:" \
    "the runs of the active record and the runs of the superseded record regen-protocol." \
    "The folder 2026-12-10-rescore holds no model run: it keeps the two accepted candidates" \
    "as babregen 0.11.0 judged them again."
run "ls '$runs'"
fib=$(dirname "$(grep -l '^protocol_record = "regen-protocol-qwen4"' "$runs"/*-fibonacci-*/run.toml)")
pri=$(dirname "$(grep -l '^protocol_record = "regen-protocol-qwen4"' "$runs"/*-primes-*/run.toml)")
old=$(dirname "$(grep -l '^protocol_record = "regen-protocol"' "$runs"/*-primes-*/run.toml)")
note "What produced the run of fibonacci, and its verdict:"
run "sed -n '/^\[generator\]/,/^\$/p' '$fib/run.toml'"
run "grep -E '^(unit|accepted|rule|babregen_version|started) =' '$fib/run.toml' && sed -n '/^\[\[attempt\]\]/,\$p' '$fib/run.toml'"
note "The first candidate passed every evaluation:"
run "tail -n 2 '$fib/evaluations-1.txt'"
note "The run of primes went the same way:"
run "grep -E '^(accepted|unit_tests_errors) =' '$pri/run.toml'"
note "The gap report of the model, its first item:"
run "sed -n '1,6p' '$pri/report.md'"
note "The run of primes under the superseded record, with another generator, was rejected:"
run "grep -E '^(accepted|babregen_version) =' '$old/run.toml' && grep '^model =' '$old/run.toml'"
note "The commit in [base] of run.toml is a commit of babregen-examples, so an archived" \
    "candidate can be judged again in a clone, here the accepted module of fibonacci:"
base=$(sed -n '/^\[base\]/,/^$/s/^commit = "\(.\{12\}\).*/\1/p' "$fib/run.toml")
final=$(sed -n '/^\[final\]/,/^$/s/^attempt = //p' "$fib/run.toml")
run "git clone --quiet '$examples' ../clone && cd ../clone/mathregen"
export PYTHONPATH=$PWD/src
expect 0 "babregen score fibonacci regen/runs/$(basename "$fib")/fibonacci-$final.py --base $base --out ../../again" "tail -n 1"
run "grep '^accepted =' ../../again/run.toml"
note "The hashes of the bundle, of the replaced module and of the judged candidate, from" \
    "three records: the new one, the archived run, and the record that babregen 0.11.0 wrote" \
    "when it judged the candidate again. The module and the candidate agree in all three." \
    "The bundle of the archived run stands alone: babregen 0.11.0 builds the bundle with" \
    "other lines than the release that made the run."
run "for f in ../../again/run.toml '$fib/run.toml' '$runs/2026-12-10-rescore/$(basename "$fib")/run.toml'; do sed -n '/^\[inputs\]/,/^\[final\]/p; /^\[final\]/,/^\$/p' \"\$f\" | grep -E '^(bundle_sha256|module_sha256|sha256) ='; done | sort | uniq -c"
note "The check reads the archive too. One changed word in the reason of an intent item," \
    "and the newest run judged another bundle than the one a generator would receive now:"
edit regen/units/fibonacci.toml 'hides a mistake' 'conceals a mistake'
expect 0 "babregen check"
run "cd '$repo'"
export PYTHONPATH=$repo/src

section "Compaction and the guard"
note "An allowed import that fibonacci does not use, and a README that no longer names the primes:"
edit regen/architecture.toml 'fibonacci = []' 'fibonacci = ["primes"]'
edit README.md nth_prime p
edit README.md mathregen.primes "the second module"
expect 0 "babregen compact"
expect 1 "babregen check --strict" "tail -n 1"
reset
note "The guard of the package: the strict check next to the linter, before every push."
run "grep -A1 '^regen-check:' Makefile && grep '^guard:' Makefile"

section "A third function"
note "A module for factorials, before any record exists for it:"
run "printf '\"\"\"Factorials.\"\"\"\n\n__all__ = [\"factorial\"]\n\n\ndef factorial(n: int) -> int:\n    \"\"\"Return n!, the product of the integers from 1 to n.\"\"\"\n    result = 1\n    for k in range(2, n + 1):\n        result *= k\n    return result\n' > src/mathregen/factorial.py"
expect 1 "babregen check"
note "A place in the architecture, a drafted record, and an evaluation file with one test:"
run "sed -i.bak 's/^primes = \[\]\$/&\\
factorial = []/' regen/architecture.toml && rm regen/architecture.toml.bak"
expect 0 "babregen new-unit factorial --pace fast" "tail -n 2"
run "printf 'import pytest\n\nfrom mathregen.factorial import factorial\n\npytestmark = pytest.mark.regen\n\n\ndef test_the_empty_product_is_one():\n    assert factorial(0) == 1\n' > tests/test_regen_eval_factorial.py"
edit regen/units/factorial.toml 'evaluations = []' 'evaluations = ["tests/test_regen_eval_factorial.py"]'
note "A decision record and an intent item, written by commands. First a dry run:"
decision="babregen new-decision empty-product --title 'factorial(0) is 1' --driver 'A loop that starts at the wrong value returns 0 for every n.' --decision 'factorial(0) == 1, the empty product.' --approved-by maintainer"
intent="babregen add-intent factorial --scope factorial --invariant 'factorial(0) == 1' --reason 'The empty product is 1, and a loop that starts at 0 returns 0 for every n.' --decision empty-product"
expect 0 "$decision --dry-run"
expect 0 "$decision"
note "The intent item, at first with a typo in the name of the evaluation:"
expect 2 "$intent --evaluation test_the_empty_product_is_1"
expect 0 "$intent --evaluation test_the_empty_product_is_one"
expect 0 "babregen check"
note "The next steps are listed at the end of the tutorial."
reset

section "Summary"
if [ "$failures" = 0 ]; then
    echo "Every command ended with the exit code that the tutorial shows."
else
    echo "$failures command(s) ended with another exit code than the tutorial shows."
fi
[ "$failures" = 0 ]
