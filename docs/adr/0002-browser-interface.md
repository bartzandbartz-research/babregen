<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# ADR 0002: a browser interface for the babregen workflow

- Status: accepted, 2026-11-30, with the decisions of section 12. Built on 2026-11-30;
  section 13 records where the build differs from sections 1 to 11.
- Amends: ADR 0001, section 4, "A GUI or a form editor" (see section 9).
- Scope: babregen 0.3.0, new command `babregen ui`.
- Moved: since babregen 0.12.0 the interface is the package babregen-slm (`babregen_slm.ui`,
  command `babregen-slm web`, since babregen-slm 0.6 `babregen-slm start`), by the decision record `interface-moves-to-babregen-slm`.
  babregen has no command `ui` any more. The rules of this document for the server still
  hold there.

## 1. Summary

`babregen ui` starts a small server on this machine and opens a start page. The person
chooses the package directories where babregen is applied, sees on one overview page what
is done and what is next for every unit, and starts every step with a button. Each step
opens in its own tab and shows its result as tables. The gate and the failure coding run
in the browser, including the commits, the agents that write the proposals and the intake
of the answers. Source files and records are still written in VS Code; the interface
links to the file and line.

What stays as it is: all commands of the command line, zero runtime dependencies, the two
offline review pages and their bytes, and every check of `gate check` and `coding check`.

Four decisions of the owner of 2026-11-30 are built in:

1. The server lives inside babregen, uses the standard library only and is reachable
   only from this machine.
2. A button commits the files that the page names, with the message that the page shows,
   and pushes when the branch has an upstream.
3. A button runs a command line, configured by the project, that starts the agent which
   writes a proposal.
4. A pilot is a package directory whose modules become units.

Four points are less than the first request asked for. The owner decided them on
2026-11-30 (section 12):

- The answers reach the review directory without a terminal, but in 0.3.0 the person
  still chooses the downloaded file once on the step page (section 7).
- An agent command runs by a button only after it was approved once on the terminal
  (section 6).
- Every gate page says that whoever drew and sealed the proposals does not rate. In the
  interface the rater would press the buttons of these steps. The interface therefore
  has no buttons for the two gate agents, `assign` and `seal`: another person or an
  agent session runs them in a terminal, and the interface waits (section 12,
  decision 3).
- Review directories that were started with 0.2.0, the study of mathregen among them,
  can only be checked by 0.3.0, not continued (section 8).

The work is four stages of about 64 hours of a coding agent and 18 hours of the owner
(section 10). Stages 1 and 2 can be shown on 2026-12-13.

## 2. Context

babregen 0.2.0 is operated from a terminal. It has 17 commands; `gate` has six steps and
`coding` has four. The two human steps already have offline pages: one section per item
that opens with a button, nothing selected in advance, progress at the top, the answers
kept in the browser and one file to download. These pages are the model for the look and
the behaviour of the interface.

Facts that the design rests on, with their sources:

- Every command is a handler that prints. Below each handler is a function that returns
  a value: `run_checks`, `jsonout.check_document`, `reports.deletion_test`,
  `build_context`, `measures.measure_units`, `compaction_report`, `review.gate.check`.
  Only `check` has `--format json`. `mutate --out` writes TOML; `score` and `local` write
  a run directory with `run.toml`.
- No function gives a status overview of a project. The stage of a review directory is
  decided in private helpers (`review/gate.py` `_next_stage` and `_gate_stage`,
  `review/coding.py` `_next_stage`).
- `review/page.py` builds a page with the same bytes from the same inputs.
  `page_sha256` covers the content and the export table, not the inlined style and
  script. The script stores answers under `babregen-review:<page hash>`, never reads the
  address of the page and makes no network call (`review/_assets.py`).
- Intake takes a path, validates strictly, compares `page_sha256` with a rebuild and
  copies the bytes (`review/gate.py` `intake`, `review/coding.py` `intake`).
- `require_committed` (`review/_engine.py`) blocks the next page and its intake until
  `seal.toml`, `rating-<stage>.toml` or `answers-own.toml` is committed and unchanged. The blind page
  of the gate also needs the seal commit on the upstream.
