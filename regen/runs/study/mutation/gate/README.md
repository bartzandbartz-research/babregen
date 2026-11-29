# Gate on the surviving mutants (clause 6 of study-protocol)

Two mutants of `babregen.context` survived at the tag `v0.1.0`: M072 and M086. The other
four units have no survivor. `survivors.md` shows both with their source lines.

Order of the steps and who does them:

| step | who | command | writes |
|:--|:--|:--|:--|
| 1 | operator | `python3 gate.py prepare DIR` | `survivors.toml`, `survivors.md` |
| 2 | first agent | `brief-first-agent.md` | `sealed/first.toml` |
| 3 | operator | `python3 gate.py assign` | `sealed/assignment.toml` |
| 4 | second agent | `brief-second-agent.md` | `sealed/second.toml` |
| 5 | operator | `python3 gate.py seal`, then commit and push `key.sha256` | `sealed/key.toml`, `sealed/shown.toml`, `key.sha256` |
| 6 | author | `python3 gate.py blind` | `rating-blind.toml` |
| 7 | author | `python3 gate.py second` | `rating-second.toml` |
| 8 | author | `python3 gate.py reveal` | `rating-third.toml`, `verdicts-context.toml` |

`sealed/` is ignored by git until the session has ended, and nobody opens a file in it
before step 8: the operator runs steps 3 and 5 without reading their output files, and
the scripts print counts only. After step 8 the operator removes the line `sealed/` from
`.gitignore` and commits the directory with the ratings.

The script draws with the random source of the operating system (`secrets`). A rating is
appended with its time when it is typed and confirmed, and a rating on file is never
asked again or changed. `gate.py` writes no rating that was not typed at its prompt.

This directory was prepared on the branch `gate/v2`, which descends from `v0.1.0` and
touches nothing outside `regen/runs/`. It is merged into `archive/v2` with the run archive.
