<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# ADR 0001: babregen, the successor of spotregen, with records that are easier to write

- Status: accepted, 2026-11-28.
- Supersedes: spotregen 0.15.0 and its ADRs 0001 to 0004 (repository
  `git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen`, tag `v0.15.0`). spotregen
  gets no further release.
- Scope: release 0.0.1 of babregen and the repository babregen-examples.

## 1. Context

spotregen keeps the knowledge about a Python package in hand-edited TOML records under
`regen/`: `architecture.toml`, `units/<stem>.toml` and `decisions/<id>.toml`. A strict
loader reads them, 39 checks compare them with the source tree, and a local driver
regenerates a unit from them. The tool has no runtime dependency.

The report "Is TOML the right format for spotregen?" (2026-11-27) and Appendix E of the
study analysed how the records are written. The records are mostly prose. 135 wrapped
paragraphs need 752 backslashes at line ends, and a forgotten backslash is the only input
error that the loader accepts in silence (F3). About half of the findings are names that
do not match the tree (F1), and one typo gives two findings that the tool does not
connect (F8). The records get no help in the editor (F5), and there is no draft of a
decision record (F6). The report recommends five steps. It keeps TOML and rejects another
format, a GUI and a language server for now.

Some of these steps change the schema and the meaning of loaded values. spotregen has
consumers whose records and archived runs rest on its contract. We start a new package
instead of carrying compatibility code: no loader for old records, no legacy switch, no
deprecated alias.

## 2. Decision

1. **Package.** `babregen`, on PyPI, Python >= 3.13, `dependencies = []` (enforced by
   `make guard`), console script `babregen`, repository on `gitlab.git.nrw`. Its history
   starts fresh after the baseline tag `v0.0.0` on the GitLab wizard commits. The first
   release is 0.0.1.
2. **Carried over from spotregen 0.15.0** (renamed, unchanged in behaviour unless stated
   below): the seven primitives and the 39 check IDs with their levels; the finding line
   `{path}:{line}: {level} {id} {message}`; the commands `check`, `deletion-test`,
   `context`, `compact`, `measures`, `mutate`, `score`, `new-unit` and `local`; the rule
   `accept/1`; the bytes of the regeneration bundle; the repair loop of spotregen's ADR 0004;
   the make-only release; records of the tool about itself in `regen/`. The records
   directory stays `regen/` and the marker stays `pytest.mark.regen`. `run.toml` records
   `babregen_version`.
3. **Dropped:** `_migrate_0_13`, the reading of 0.12 run records (`date`, dotted unit
   names), and the migration guide. Existing records are converted once by
   `scripts/convert_spotregen_0_15.py`, which is not part of the wheel.
4. **The records stay TOML.** The schema is one declarative table in `babregen.spec`
   (`FIELDS`): keys, types, required keys, vocabularies and the prose fields. The loader
   and the JSON Schema are both derived from it, and an unknown key is an error, as
   before.
5. **Prose is folded.** In a prose field a line break and the blanks around it load as
   one space, and the value is stripped. A blank line inside a prose field is an error: a
   prose field is one paragraph. A name field that contains a line break is an error.
   The prose fields are: in the architecture record `conventions[]`, `open_choices[]` and
   the three policies of `[pace]`; in a unit record `summary`, `intent[].scope`,
   `intent[].invariant`, `intent[].reason` and `consumers[].note`; in a decision record
   `title`, `driver`, `decision`, `assumes[]`, `alternatives[].option` and
   `alternatives[].rejected_because`.
6. **`babregen schema {architecture,unit,decision}`** prints a JSON Schema from `FIELDS`,
   using only keywords that draft-04 and draft-07 share and no extension-specific key.
   The files are committed under `regen/schemas/`, together with a `.taplo.toml`, a
   VS Code task with a problem matcher for the finding line, and snippets. A test
   compares the files with the command.
7. **Suggestions.** EVAL03, PROV01, PROV02, COMPILE06, COMPILE08 and the unknown-key
   error state a similar valid name when one exists (`difflib`, cutoff 0.75). EVAL03 and
   PROV01 report the line of the wrong name.
8. **New commands.** `explain ID`, `example KIND`, `new-decision ID`, `add-intent UNIT`,
   `add-consumer UNIT REF`. A command that writes either creates a file or appends one
   complete `[[...]]` block. It never rewrites existing text, compares the values before
   and after, loads the result with the strict loader, and has `--dry-run`. No command
   prompts. `add-intent` takes the prose as options.
9. **`check --format json`** prints one JSON document with the findings, their
   suggestions and a summary; its shape carries a `format` number. The text format stays
   the default.