- A review directory is bound to the babregen version that started it. Under another
  version `check` skips the comparison of the pages with a note, and `page` and `intake`
  refuse (`review/_engine.py`, `docs/review.qmd`, "Which version of babregen verifies an
  archive").
- `regen/architecture.toml` names one `package`, its `source_dir` and the modules in
  `[allowed]`. Nothing stores a selection of directories. `load_spec` reads only
  `architecture.toml`, `units/*.toml` and `decisions/*.toml`.
- `local` needs a clean working tree and a model server on this machine. Untracked files
  below `regen/runs/` do not count as changes (`judge.py`).
- The architecture record of babregen itself allows only `cli` to import `mutation` and
  `drivers`.
- The word "pilot" occurs in the repository only for the pilot run of a study
  (`docs/adr/plan-0.1.0.md` and two records). The documentation of the interface needs a
  glossary line.

## 3. Decision: structure

### Modules

| module | purpose |
|:--|:--|
| `src/babregen/ui/__init__.py` | `serve(root, port, open_browser)`, the only public entry |
| `ui/server.py` | `http.server.ThreadingHTTPServer` on `127.0.0.1`; a handler that goes through the route table and nothing else |
| `ui/routes.py` | the route table |
| `ui/html.py` | the page shell, tables, state badges and editor links, built with f-strings and `html.escape` |
| `ui/config.py` | strict loading and writing of the configuration files (section 5) |
| `ui/project.py` | the package directories below `source_dir` and the modules of the pilots |
| `ui/status.py` | the overview: state of every unit and review directory, with the reason texts |
| `ui/steps.py` | one entry per command: form fields, the function or argument list to run, the renderer, the files written |
| `ui/jobs.py` | the job store, the runner, the project lock, cancelling, recovery after a restart |
| `ui/commit.py` | commits the listed paths and pushes |
| `ui/agents.py` | runs an approved agent command and hides its output |
| `ui/intake.py` | hands an uploaded answer file to the existing intake |
| `src/babregen/commands/ui.py` | registers `babregen ui [--port N] [--no-browser] [--check] [--approve]` |
| `src/babregen/_git.py` | `review/_git.py` moved one level up, shared by `review` and `ui` |

`ui` never imports `mutation` or `drivers`. The steps that need them run as a
subprocess, which the job model wants anyway.

The pages of the interface use the style sheet of the review pages, which
`review/page.py` will export (today it is the private `CSS` of `review/_assets.py`), plus
a few rules for badges and logs. They carry three small scripts and no other: the upload
area of section 7, the refresh of a running job, and the comparison of the clocks on the
step page of a review directory (section 6).

### One tab per step

Every step has an address: `/step/<name>?unit=…` or `?dir=…`. The overview links it with
`target="_blank"`. Submitting the form creates a job, and the server answers with a
redirect to `/jobs/<id>`. A reload therefore never runs a step twice, and the tab keeps
an address with its result.

### Routes

| method | path | returns |
|:--|:--|:--|
| GET | `/` | start page: project root, package directories with check boxes |
| POST | `/pilots` | creates a job that writes `regen/ui.toml` |
| GET | `/overview` | units of the pilots, review directories, the running job, files not committed |
| GET, POST | `/step/<name>` | the form of a step; POST creates a job |
| GET | `/jobs/<id>`, `/jobs` | progress or result of a job; all jobs |
| POST | `/jobs/<id>/cancel` | stops the job |
| GET | `/review/<dir>/` | state of one gate or coding directory and its next step |
| GET | `/review/<dir>/<page>.html` | a review page, only `gate-*.html` and `coding-*.html` |
| POST | `/review/<dir>/intake` | the uploaded answer file |
| POST | `/commit/<job-id>` | commits the file list stored in the job |
| GET, POST | `/settings` | the values of this machine: port, options of `local` |

No address is mapped to the disk. No route shows a file below `sealed/` or `proposals/`,
and there is no file viewer. A link to a file opens VS Code
(`vscode://file/<path>:<line>`); the path is built when the page is served and written
nowhere.

### Jobs

Every action is a job with an id, so that every tab has an address that survives a
restart of the server.

- Fast steps call the functions that return values, in the thread of the request, under
  the project lock: `check`, `deletion-test`, `context`, `measures`, `compact`, `schema`,
  `explain`, `example`, the four writers (`new-unit`, `add-intent`, `add-consumer`,
  `new-decision`, each first as a preview, then written on a second button), and all
  steps of `gate` and `coding`.
- `mutate`, `score`, `local` and the agent commands run as subprocesses with an argument
  list and no shell, in their own process group, with their output in log files.
- One long job per project, no queue. Parallel pytest load turns time limits into killed
  mutants and failed evaluations, `local` records `HEAD` and needs a clean tree, and git
  locks its index. While a long job runs, writing steps and commits are refused with
  this reason; reading steps stay available.
- Exit code 1 of a command is a result (survivors, a rejected candidate, findings) and
  is shown as one. Only exit code 2, a time limit and a crash are failures of a job.
- The page of a running job refreshes every 3 seconds and shows the progress (for
  `mutate` the number of mutants done).
- Jobs are kept below the git directory of the clone
  (`<git-dir>/babregen-ui/<project>/jobs/<id>/`: `job.toml`, logs, `result.json`). They
  are never tracked and never make the tree dirty. After a restart a job without an end
  is shown as "interrupted: the server stopped".

### Where the results go

| result | path | found again by |
|:--|:--|:--|
| mutation report | `regen/runs/mutate/<date>-<unit>-<commit12>[-r<k>].toml` | the files of that directory, and the paths named in a `gate.toml` |
| score run | `regen/runs/<date>-<unit>-score-<candidate>[-r<k>]/` | every `run.toml`, as `check` finds them |
| local run | the default directory of the driver | the one new run directory after the job |
| gate | `regen/runs/gate/<date>-<unit>[-r<k>]/` | every `gate.toml` below `regen/runs/`, also those made in a terminal |
| coding | `regen/runs/coding/<date>[-r<k>]/` | every `coding.toml` |

The interface never writes into an existing file or directory: a second result of the
same day gets the suffix `-r2`, `-r3`. `score --out` alone would write into an existing
run directory.

A mutation report is stale when the module no longer has the recorded hash, when the
report says `dirty = true`, or when the module or its evaluations changed since the
recorded commit. A run is stale exactly when `check` reports PROV08 or PROV09 for the
unit; the interface has no second rule. A score run below `regen/runs/` is evidence that
`check` reads, and the step page says so.

## 4. Decision: pages and states

### The start page

```
babregen · mathregen                                    pilots: 0 chosen
---------------------------------------------------------------------------
Project   mathregen   (regen/architecture.toml found, package "mathregen")

Where is babregen applied?
[ ] mathregen        src/mathregen       2 modules: fibonacci, primes
                                         2 unit records

                                                     [ Save and continue ]
```

Nothing is ticked in advance. The list holds the package named in the architecture
record and its subpackages. A project without `regen/architecture.toml` gets the example
record (`babregen example architecture`) and an editor link; pilots can be chosen once
the record loads.

mathregen has one package, so the choice is a single tick there. The selection becomes
useful in a project with subpackages.

### The overview

```
babregen · mathregen                 running: nothing      not committed: 1
---------------------------------------------------------------------------
Pilot mathregen
unit        record  check  deletion  mutation        gate        run       coding
fibonacci   ok      ok     ok        11 of 11        none needed accepted  none needed
primes      ok      ok     ok        28 of 31        [ start ]   waits     waits
            next: start the gate for the 3 survivors of primes

Review directories
regen/runs/gate/2026-12-02-primes   sealed
            blocked: seal.toml must be committed and unchanged before the
            blind page.                                        [ open ]
```

The first step of a unit that is not done decides its line; the steps after it show
"waits". Every cell is a link that opens the step in a new tab.

### A step page, here the gate directory

```
babregen · gate · regen/runs/gate/2026-12-02-primes          stage: sealed
---------------------------------------------------------------------------
done     start, first proposal, assign, second proposal, seal
next     commit seal.toml

  file      regen/runs/gate/2026-12-02-primes/seal.toml
  sha256    4c1e…9a07
  branch    study/v2  ->  origin/study/v2
  message   gate(primes): seal
  Other staged changes stay staged.

                                                  [ Commit and push ]
then     build the blind page
```

### States of a unit

| state | moved on by | reason shown when blocked (example) |
|:--|:--|:--|
| no record | `new-unit` | |
| record has errors | a fix in VS Code, then `check` | "check finds 2 errors in regen/units/primes.toml. The first is at line 14: EVAL03 …. Fix it in VS Code, then run check." |
| not regenerable | `add-intent`, `add-consumer`, VS Code | "The deletion test says primes cannot be regenerated yet: intent item PRIME-3 names no evaluation." |
| no mutation report, or a stale one | `mutate` | "The mutation report of 2026-12-01 was made from another primes.py. Run mutate again." |
| survivors without a gate | `gate start` | |
| gate in progress | the gate table | the reason of the gate |
| no run, or a stale run | `local` or `score` | "local needs a clean working tree; changed: src/mathregen/primes.py. Commit or undo it in VS Code." |
| rejected run, not coded | `coding start` | |
| done | | |

### States of a gate directory

| stage | moved on by | reason shown when blocked |
|:--|:--|:--|
| started | the first agent writes its proposal | "The first agent has not written its proposal yet." |
| first written | `gate assign` | |
| assigned | the second agent writes its proposal | "The second agent has not written its proposal yet." |
| second written | `gate seal` | |
| sealed | commit and push of `seal.toml` | "seal.toml: commit it first (it must be committed and unchanged)" or "the commit <sha12> of seal.toml is not on the upstream: push it first" |
| ready for a page | `gate page` | |
| page built | intake of the rating | |
| stage rated | commit of `rating-<stage>.toml` | "rating-blind.toml: commit it first (it must be committed and unchanged)" |
| last stage rated | commit of the last rating, `verdicts.toml` and `sealed/` | "The last rating, verdicts.toml and sealed/ wait for their commit." |
| complete | | |
| started with another version | | "the session was started with babregen 0.2.0, this is babregen 0.3.0; a page is built and taken in by the version that built it: use babregen 0.2.0" |

### States of a coding directory

| stage | moved on by | reason shown when blocked |
|:--|:--|:--|
| started | `coding page` | |
| own page built | intake of the own answers | |
| own answers taken in | commit of `answers-own.toml` | "answers-own.toml: commit it first (it must be committed and unchanged)" |
| proposals pending | the agent, then `coding check` | the problems that `coding check` reports |
| ready for the final page | `coding page`, intake, commit | |
| complete, or finished after the first stage when no run has a proposal | | |

Where a command already has a message, the interface shows that message unchanged, and
the tables quote it. No existing message is reworded, so the tests that pin them stay.
New texts exist only for states that no command knows: waiting for an agent, a result
that waits for its commit, a stale report.

The reasons are not written twice. `review/gate.py` and `review/coding.py` each get a
private function that returns the blocking reason, used by `page` and `intake` (which
raise it) and by a new public `status(spec, directory)`. A test pins that the text of
`status` equals the text that `page` raises. `status` looks only at the existence and the
git state of files with fixed names and reads nothing below `sealed/` or `proposals/`.

## 5. Decision: configuration

Three files and one approval store. None of them is a record.

`regen/ui.toml` belongs to the project and is committed. Only the interface writes it:

```toml
format = 1
pilots = ["mathregen"]            # package names below source_dir
protocol = "regen-protocol"       # the default --protocol of local
```

`regen/agents.toml` belongs to the project and is committed. Only a person writes it, in
VS Code; `babregen example agents` prints a template. The browser has no form for a
command line:

```toml
format = 1

[[agent]]
role = "gate-first"               # gate-first, gate-second, coding-propose, coding-check
argv = ["<program>", "<argument>", "Read {brief} and write {target}."]
timeout_s = 900
```

`<git-dir>/babregen-ui/<project>/machine.toml` belongs to this clone on this machine and
can never be committed:

```toml
format = 1
port = 8765

[local]
model = "qwen/qwen3-coder-30b"
model_sha256 = "…"
context_length = 32768
endpoint = "http://127.0.0.1:1234"
```

All three are loaded strictly: an unknown key is an error that names the file. The approvals
of agent commands are kept in a file of the user outside every repository, readable by
the user only (section 6).

The port is fixed for a project. The browser keeps the answers of a review page for one
origin, and a new port is a new origin. If the port is taken, `babregen ui` stops with
the reason and does not choose another.

## 6. Decision: what protects the server and the evidence

The server can start commands, commit and push. A page of any web site in the same
browser, and any process on the machine, can reach a port on this machine. The rules
below are requirements of the implementation, each with its reason.

### The server

1. It binds `127.0.0.1` and refuses a request whose `Host` is not exactly
   `127.0.0.1:<port>`. This stops a foreign page that points a name at this machine.
2. Every request needs a session cookie, also a GET. The cookie comes from a launch
   token that is valid once. The token reaches the browser through a file that only the
   user can read, not as an argument of the program that opens the browser.
3. Something changes only through a POST whose `Origin` is the own origin and which
   carries a token: in a hidden field of the form, or in a header where a script sends
   the request. The server sends no header that allows other origins.
4. No request carries a free path or a free argument. Units, candidates, reports, runs
   and directories are chosen from lists that the server made itself (directories are
   checked by the existing `review_dir`); numbers are checked against a range; new
   directory names follow a fixed pattern; commands run in the process or with an
   argument list, never through a shell.
5. A review page is served only if its bytes equal what the review module rebuilds for
   that stage. Today the rebuild of an earlier stage is private; it becomes a public
   function. A file that somebody placed there is not served. The order of
   the stages stays the only way to a proposal.
6. Every dynamic value on a page of the interface is escaped. Every response carries a
   content security policy that allows only the inline style and script of that page, by
   their hashes. The review pages and the control pages share one origin, so one
   injected script could otherwise forge answers and times.
7. The scripts of the interface never touch the stored answers of a review page. A test
   pins this.
8. One changing action at a time, a limit on the size of a request and a time limit on
   a connection.

### Commit and push

1. The server derives the paths from the step. The request carries the step and the
   hash that the page showed, and the server hashes the file again before it commits.
2. `git --literal-pathspecs add -- PATH`, then `git --literal-pathspecs commit --only -m
   MESSAGE -- PATH`. Never all changes, never a forced add, never an amended commit,
   never skipped hooks. Other staged changes stay staged.
3. After the commit the server verifies that the commit holds exactly the named paths,
   the hashed content and the shown message. Hooks can change all three.
4. Every step has a fixed list of files, and one commit holds at most one file of an
   evidence chain (`seal.toml` and the ratings; the two answer files), because the
   checks reject two of them in one commit. The other files of the step go with it, as
   in the archive of the study: `gate.toml`, the briefs and `.gitignore` with
   `seal.toml`; the page of a stage with its rating or answers; `coding.toml` and its
   briefs with `answers-own.toml`; the proposals with `answers-final.toml`;
   `verdicts.toml`, `sealed/` and the removal of `.gitignore` (if it was tracked) with
   the last rating. A test pins every list against `gate check` and `coding check`.
5. It refuses on a detached head, during a merge or a rebase, and without a git
   identity.
6. Git may not ask on a terminal (`GIT_TERMINAL_PROMPT=0`, ssh in batch mode through
   `GIT_SSH_COMMAND`, no standard input), and the
   variables that set commit dates are removed, because the commit time is the earliest
   time at which the next page may be shown. Commit stops after 60 seconds, push after
   120; the page then says "committed, not pushed".
7. Push sends the branch to its upstream and never forces. It sends every commit that
   the upstream lacks, not only the one of the step, so the page lists these commits
   before the press. After a refused push the
   interface does not pull, rebase or merge: a rebase gives the evidence commit a new
   time, and ratings already given would fail `gate check` for good.
8. The page shows the hash of a rating file, never its content.

The sentence of `docs/review.qmd` changes to: "The commands of babregen never commit. In
`babregen ui` a commit happens only when the person presses the commit button of a step:
the files that the page names, with the message that the page shows, under the git
identity of that person, pushed if the branch has an upstream. `gate page` still refuses
until the step before is committed."

### The agent buttons

Buttons exist for the two agents of the coding (`coding-propose`, `coding-check`). The
two agents of the gate have no button (section 12, decision 3); their entries in
`regen/agents.toml` are reserved for the practice mode named there. A command line that
lies in the repository and runs on a button means that a cloned repository can bring a
command with it.

1. The command is a list of arguments. There is no shell and no free placeholder; only
   `{brief}` and `{target}` are replaced.
2. Before its first run, and after every change, a command is approved on the terminal
   (`babregen ui --approve`), which shows every argument in full, the working directory,
   the resolved program and the time limit. A request from the browser cannot approve a
   command, so a fault on the browser side cannot either.
3. The approval is bound to the hash of the repository root, the role and the command
   text.
4. While and after an agent runs, the page shows the state, the start time, the time
   elapsed, the kind of exit and whether the output file exists and is well formed. It
   shows no output of the agent and no file sizes, because the output can hold the
   proposal. The log is written below the git directory, readable by the user only, and
   is served only after `verdicts.toml` exists (gate) or after `answers-final.toml` is
   taken in (coding).
5. The two agents of the gate are two entries, two approvals and two fresh processes
   without standard input. The second receives nothing from the first.
6. Guards: a coding agent runs only after `answers-own.toml` is committed, so that the
   own answer comes first by construction. For the practice mode of the gate: the first
   agent may run, and run again, until the assignment exists; the second from `assign`
   until the seal; none after the seal; no coding agent once the final page exists, because
   its hash depends on the proposals.
7. Cancelling ends the process group. The interface never deletes a partial output.

### What the overview may show

The overview shows what the page of the current stage shows, and nothing more.

- Gate: the stage, the number of survivors, whether the files with fixed names exist,
  the commit and push state. The number of drawn mutants appears only from the second
  stage on, as on the pages. The own blind verdicts are not counted on the overview
  until the gate is complete.
- Never: a fact about a single survivor from `sealed/`, counts of proposed verdicts,
  sizes or times of sealed files, output of an agent, or the failure text of `assign`
  and `seal`. If one of the two fails, the page says only which proposal is not well
  formed and offers to run its agent again; the detail goes to the hidden log.
- Coding, before `answers-own.toml` is committed: the number of runs and whether a
  proposal is present. Whether it passes the check appears afterwards, because the
  first stage reads nothing below `proposals/`. No category and no quotation.

### The clocks

The gate allows no difference between the clock of the browser and the commit time; the
coding allows 120 seconds. The review pages are unchanged and cannot do it, so the
step page from which a review page is opened compares the clock of the browser with
that of the server and warns before the page opens. The interface builds the next page
only after the commit has returned.

## 7. Decision: intake of the answers

0.3.0 takes the answers in through the step page. The review page is unchanged: the
person answers and presses the download button as today. On the step page of the
interface the person then chooses that file or drops it, and the interface hands its
bytes to the existing `intake`, which validates and copies them as before. No terminal
is needed, and no byte of a page, no hash and no recorded time changes.

Two other ways were examined:

- The review page sends its export to the server that it was loaded from, and still
  offers the download when it was opened as a file. This removes the last hand-over. It
  changes the script and therefore the bytes of every new page (not `page_sha256`), and
  the documented sentence "a page loads nothing from a network" must then read: "Opened
  as a file, it sends nothing. Served by `babregen ui`, it sends one thing: on the press
  of the button, the export file to the address it was loaded from." It is a possible
  later stage (section 12, decision 1).
- A control page reads the stored answers and builds the export itself. Rejected: a
  second exporter must match byte for byte, `exported_at` would no longer mark the press
  of the person, the completeness rule of the page is bypassed, and it is the access
  that rule 7 of the server forbids.

Answers that were begun in a page opened as a file are not visible when the same page is
served by the interface, and the reverse. The interface does not move them. The person
finishes where they began; the file chooser takes a file from either.

## 8. Consequences

### What every command becomes

| command | form fields | shown | files written |
|:--|:--|:--|:--|
| `check` | strict | table of findings with editor links and suggestions | none |
| `new-unit` | module of a pilot, pace | preview, then the written record | `regen/units/<stem>.toml` |
| `add-intent` | unit, scope, invariant, reason, id, evaluations, decisions | preview, then the appended block | the unit record |
| `add-consumer` | unit, reference, kind, note | preview, then the appended block | the unit record |
| `new-decision` | id, title, driver, decision, approved by, date, status, review after, evidence, assumes, alternatives with the reason of each rejection | preview, then the written record | `regen/decisions/<id>.toml` |
| `deletion-test` | unit | verdict, blast radius and gaps as tables with links | none |
| `context` | unit, save | the bundle and its hash | optional file below `regen/runs/context/` |
| `measures` | none | one row per unit | none |
| `mutate` | unit, maximum, time limit | progress, then killed of planted and the survivors with their diffs | the mutation report |
| `score` | unit, candidate (from a list of the tracked files), base | attempts, tallies, accepted | the run directory |
| `local` | unit, attempts, seed, canary | sessions, attempts, accepted or the reason of the abort | the run directory |
| `compact` | none | table of candidates | none |
| `schema` | kind, write | the schema | optional `regen/schemas/<kind>.json` |
| `explain` | check ID | the explanation | none |
| `example` | kind | the example record | none |
| `gate start` | mutation reports | the survivors found | `gate.toml`, briefs, `.gitignore`, `sealed/` |
| `gate assign`, `gate seal` | none | counts only | files below `sealed/`, `seal.toml` |
| `gate page` | none | a link that opens the page | `gate-<stage>.html` |
| `gate intake` | the answer file | what was taken in | `rating-<stage>.toml`, at the end `verdicts.toml` |
| `gate check` | none | problems, notes, stage reached | none |
| `coding start` | rejected runs | the runs opened | `coding.toml`, briefs, `proposals/` |
| `coding check` | optional run | problems with links | none |
| `coding page` | none | a link that opens the page | `coding-own.html`, `coding-final.html` |
| `coding intake` | the answer file | the summary | `answers-<stage>.toml` |
| agent buttons | none | state and exit only | the proposal files |
| `ui` | | the interface itself; `ui --check` prints the address and serves nothing | none |

Every result page lists the written files, offers one commit button for them and links
the next step.

### Changes to babregen

| kind | items |
|:--|:--|
| new | `ui/` (12 modules), `commands/ui.py`, `_git.py` (moved) |
| changed | `review/gate.py` and `review/coding.py` (`status`, the shared blocking reason, a public rebuild of the page of a stage), `review/page.py` (`STYLE`), `review/formats.py` (a public strict field check for the configuration files), imports of `_git`, the docstring of `cli.py` |
| records | `regen/architecture.toml` of babregen (`ui`, `_git`), a decision record, unit records for `ui.status`, `ui.jobs`, `ui.config` |
| new tests | configuration, project, status (every reason text), server (port 0, cookie, `Host`, `Origin`, policy header), jobs (cancel, restart, one job), commit (temporary repository with a bare remote: only the listed paths, verified after hooks), agents (approval, hidden output), intake (the same file by command and by upload gives the same bytes) |
| changed tests | gate and coding (`status` equals the message of `page`), the test of the moved `_git` |
| documentation | new `docs/ui.qmd`; `docs/commands.qmd` gets `ui`; `docs/review.qmd` (the commit sentence, intake from the browser, origin and port); README, QUICKSTART, CHANGELOG |
| commands | new `babregen ui`; `example` gets the kind `agents`; no other command changes |
| version | 0.3.0 |

### Archives made with 0.2.0

- With babregen 0.2.0 installed, an archive passes `gate check` and `coding check` in
  full. No later version can change that.
- With 0.3.0, both checks end with exit code 0 and one note on the version; the bytes of
  the pages are not compared. A release test on a clone of the tag `mathregen-study-v1`
  pins this.
- 0.3.0 does not rebuild the pages of 0.2.0, and `page` and `intake` refuse such a
  directory. The interface offers only `check` for it. This is not promised and not
  planned.
- The interface adds no file to a review directory and no field to a file of
  `format = 1`.

### The walk through mathregen

Preconditions, set once in a terminal: a fresh branch of babregen-examples that has an
upstream (`git push -u`), and babregen 0.3.0 in `pyproject.toml` and `uv.lock` of
mathregen, committed. With an uncommitted change `mutate` records `dirty = true`, which
the overview calls stale. Person means the person at the browser unless another place is
named.

| # | who | what | result |
|:--|:--|:--|:--|
| 1 | person, terminal | `uv run babregen ui` in `mathregen/` | the server starts, the start page opens |
| 2 | person | ticks the package `mathregen`, saves | the interface writes `regen/ui.toml` |
| 3 | person, then git | presses "Commit and push" | `regen/ui.toml` is committed and pushed |
| 4 | interface | runs `check`, `measures` and the deletion tests for the overview | 2 units, no findings, both regenerable |
| 5 | person | opens `mutate` for `primes`, time limit 5, starts | a job runs one pytest per mutant |
| 6 | interface | shows the report | 28 of 31, survivors M003, M004, M010; the report file |
| 7 | person, then git | commits the report | committed and pushed |
| 8 | person | opens `gate start` with that report | the gate directory with two briefs |
| 9 | operator, terminal | runs the first agent from `BRIEF-first.md` | the first proposal is written; the interface shows "waiting for the operator" and then the stage |
| 10 | operator, terminal | `babregen gate assign DIR` | the assignment is drawn |
| 11 | operator, terminal | runs the second agent from `BRIEF-second.md` | the second proposal is written |
| 12 | operator, terminal | `babregen gate seal DIR` | `seal.toml`; the interface shows the stage "sealed" |
| 13 | person, VS Code and terminal | writes the coding agent commands into `regen/agents.toml` from the template and commits the file; then `babregen ui --approve`, once | the coding agent commands are approved |
| 14 | person, then git | commits and pushes `seal.toml` with `gate.toml`, the briefs and `.gitignore` | the seal is on the upstream |
| 15 | person, interface | presses "build the blind page" | `gate-blind.html` opens in a tab |
| 16 | person | rates the three survivors, presses the download button | `gate-blind-<hash8>.toml` in the download folder |
| 17 | person, interface | chooses that file on the step page | intake writes `rating-blind.toml` |
| 18 | person, then git | commits `rating-blind.toml` with `gate-blind.html` | |
| 19 | person, interface, git | second page: build, rate, download, choose, commit | `rating-second.toml` |
| 20 | person, interface | third page for the drawn mutant (three survivors draw one); the last intake | `rating-third.toml`, `verdicts.toml` |
| 21 | person, then git | commits `rating-third.toml` with its page, `verdicts.toml`, `sealed/` and the removal of `.gitignore` | the gate is complete; `gate check` reports no problem |
| 22 | person | opens `score` for `fibonacci` with `candidates/fibonacci_binet.py` | a job judges the candidate |
| 23 | interface | shows the run | rejected, as in the tutorial; the run directory |
| 24 | person, then git | commits the run directory | |
| 25 | person, interface | opens `coding start` and ticks the rejected run | the coding directory with its briefs |
| 26 | person, interface | builds the first page, answers, downloads, chooses the file | `answers-own.toml` |
| 27 | person, then git | commits `answers-own.toml` with `coding.toml`, the briefs and the page | |
| 28 | person, then agent | presses "Run the proposing agent" | the proposal of the run |
| 29 | interface | runs `coding check` | every quotation matches its file |
| 30 | person, interface | builds the final page, answers, downloads, chooses the file | `answers-final.toml` |
| 31 | person, then git | commits `answers-final.toml` with the final page and the proposal | the coding is complete; `coding check` reports no problem |

The operator of steps 9 to 12 is another person or an agent session (section 12,
decision 3). The operator does not rate and shows nothing to the rater.

The walk needs no model server, because the rejected run comes from a candidate written
by hand. With a model server, step 22 is `local` instead; a rejected run is then not
certain.

## 9. ADR 0001 and "a GUI"

ADR 0001 rejected a GUI or form editor for writing records. Its reasons were that such an
editor does not address wrong names, that it needs a writer that keeps comments, and that
a second interface grows. This interface does not edit existing text: it puts forms in
front of the four commands that create or append, with their previews, and sends every
other edit to VS Code. The first two reasons therefore do not apply. The third does. This
ADR amends section 4 of ADR 0001 and sets a limit: `ui/` stays below 15 % of the lines of
`src/` (18,500 lines today, so about 2,800). After the build the owner raised the limit to
30 % (section 13).

## 10. Stages

The hours are estimates.

| stage | content | coding agent | owner |
|:--|:--|:--|:--|
| 1 | server with the rules of section 6, job store and result pages, start page, pilots, overview (record, check, deletion test), the fast steps `check` to `example`, editor links, commit button | 22 h | 5 h |
| 2 | long jobs as subprocesses, `mutate`, `score`, `local`, results found again, staleness, settings | 12 h | 3 h, with one real run of `local` |
| 3 | `status` in the review modules, gate and coding pages, agent buttons with approval, intake by file chooser | 24 h | 7 h, with a review of the blindness rules |
| 4 | documentation, the walk of section 8 on mathregen, release 0.3.0 | 6 h | 3 h |
| later, if wanted | the page sends its export; a writer for the first architecture record | 6 h and 6 h | 2 h and 1 h |

Stage 1 is usable alone: it covers writing and checking records. Stages 1 and 2 are
realistic for the talk on 2026-12-13. Stage 3 touches the evidence and should not be
hurried for a date; it can be shown only on a fresh directory, since the study of
mathregen was made with 0.2.0.

## 11. Risks and what is left out

Risks:

- The roles of a gate are not enforced. The documentation says that the roles should be
  separated, and every gate page says: "whoever drew and sealed the proposals does not
  rate." The interface has no buttons for the steps of the operator (section 12,
  decision 3), so it does not make that sentence false. One person can still run the
  commands of the operator in a terminal and then rate, and nothing records it.
  Blindness then rests on the interface showing nothing sealed (section 6) and on the
  person not opening `sealed/` in an editor. A process of the same user can read
  `sealed/`, the logs and the launch token.
