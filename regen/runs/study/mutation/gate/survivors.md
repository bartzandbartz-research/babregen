# Surviving mutants at v0.1.0

## babregen.context M072

- file: `src/babregen/context.py`, line 192 (marked `>` below)
- operator: `constant`
- original: `False`
- mutated: `True`
- evaluations that did not notice it: tests/test_regen_eval_context.py

```
   189  def _join(blocks: list[tuple[str, bool]]) -> str:
   190      """Join stubs: assignments that follow each other by a newline, all else by two blank lines."""
   191      text = ""
>  192      previous = False
   193      for index, (source, assigned) in enumerate(blocks):
   194          if index:
   195              text += "\n" if assigned and previous else "\n\n\n"
   196          text += source
   197          previous = assigned
   198      return text + "\n"
```

## babregen.context M086

- file: `src/babregen/context.py`, line 214 (marked `>` below)
- operator: `raise`
- original: `raise FileNotFoundError(f"depends_on entry '{entry}': module '{entr...`
- mutated: `pass`
- evaluations that did not notice it: tests/test_regen_eval_context.py

```
   201  def _locate_entry(spec: RegenSpec, entry: str) -> tuple[Path, str, str | None]:
   202      """The file, the module and the name (or ``None``) that a ``depends_on`` entry denotes."""
   203      arch = spec.architecture
   204  
   205      def module_file(name: str) -> Path | None:
   206          path = spec.root / module_path(spec.root, arch.source_dir, arch.package, name)
   207          return path if path.is_file() else None
   208  
   209      path, module, name = module_file(entry), entry, None
   210      if path is None and "." in entry:
   211          module, _, name = entry.rpartition(".")
   212          path = module_file(module)
   213          if path is None:
>  214              raise FileNotFoundError(
   215                  f"depends_on entry '{entry}': module '{entry}' does not exist, "
   216                  f"and neither does module '{module}'"
   217              )
   218      if path is None:
   219          raise FileNotFoundError(
   220              f"depends_on entry '{entry}': module '{entry}' does not exist"
   221          )
   222      return path, module, name
```