10. **Stability contract.** It is stated once, in `docs/schema.qmd`, section "Stability
    contract", and binds from 0.0.1: the IDs and levels, the text and JSON formats, the
    exit codes, `FIELDS` with the folding rule, the bundle bytes, `accept/1`, the
    Markdown of `deletion-test` and `measures`, the run-record keys, and the rule that
    writing commands only create or append. Message texts, the texts of `explain` and
    `example`, and line numbers are not part of it. A change to the contract needs a
    breaking commit, a CHANGELOG entry and a new minor version.
11. **babregen-examples** is a public repository of complete, runnable example projects,
    one per folder, not published on PyPI. A commit is tagged `babregen-vX.Y.Z` once
    every example passes `make check` against that release. `mathregen` is the first
    example and exists only there.

## 3. Consequences

- A repository that uses spotregen converts its records once with the script. Values
  without an inner line break load the same, so their bundles stay the same apart from
  the tool's name where a record mentions it. This holds for every record of spotregen
  and mathregen. Values with an inner line break (five summaries in one downstream
  repository) change, and the script lists them.
- Authors no longer type backslashes. Editors complete keys and mark unknown keys, wrong
  types and values outside a vocabulary. A schema cannot know the names in the tree: F1
  and F2 stay with the check, which now names the likely intended name.
- The three writers check the ids and names before they write. Editing inside an
  existing block stays manual.
- babregen keeps its own records: units for the new loader and writer, and decision
  records for folding and for append-only writing. Archived runs of spotregen are not
  carried over. They remain evidence in the spotregen repository.
- The test suite is carried over without the migration tests and the 0.12 cases (about
  30 of 1,025 tests). The placement tests of EVAL03 and PROV01 change, and so do the
  record items that pin them.
- spotregen is archived after babregen 0.0.1 is released. The tutorial, the deck and
  version 3 of the article use babregen.

## 4. Rejected alternatives

- **spotregen 0.16.0 with compatibility code.** It would keep a second reading path for
  records and runs.
- **YAML.** It brings a folded block, but also a dependency or a vendored parser, silent
  errors of its own and a migration of all records.
- **Markdown for decision records.** Two formats in one directory and a second loader.
- **A GUI or a form editor.** It does not address F1 or F2 and needs a TOML writer that
  keeps comments. ADR 0002 and 0003 of spotregen showed that a second interface grew to
  44 % of the source.
- **A language server, a general `--fix`, watch mode, prompts, a formatter.** Not now.
- **Blank lines as paragraph breaks.** No record needs one today, and the bundle shows
  these fields as list items. Allowing them later is an additive change.
- **Placeholders written by `add-intent`.** The loader rejects an empty required string,
  so a placeholder would stop every command; a non-empty placeholder would pass in
  silence.
- **babregen-examples on PyPI.** An example is a project to work in, not a library to
  import; a clone or the ZIP of a tag delivers it without a second release pipeline.

## 5. Amendments while building 0.0.1

The decisions above stand. Seven points turned out differently or more precisely while
babregen 0.0.1 was built; the code is the reference for each of them.

- **Decision ids.** No rule for an id existed before. `new-decision` accepts an id of
  lower-case letters and digits with `.`, `-` or `_` between them (`^[a-z0-9]+([._-][a-z0-9]+)*$`),
  at most 100 characters, and refuses one that ends in `.toml`, because the id is the file
  name without `.toml`. The loader reads every stem.
- **`Field`** (decision 4) has three more attributes than the table of kinds, types, required
  keys, vocabularies and prose flags suggested: `advised` (a vocabulary that the loader does
  not enforce and the schema lists as an `enum`), `doc` (one sentence, the `description` of
  the schema and the text of the key tables of the documentation) and `nonblank` (a present
  value must not be blank after stripping).
- **Folding** (decision 5) treats CRLF, a lone CR and LF alike, each with the blanks and tabs
  around it. U+2028 and U+0085 are no line break. TOML source cannot hold a bare CR, so a lone
  CR reaches a value only through the escape `\r`.
- **Blank values.** A required value that is blank after stripping is an error at the line of
  its key, for a prose field and for a name alike, as is an empty entry of a list of prose and
  an empty policy of `[pace]`.
- **JSON output** (decision 9) of `check --format json` and of its error document is
  ASCII-escaped: every character outside ASCII is written as a `\u` escape, so the bytes do
  not depend on the encoding of a terminal. The text of `babregen schema` is not escaped.
- **Layout of the commands.** `mutate` and `local` stay in `cli.py`, because they import
  modules that only `cli` may import, and the options of `local` are defined there so that
  building the parser loads no driver. Every other command is a module of
  `babregen.commands` with a `register` function and a `@position(n)` that fixes its place in
  `--help`.
- **Suggestions** (decision 7). EVAL03, PROV01, PROV02, COMPILE06 and COMPILE08 all report
  the line of the wrong name inside its array, not only EVAL03 and PROV01.

The founding report is "Is TOML the right format for spotregen?" (2026-11-27). It is not
copied here.