- An approval covers the text of a command, not what the program does or reads. The
  independence of the second agent rests on its brief, not on enforcement.
- Rewriting history after the first section was opened (rebase, amended commit, squash)
  breaks the evidence. The interface never does it, but cannot prevent it.
- A hook can refuse a commit, and a push can fail. The interface shows the output and
  does not retry.
- The lifetime of the stored answers belongs to the browser. A changed port, or the
  same page opened as a file, hides begun answers.
- Not verified yet, to be pinned by tests in stage 1 or 3: `commit --only` for a
  staged deletion, for `sealed/` as a directory and for an unchanged path; a hook that
  changes the index; the download of a review page under the content
  security policy in Chrome, Firefox and Safari; an ssh key that asks for a passphrase, a signing key that asks for one;
  process groups on Windows; that `check` ignores `regen/ui.toml`.
- The interface is a second surface to maintain. The limit of section 9 is meant to
  catch its growth.

Left out:

- editing source files or records in the browser,
- several projects in one server, access from another machine, user accounts,
- live streaming of logs and notifications,
- a mode in which a rater sees only the review pages,
- continuing a review directory of another babregen version.

## 12. Decisions of the owner

The five open questions of the draft were answered by the owner on 2026-11-30, each as
recommended.

1. Intake. 0.3.0 takes the answers in through the file chooser of the step page. Whether
   a review page shall send its export itself is decided after the interface was used.
2. Agents. A command is approved once on the terminal (`babregen ui --approve`) before
   its button works.
3. Roles. The interface has no buttons for the two gate agents, `assign` and `seal`.
   Another person or an agent session runs them in a terminal, and the interface waits
   and shows the stage. This keeps the sentence of the gate pages and the claim of the
   article. One button "Prepare the gate", with a reworded sentence on the pages, may
   follow as a marked mode for practice and teaching; it is not part of 0.3.0.
4. Order. The overview proposes mutation and gate before regeneration and blocks only on
   real preconditions.
5. Talk. Stages 1 and 2 are built for 2026-12-13, and the further stages as far as they
   get.

## 13. What the build changed

The interface was built on 2026-11-30 on the branch `feat/browser-interface`, in the order of
section 10, each stage followed by an independent review. Sections 1 to 11 are kept as they
were decided, apart from two references to section 12 and the first risk of section 11, which
were brought in line with the decisions of the owner. This section lists where the build
differs, with the reason. Where it says nothing, the build follows the text above.

### Structure (section 3)

- Modules. `ui/` has 17 modules, not 12. `ui/web.py` holds the request, the response and
  the page helpers; `ui/results.py` reads the files that a long command wrote; `ui/reviews.py`
  and `ui/review_pages.py` are the pages of the two human steps; `ui/sections.py` holds the
  commit and push blocks that the result pages and the review pages share; `ui/multipart.py`
  is the strict parser of the one upload. There is no `ui/intake.py`: the intake is a route
  of `review_pages` that hands the uploaded bytes to the existing `intake`. `ui` exports
  `serve` and `check`.
- Routes. A review directory is named by an id, `gate-` or `coding-` and ten hexadecimal
  digits of its path, taken from the list that the overview made; a request never carries
  the path. Routes that the table does not name: `/launch` (the one-time token),
  `/static/style.css` and `/static/ui.js`, `/push/<job-id>`, and `/review/<id>/page`,
  `/commit`, `/push` and `/agent`.
- Jobs. A job can also end as `cancelled`. The preview of a writer and of a long step is a
  job of its own, so it has an address too. The key of a project below the git directory is
  a readable name and a hash of its path in the repository, `root` for a project at the top.
  A lock file allows one server per project, so a second server cannot stop the job of the
  first. A page asks git a bounded number of questions, whatever the number of files.
- Results. `local` chooses its run directory itself, as on the command line; the interface
  finds it as the one new run directory after the job. A run that wrote more than 200 files
  gets no commit button, and the page says so.
- Scripts. The pages carry one script file with the refresh of a running job and the
  comparison of the clocks. There is no script for an upload area: the intake is a plain
  form with a file chooser, and a file cannot be dropped on the page.

### Pages and states (section 4)

- Both kinds of review directory have one more state, `other-version`, for a directory that
  another babregen version started. Its page offers `check` only.
- The review engine got the public functions that the interface needs and nothing else:
  `gate.status` and `coding.status` with the type `ReviewStatus`, `gate.rebuild_pages` and
  `coding.rebuild_page`, `gate.next_stage` and `coding.next_stage`. No message of the engine
  changed and no byte of a review page.
- The overview (0.3.2). Every "next" line of a unit offers a way to take the step. A gate
  that waits for the operator says that the step is taken in a terminal, shows the command
  line of `gate assign` and `gate seal` with the directory, and the overview reloads itself
  every 10 seconds while it waits. A coding in progress is linked from the row of its unit,
  as a gate is. Decision 3 of section 12 is unchanged: the interface still has no button for
  these steps. `tests/test_ui_workflow.py` walks the workflow and looks at these lines.
- A seal that cannot be pushed (0.4.0). The gate asks for a push of `seal.toml` only
  if the branch has an upstream. In a clone of somebody else's repository that push is
  refused for good. The push step therefore has a second button, "Continue without a push":
  it creates a branch without an upstream at the commit of the seal and switches to it. It
  pushes nothing and leaves the old branch and its upstream as they are, and the blind page
  records `pushed = false`. This adds one git action to those of section 6, which were
  commit and push. The texts of the commit step and of a branch without an upstream no
  longer read as if a push were always needed.

### Configuration (section 5)

- `regen/agents.toml` takes the roles `coding-propose` and `coding-check` only. A role of
  the gate is refused with the reason, because no button exists for it (section 12,
  decision 3). The practice mode named in section 6 is not built, so its entries and the
  rules 5 and 6 of the agent buttons that speak of the gate agents have no effect.
- The strict field check of the configuration files lives in `ui/config.py`, not in
  `review/formats.py`.
- The approvals are kept in `babregen/ui-approvals.toml` below the configuration directory
  of the user (`$XDG_CONFIG_HOME`, else `~/.config`). `--approve` refuses to write the file
  inside a repository.

### The server and the evidence (section 6)

- Policy. The pages of the interface have no inline style and no inline script. Their policy
  allows the one style sheet and the one script of the own origin (`style-src 'self';
  script-src 'self'`), which is stricter and simpler than hashes of inline code. A review
  page keeps its inline style and script, because its bytes do not change. It gets a policy
  for its own response, built from the bytes that are served, which allows exactly these two
  by their hashes.
- Push. The commit button never pushes. The push is a second button that lists the commits
  it sends and sends exactly the head that the page showed. On the page of a gate it is
  offered only for the commit of `seal.toml`.
- Commit. The request carries a digest of the files that the page showed, and the commit
  is refused if one of them changed between the page and the press.
- Commit messages are fixed per kind of step: `gate(<unit>): seal`, `gate(<unit>): rating`,
  `gate(<unit>): complete`, `coding: own answers`, `coding: final answers`.
- Approval of an agent command. Rule 3 bound an approval to the repository root, the role
  and the command text. The build binds it also to the program that the first word resolves
  to, and to the content of that program and of every file named as an argument if it lies
  in the project. A script of the repository that changes after the approval therefore
  needs a new approval. The program is resolved once, by one rule, at approval and at run
  time, and exactly that program runs.
- The log of an agent. It is shown on the page of its job once `answers-final.toml` is taken
  in. The part of rule 4 about the gate does not apply, because the gate has no agent
  button.
- `coding check`. The step is refused while a proposal exists and `answers-own.toml` is not
  committed, because its findings can quote a proposal. The command line reads the proposals
  once the own answers are taken in; the interface waits for the commit, as `status` does.
- Intake. The messages of `intake` are shown with "the uploaded file" in the place of the
  path of the temporary file. The temporary file lies below the git directory, is readable
  by the user only and is removed after every intake, also a failed one.
- Clocks. A request cannot measure a difference to the second. The page of a gate warns
  above 2 seconds, the page of a coding above 120.

### Consequences (section 8)

- `coding check` in the interface has no field for a single run. The check of one run is
  what the agent that writes the proposal runs.
- The interface runs on macOS and Linux. Process groups, the lock file and the permissions
  of the files are not built for Windows.
- The walk of section 8 was done on 2026-11-30 on a scratch clone of the demonstrator with
  a scratch upstream, in Chrome: pilots, overview, a real `mutate` of `primes` (28 of 31
  killed, three survivors), the gate to `verdicts.toml`, `score` of the hand-written
  candidate (rejected), the coding to `answers-final.toml` with an approved agent command,
  and `gate check`, `coding check` and `check` without a finding. The proposals and the
  answers were dummy data; no rating of a person was made or simulated in an archive. Step
  13 of the table has to be done in a terminal with the environment of the server.

### The limit of section 9

Section 9 set a limit of 15 % of the lines of `src/` for `ui/`. The built interface, with
all four stages, has 7,079 of 26,324 lines, 26.9 %: 4,732 lines of code, 1,239 lines of
docstrings and 1,108 blank or comment lines. A review named about 300 lines that could be
saved without removing a feature; the fixes of that review used them up, and 15 % is not in
reach without removing stages. The owner decided on 2026-11-30 to keep all four stages and
to raise the limit: `ui/` stays below 30 % of the lines of `src/`.

### Risks (section 11)

Pinned by tests since the build: `commit --only` for a staged deletion, for an unchanged
path and for the sealed files that `.gitignore` names; a hook that refuses, that changes a
file or that changes the message. Checked in a browser: a review page under its policy, its
download and the intake of the downloaded file, in Chrome. Seen on the walk: `check` reports
nothing for `regen/ui.toml` and `regen/agents.toml`. Open:

- Firefox and Safari are not checked.
- A key that asks for a passphrase is not tested. Git cannot ask on a terminal, so the
  commit or the push fails with the output of git.
- A browser sends the cookies of `127.0.0.1` to every port. Another server on this machine
  that the same browser visits can see the session cookie. The interface is made for a
  machine with one user.
- An approved agent command runs with the rights and the environment of the user, without a
  sandbox. A program of the same user could also give an approval through a pseudo
  terminal. The approval protects against a command that arrives with a repository, not
  against a program that already runs as the user.

## 14. A study directory and the template of the model (2026-12-05)

The tutorial of the full workflow showed two limits of the interface of 0.7.0. The step
`local` passed no `--template`, so a run used `chatml` whatever the protocol record fixed.
The steps wrote to the places of section 3, and `babregen report` reads the places of a
study directory (ADR study-report). The machine part of a study therefore had to be typed
in a terminal. The owner asked on 2026-12-05 for both limits to be removed.

### The template (section 5)

`machine.toml` gets two keys in `[local]`, `template` and `reasoning`, with the values that
the command line takes for `--template` and `--reasoning`. They belong to the machine
because they belong to the model, like its identifier and its hash. The step passes a key
that is set and leaves out one that is not. The configuration module may not import a
driver, so it holds the values as constants, and a test compares them with the parser.
The sampling options and the time limits of `local` get no setting: a protocol that
changes them is run in a terminal.

### The study directory (sections 3 and 5)

`regen/ui.toml` gets the key `study`, the name of one directory directly below
`regen/runs/`. Section 5 said that only the interface writes this file. That was never true
for `protocol`, which has no form, and it is not true for `study`: a person sets both in an
editor, and the interface keeps them when it writes the pilots. The value is a name and no
path, and it is none of the directories that the interface fills without a study.

With the key set, the results go to the places that the report reads:

| result | path below the study directory | found again by |
|:--|:--|:--|
| mutation report | `mutation/<unit>[-r<k>].toml` | the files of that directory |
| control (a score run) | `controls/<candidate>[-r<k>]/` | every `run.toml` |
| canary | `canary[-r<k>]/` | every `run.toml` |
| local run | `<unit>-seed<seed>-try<k>/` | every `run.toml` |
| rescored runs | `rescore/<run>/` | every `run.toml` |
| gate | `gate/` | every `gate.toml` |
| coding | `coding/` | every `coding.toml` |

The rule of section 3 stays: nothing is overwritten. A report, a control and a canary get
the suffix `-r<k>`, a run the next `-try<k>`. The report reads one gate, one coding and one
directory of rescored runs, so these three are refused when they exist, instead of a
second directory that no command reads.

Four decisions follow from the layout:

- The candidate of a control may be an untracked Python file of `controls/candidates/` of
  the study. The list is still made by the server from one fixed directory, and a symbolic
  link is left out. The alternative, a commit of the candidates before the controls, would
  give the controls and the runs different base commits.
- `rescore` becomes a step, for a study only. It has no field: the command line is fixed
  by the study directory. Its result page is made from the rescored run records and from
  the exit code of the command. `ui` does not import `study`, so the page does not repeat
  the rule by which the report calls a run reproduced.
- The page of a result of the study says above its commit button that a commit between two
  runs changes the base commit of the later run. The button stays: the person decides.
- The overview gets a section for the study, with the steps and a table of what the study
  holds. The rows of the units keep their rule and show the last result found anywhere,
  except that the reports, the gate and the coding of the study come last and so are the
  ones shown.

Left out: a form for `protocol` and `study`, a step for `babregen report`, and rows of the
units that count the runs of a study. The freeze by a tag and the files that no command
writes stay in a terminal.

## 15. A form for the study, the stages and one commit of the machine part (2026-12-05)

The owner asked on 2026-12-05 for the form that section 14 left out and for an interface
that a beginner can use without the tutorial open beside it. A trial of the machine part
of a study through the pages showed where a person had to know something that no page
said: what a step does, where it writes, which step comes next, when to commit and how
to commit some ninety files that belong to several jobs.

### The form (section 5)

The start page gets a second form with the protocol and the study directory. The
protocol is chosen from the decision records of the project. A value of the file that
is no record stays selectable and is marked as such, so that the form never changes a
value silently. The study directory is typed, because it does not exist yet when it is
named. It is a name and is checked by the rule of section 14. The form writes
`regen/ui.toml` through the same function as the pilots, as a job with a commit button.
A study that is named after the freeze commit has been made needs a second commit before
the first run. The form does not prevent this. The tutorial sets the key before the
freeze.

### The stages of a study (section 4)

The section of the study on the overview becomes a table of eight stages in the order
of a study: controls, mutation analysis, canary, runs, reproduction, commit, gate, and
coding. Each row says what the study holds and names one link. One row is marked as
the next. Three rules decide the links:

- The runs stay the next stage until they are rescored, because the interface does not
  know how many runs the protocol plans. The reproduction is offered from the first run
  on and says that it comes after the last one.
- The reproduction closes the machine part. From then on the controls, the mutation
  analysis and the runs offer no link, and the commit does. A person can still open the
  steps by their address. The table stops proposing them.
- With a study, the line "next:" under a unit is left out for the steps of the study. Two
  proposals with different orders on one page were the main source of doubt in the trial.

The list of every result moves into a closed `details` element below the table.

### The commit of the machine part (section 6)

Section 6 knows two kinds of commit: the files of one job and the files that a review
command reports. A study adds a third. Its machine part is written by many jobs, must be
committed once, and holds files that no job wrote (the candidates of the controls, the
hash of the model file, the log of the test suite). The page `/study/commit` therefore
lists what git reports as new or changed below the study directory, without ignored
files, symbolic links, the directories `gate` and `coding`, and anything below `sealed/`
or `proposals/`. The rest of section 6 holds unchanged: the page shows the files and the
fixed message, the form carries the digest of the list and of the content, and the commit
is refused if the digest of the files on disk differs at the press. The server checks
after the hooks that the commit holds exactly these files.

The list comes from the disk and not from a job. This is acceptable for this one
directory because every file below it is a result of the study by the layout of
section 14. The person also sees the list before the press. No other directory gets such
a page.

### A completed run is not repeated

The step `local` in a study refuses a unit and a seed that have a completed run. Before
this change it wrote `-try2`, which is the name for the repetition of an aborted run and
which the report lists as a deviation. A protocol may name a repetition, as the protocol
of the tutorial does for one seed. The form has a box for this case. The directory
then ends in `-again-try<k>`. The interface does not read the protocol record, so it
cannot check that the record names the repetition. The label of the box says so.

### What a page says

Every step form starts with what the step does and where it writes for this project.
The texts are constants of the step module, one for each step. A test compares their
keys with the steps. The settings page offers the template and the reasoning mode as
lists and says whether `local` has what it needs. The page of a run shows the generator
as the run recorded it. The page of a canary shows the tools offered, the files after
the session and the remotes, which are the three facts that a protocol asks the person to
check. The page of a job is titled by its action and always links back to the overview.
An error page says that nothing was changed and how to go back.

Left out: a step for `babregen report`, a page that writes the files that no command
writes, a check of the settings against the protocol record, and a count of the planned
runs. The freeze by a tag stays in a terminal.

## 16. What the deep check of 2026-12-05 changed

The owner walked a study in the browser as a reader of the tutorial and found the path
unreliable and confusing. Seven review agents then checked the interface slice by slice
and reported about 120 findings, most of them with a failing test. The owner approved
ten decisions. Each subsection below names what changed, the section that it amends,
and the reason.

### The way into the interface (section 6, rule 2)

- The session cookie is `SameSite=Lax` and has a lifetime of 30 days. The launch file
  is a `file://` page, so the request after the redirect of `/launch` is a navigation
  from another site. Chrome and Edge do not send a `Strict` cookie with it, and the
  first page of the default start was "403 No session". `Lax` sends the cookie with a
  navigation only. Rule 3 is what protects a change: a POST with the own origin and
  the form token. A cookie without a lifetime was dropped when the browser quit, which
  locked a person out of a server with a running job.
- A launch address stays valid once, but the running server makes a new one on
  request. A second `babregen ui` for the project asks it by SIGUSR1 and opens or
  prints the new address. Before, the only way to a new session was to stop the
  server, which stops the long job. The lock file says in a third word that the
  server answers the signal, because the signal would end a server of an older
  version. A second start signals only a server that says so.
- The used launch address leads a browser that has a session to the start page.
- The server sets `SO_REUSEADDR` on macOS and Linux. A stopped server leaves closed
  connections that the system keeps for about half a minute, and a restart in that
  time was refused as "port not available" although nothing listened. The option does
  not let two servers share a port on these systems, which a test pins.
- The message of a port that is in use names the command that finds the program and
  says what another port costs (section 5, "The port is fixed for a project"). A start
  with `--port` that differs from the settings says so.
- SIGHUP stops the server like SIGTERM, so that a closed terminal does not leave a long
  job running with nobody who records it. The stop names the job in the terminal, and a
  second Ctrl-C during the stop is ignored.

### The end of a long job (section 6, the rules of a job)

These rules replace "Only exit code 2, a time limit and a crash are failures of a job"
and "After a restart a job without an end is shown as interrupted" where they differ.

- Cancel, a time limit and the stop of the server send the interrupt signal first, the
  terminate signal 5 seconds later and the kill signal 5 seconds after that, each to
  what is left of the job (decision D5). The interrupt signal is what Ctrl-C sends in a
  terminal. `local` records an interrupted run as aborted, and the terminate signal
  does not let it: a cancelled run of a study left a directory without `run.toml`,
  which neither the overview nor `babregen report` counted, while the commit of the
  machine part took its files and the next run was `-try2`.
- `python -m babregen` ends an exception that no command expected with exit code 70.
  Exit code 1 is the answer of a command and also the code of a Python traceback, so a
  crash of `rescore` was shown as the result "at least one run differs". The command
  `babregen` of a terminal keeps its behaviour.
- A command that is no command of babregen, the agent of a coding, fails its job with
  every exit code but 0.
- A collector marks its summary as recorded when the command wrote it about an end
  that is no verdict. The job keeps it: an aborted run has the summary "aborted:
  network" and not the last line of its log.
- A job that was recorded as running when the server starts is interrupted only if its
  command had to be stopped. A command that is gone ended by itself: the job takes the
  result that the files of the command tell (the record of a run, a mutation report),
  or says that its end was not seen.
- The page of a job that was cancelled, interrupted or failed says that nothing is
  taken back and links the form of the same step with the values of the job.

### The plan of a study as data (section 15)

Section 15 says that the interface does not know how many runs the protocol plans.
That stays true for a project without the table `[plan]`. With it the rule is replaced.

- `regen/ui.toml` may hold a table `[plan]` (decision D1): the controls with the unit
  and the expected verdict of each, the units, the seeds, the time limit of `mutate`,
  the attempts of a run and the tries of one unit and seed. The protocol record stays
  the authority in words. The table lives in the tracked file, so it is frozen with
  the tag of the study.
- With the table a stage is counted against the plan and stays the next one until the
  plan is met. The forms of `mutate` and `local` take the limits from it, and a value
  outside the plan is refused in the preview with the name of the plan. Before, a
  form accepted 120 seconds where the protocol said 10, and neither `run.toml` nor
  the report could show it.
- A run records the limit of its attempts as `generator.attempts`. The mutation
  report records its time limit already. `babregen report` lists different limits
  within one study as a deviation.

### The steps of a study (sections 6 and 15)

- A step of a study is taken once (decision D3). A repeated control, mutation report
  or completed canary is refused with the name of the result and the command that
  removes it. The name with `-r2` stays for work without a study. Before, the report
  read both results: a repeated positive control had no expectation, and the
  survivors of a repeated mutation report were counted twice. `babregen report` now
  lists a result with `-r<k>` in an older study as a deviation and reads the
  expectation of a repeated control from the name that it repeats.
- A run is refused before a completed canary, after a control against its
  expectation, after a try that was aborted with a stop class, and once the
  reproduction has begun. The stage of the controls keeps the mark "next" and says
  which control is against its expectation.
- The reproduction is open until every run with a verdict has its rescored copy.
  `babregen rescore --out` no longer refuses a directory that is not empty: a run
  that has its copy is compared and not scored again, so a rescoring that was stopped
  goes on and a rescored run is still never overwritten. Before, "1 of 3 runs
  rescored" closed the machine part and no page offered the rest.
- A result of the study has no commit button (decision D4). Its page links the commit
  of the machine part, which is refused before the reproduction is complete. The
  note above the button did not keep a press from moving the base commit of the next
  result.
- The gate and the coding of a study are offered and accepted only after the commit
  of the machine part, because their commits would move the base commit of a later
  run. The coding of a study lists its rejected runs only. A control is no run:
  coded controls gave a recommendation of priority high about the generator "for 2
  rejected runs of an unknown unit".
- The operator steps of a gate keep "no button" (decision D2, section 12). Where the
  study directory holds the script `operate_gate.sh`, the stage of the gate shows the
  command line of the script and no link "start the gate". The link started a gate
  that then had no next action in the browser, and it carried the mark "next". The
  script prints no verdict, so the rater may start it. The step `gate-start` stays
  for a gate outside a study and for a study without the script.
- The machine part is everything below the study directory but the gate, the coding,
  a practice coding, the figures, the report `REPORT.*` and a run directory without
  a `run.toml`. The practice coding and the report brought the commit of the machine
  part back as the next stage.

### The gate and the coding on their pages (sections 6 and 12)

- A file of a review directory is committed once (finding F6, decision D7). A committed
  file of the commit lists that differs now is never offered for a commit: the page
  shows the problem in place of the next step, and the button answers 409. Before, a
  blind rating that was changed after the second page showed the proposals was offered
  as the next step "commit the rating". `gate check` and `coding check` now report a
  seal, a rating or an answers file that more than one commit changed, on both paths.
- Every commit list names the files of the start again (commit rule 4). `gate seal` and
  `coding intake` name one file for the commit in a terminal, and the files of the
  start were in the first list only, so a mixed path ended "complete" with `gate.toml`
  and the briefs untracked.
- The check of a coding is offered once `answers-own.toml` is committed and unchanged.
  The rule read the field of the status that speaks of the file of the next step, so
  the check was refused after the final answers were taken in, and for a coding of
  another version for good.
- A coding without a proposal is finished after its first stage and is shown so: no
  wait for an agent, no reload, no error, and the label "finished" on the overview.
- An agent command is started by the path as it was found. The approval stays bound
  to the resolved file. The resolved path of the `python` of a virtual environment
  is the base interpreter, which does not know the environment.
- The page of a failed agent job names its log files and who may read them. The
  output stays hidden in the browser.
- The refusal of a page file that is not the rebuild names the file and the command
  that removes it. The job of a commit, a push or a new branch of a directory links
  back to the directory.
- A gate before its blind rating whose branch names an upstream that git cannot read
  says so. The status has no answer on the push then, and the page said nothing.

### What a page survives and counts (sections 6 and 15)

- The stage of a gate of a study never links "start the gate" (decision D2 in full).
  Without the script of the operator it shows `babregen gate start` with the reports
  that have survivors.
- The counter "not committed" is one number on every page: what `git status` lists
  below the project. Before, the bar counted the files that a job of the interface
  wrote and the row of the study counted by git, so one page showed 0 and 2.
- A damaged `regen/ui.toml` or `machine.toml` stops only the page that needs it. The
  bar says that the file cannot be read, the settings page shows the reason above an
  empty form, and the message of a refusal names the file below the project and says
  to correct it and reload.
- The settings take the endpoint by the rule of the step `local`, so that a wrong
  address is refused before it is saved. A refused form keeps what was typed.
- `regen/ui.toml` is not written if nothing changes.
- A run record that has not the shape of a run is listed with the files that cannot
  be read. A study that lacks something that no stage still brings is not called
  done: the section lists the gaps. A removed file of the machine part counts as a
  change.
- In the row of a unit a canary, a rescored copy, a control and a practice coding
  are no run of the unit. An aborted run and a rejected run without a coding keep the
  row open.
- A refusal for a browser without a session links nothing. A link whose address holds
  a control character is shown as text. A connection that the browser drops prints
  nothing.

### The records of the interface (section 14)

Three modules of the interface had no unit record: the server, the rules of the review
pages and the route table. They hold the decisions that the deep check changed, so each
has a record now, with the tests of those decisions as its evaluations.

- `ui.server`: the launch address, the session and the form token, the port and the
  lock of the project, the stop of the server.
- `ui.reviews`: the two paths leave the same files, a committed file is no step, the
  files of the start are in every commit list, and the dead ends of the pages.
- `ui.routes`: the settings page, a damaged or hand-written configuration file, the
  overview and the commit of the machine part.

`babregen check` reads 29 units.

### One guided page for the study (section 15, decision D8)

The overview shows a study as a table of stages with a link in each row. The walk of
2026-12-05 showed that this allows a study and does not lead through it: most states
offered several ways on, the forms opened empty, every step opened a new tab, and the
terminal steps between two browser steps stood on no page.

The page "Study" (`/study`) shows one next action. `babregen.ui.guide.next_action`
decides it from the stages and facts of `ui.status`, the plan of `regen/ui.toml`, the
settings and the running job. The action carries who acts and where, its words, and
either the address of a form with its values or a command line. It never has both a
button and a second way of equal weight.

- The link of an action opens in the same tab, and the result page of a step of the
  study links back with the action that is next now.
- A control against its expectation and a record that cannot be read are an action
  "Stop" without a button.
- The steps of the operator stay without a button (section 12). The action shows the
  command of the stage "gate".
- A repetition that the protocol names and the plan does not count is linked below the
  button of the reproduction, before the first copy exists.
- The overview keeps its section of the study and links the page above its tables.
- The word "next" belongs to the one action. The stage at which the study stands
  carries the mark "here", on the page and on the overview, and the notes below an
  operator command speak of the page and not of a row.
- A refused answers file is followed by the action: open the page of the directory
  again, export the answers from it and upload that file (finding R4-14).
- A control of the plan may name the source of its candidate, `module` or `docstring`
  (walk of the owner of 2026-12-06). The page had asked to "write the candidate" of a
  positive control, which is a copy of the module, and named no command. With a source
  the action is a button: a page shows each file, and its button writes them. The file
  is what `git show HEAD:<module>` and `ast.get_docstring` give in a terminal, taken
  from HEAD, which is the commit that a control is judged against, and never from the
  working tree. A file that exists is not replaced. This is the one place where the
  interface writes a file of the evidence that no command of babregen writes. A
  control without a source stays an action for a terminal, and that action names
  every missing file.
- The command of the operator script is shown with a first line that sets `PROPOSER`
  to the model of the settings of this machine (walk of the owner of 2026-12-06: a new
  terminal had no such variable, and the page did not say how to set it). The note
  says to change the line if the protocol names another proposer. The command itself
  keeps the variable, so the two lines are what the tutorial types.
- The plan may list the files of the setup in its key `setup` (walk of the owner of
  2026-12-06: the listing of the hash file and the test log was skipped twice, and the
  machine part was committed without them). While one is missing and the study has no
  canary and no run, the first action is to write them, in a terminal, with the
  commands on the page. The interface does not write them itself: the hash is computed
  from the model file, whose place the interface does not know, and the test suite
  runs as the user runs it. A study that has begun is not asked, because a late file
  is no evidence of a setup before the runs.

The module has the record `ui.guide`. `babregen check` reads 30 units.

## 17. The plan is written by a command, and it names its repetitions (2026-12-06)

The owner followed the setup page with 0.9.0 and asked why a reader types the table
`[plan]`, about 45 lines, into `regen/ui.toml` with an editor, and edits two more lines
there by hand. Section 5 says of this file "Only the interface writes it". The tutorial
contradicted that sentence from 0.8.0 on, when the key `study` came, because the
terminal path had no command for the file.

### Who writes regen/ui.toml (section 5)

The sentence of section 5 changes to: `regen/ui.toml` is written by the interface and
by the command `babregen plan`, through one function (`ui.config.write_ui`). No reader
of the tutorial edits it.

- `babregen plan` without an argument prints the protocol record, the study directory
  and the plan in words. It writes nothing.
- `babregen plan FILE --protocol ID --study NAME` writes the three values and keeps the
  pilots. Each of the three may be left out and is then kept. `FILE` is a plan file:
  TOML with the one table `[plan]`, as it stands in `regen/ui.toml`, or `-` for
  standard input.
- The plan is read as strictly as `regen/ui.toml`. Beyond that the command refuses a
  unit that has no unit record and a protocol record that does not exist. The hand
  edit had neither check.
- The protocol record stays the authority in words. The command cannot derive the plan
  from prose, so it prints the plan in words after the write, for the person to compare
  with the clauses, and its last line says so.
- A call that changes nothing does not write the file, as on the start page.

`regen/agents.toml` is not written by a command. Section 5 stays: only a person writes
it. The rule protects against a command that a repository brings with it, and the
protection is the approval in a terminal, not the typing. The examples repository
therefore offers the file as a template that the reader copies and approves.

### The repetition of a completed run (section 15)

Section 15 says that a completed run is not repeated, and that the form has a tick for
the one repetition that a protocol names. The plan had no key for it. The page "Study"
therefore counted ten runs where the protocol of the tutorial plans eleven, led on to
the reproduction after the tenth, and left the eleventh to a link below the button and
to the text of the tutorial.

- The plan may hold `[[plan.repetitions]]`, each with `unit` and `seed`. A repetition
  must repeat a run of the plan, and none is named twice.
- The repetitions come after the runs and are counted with them ("run 11 of 11: the
  repetition of ..."). The action opens the form of `local` with the unit, the seed
  and the tick.
- A completed run in a directory named `-again-try<k>` counts as a repetition and not
  as the first run of its unit and seed.
- With a plan that names repetitions, the tick is refused for any other run. A plan
  without the key leaves the tick to the person, as before, and the reproduction
  keeps its second link.
- `babregen report` still lists two completed runs of one unit and seed under its
  deviations. The report does not read `regen/ui.toml`. The page says so.

`babregen check` reads 30 units.

## 18. The commands keep the order of a study as well (2026-12-06)

The owner followed the terminal page with 0.10.0, from the clone to the report. One step
was left out: the commit of the machine part. It stood in a listing of its own below a
folded note. The gate and the coding commit only their own files, so the controls, the
mutation analysis, the canary, the runs and the reproduction stayed untracked to the end
of the study. Only the last check of the page showed it.

Section 15 gives this order to the interface: its steps `gate start` and `coding start`
are refused until the machine part is reproduced and committed. The commands of the same
name had no such rule. The owner approved the same refusal for them on 2026-12-06.

- `babregen gate start DIR ...` and `babregen coding start DIR ...` are refused with exit
  code 2 if `regen/ui.toml` names a study, `DIR` lies inside the study directory, and the
  machine part of the study is open. Nothing is written.
- The interface and the commands ask one function, `ui.status.reviews_wait`. It answers
  "runs" until a run has a verdict and every run with a verdict has its rescored copy,
  then "commit" while a file of the machine part is new or changed against `HEAD`.
- The message of the command names what to type: `babregen rescore` with the study
  directory in the first case, `git add` with the study directory and `git commit` in
  the second.
- A practice coding below the study directory is asked as well. A directory outside the
  study directory, and a project without a study, are not asked: the order is a rule of
  a study, and the study is the one that `regen/ui.toml` names.
- Only the start is asked. The later steps of a gate and of a coding belong to a
  directory that exists, and their checks verify the order of their own commits.
- No option turns the rule off. The way past it is the commit that it asks for.

The tutorial also joins the check of the records and the commit of the machine part in
one command, so that a reader who types the check has the commit.
