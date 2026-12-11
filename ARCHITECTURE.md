# Sage category mypy plugin architecture

Source revision: [`2b46274d308f440b787c04170deee0b8d725a6a2`](https://github.com/dzackgarza/sagemath-mypy-plugin/tree/2b46274d308f440b787c04170deee0b8d725a6a2) · inspected 2026-12-11. This describes the implemented source at that revision.

[Browse diagrams](docs/architecture/README.md) · [Machine-readable model](docs/architecture/model.json) · [Source ownership census](docs/architecture/source-files.csv)

## Implemented boundary and entrypoints

The installed package is `sage_mypy_category_plugin`. Mypy loads `plugin.plugin(version)`, which returns `SageCategoryProjectionPlugin`. The plugin consumes runtime-derived or compiler-declared provider projections and modifies mypy `TypeInfo` objects; the repository also exposes the developer CLI `python -m sage_mypy_category_plugin.resolver`. Python imports execute in the Sage-enabled mypy/resolver process. There is no separate projection daemon. [Plugin entrypoint](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L852), [resolver CLI](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/resolver.py#L864), [distribution](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/pyproject.toml).

## Semantic subsystems

| Model element | Implemented responsibility | Evidence |
|---|---|---|
| `project.plugin` | Reads the INI section, prepares/reuses the manifest, selects provider hooks, installs runtime MROs or declared forwarding/promotions, analyzes declared aliases, specializes category-call return types, reports dependency/config data to mypy, and optionally appends trace events. | [`SageCategoryProjectionPlugin`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L51) |
| `project.resolver` | Discovers requested categories/packages, combines runtime and declared projections, records concrete-parent/element surfaces and external signature provenance, hashes participating source modules, and writes a validated manifest. | [`resolve_projection_manifest`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/resolver.py#L45), [CLI](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/resolver.py#L602) |
| `project.oracle` | Samples live Sage categories and concrete parents; traces named-class construction; maps runtime classes/bases/MROs to written provider classes across parent, element, subcategory, morphism and homset roles; records method, ambiguity and unsupported-provider information. | [`provider_projections_for_categories`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/oracle.py#L143), [projection construction](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/oracle.py#L592), [named-class interception](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/oracle.py#L1225) |
| `project.declared` | Finds a configured package's structurally declared compiler and reads its inheritance, subtyping and alias declarations. It keeps ordinary Python runtime bases distinct from the compiler relation and linearizes the latter for forwarding. Accessor discovery checks declared return types before invocation. | [`compiler_in`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/declared.py#L58), [`declared_projections`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/declared.py#L105), [accessor checks](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/declared.py#L237) |
| `project.discovery` | Resolves an importable module prefix and then nested attributes without a consumer-specific namespace table. Missing requested prefixes are distinguished from missing dependencies raised within an import. | [`import_module_and_qualname`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/imports.py#L19) |
| `project.manifest` | Pydantic record types and JSON persistence for provider projections, roles, source fingerprints, concrete parents, named-class traces, external signature sources and aliases. Validation checks names, uniqueness, reference closure, graph consistency, source coverage and supported mypy interval; digest properties describe semantic/source inputs. | [record schema](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/projection.py), [`ProjectionManifest`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/manifest.py#L152) |
| `project.tests` | Runtime-oracle, projection, manifest, resolver CLI, lifecycle, alias and behavior tests, including mypy on/off and valid/invalid source cases; contract tests inspect repository tooling. | [lifecycle test](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/tests/test_production_lifecycle.py), [behavior matrix](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/tests/test_behavior_matrix.py), [manifest tests](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/tests/test_manifest.py) |
| `project.fixtures` | Written local-wrapper category/provider graphs and consumer snippets supply observable runtime and static-analysis inputs to the tests. These are test code, separate from installed plugin implementation. | [fixture tree](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/tests/fixtures/) |
| `project.consumer` | Standalone structural canary creates config and a negative probe, invokes `mypy.build`, compares the resulting provider `TypeInfo` objects with the generated manifest and writes JSON/Markdown results. Its consumer package is explicitly selected in this developer tool. Stored results are excluded as evidence. | [`main`](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/devtools/consumer_structural_canary.py#L93), [TypeInfo checks](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/devtools/consumer_structural_canary.py#L382) |
| `project.tooling` | Setuptools package selection, exact mypy 2.0.0 dependency, Pydantic/packaging dependencies, optional Sage stub sidecar, Sage-Python recipes, typecheck/test/release commands and editor configuration. | [packaging](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/pyproject.toml), [recipes](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/justfile) |

## Projection flows

**Configured startup and cache.** A missing plugin section produces a passthrough instance with no projections. A present section requires `packages`; `roles` defaults to parent and may select any of the six declared roles. `_generate_and_cache` uses the configured cache directory or `.mypy_cache/sage-category-plugin`, reads `projection-manifest.json` when present, and accepts it after Pydantic validation and per-source mtime/SHA-256 checks. A miss causes discovery, resolution and manifest writing. The plugin then reloads the manifest, validates source metadata and stores its byte digest. [Configuration](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L572), [cache lifecycle](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L694).

**Runtime oracle.** The resolver obtains live category samples and optional concrete parents. The oracle temporarily replaces `Category._make_named_class`, delegates to the original method, records resulting classes, and restores the original in `finally`. It invalidates named-class cache entries when recomputation is required. Role-specific maps distinguish projected providers, source classes, unprojected runtime classes and incompatible samples. The resulting records preserve the actual runtime bases/MRO alongside their static provider projection. [Sampling](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/oracle.py#L143), [runtime-to-provider projection](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/oracle.py#L592), [restored interception](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/oracle.py#L1225).

**Declared compiler.** The reporting protocol supplies inheritance/subtyping/alias relations. The resolver combines declarations with runtime category, role-owner and concrete-parent projections, labels the aggregate `declared_compiler` or `hybrid`, and records compiler/source modules. This path is implemented alongside the runtime oracle; its declared relation does not assert Python inheritance. [Protocol discovery](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/declared.py#L58), [hybrid resolver branch](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/resolver.py#L63).

**Mypy installation.** A provider full name selects `_customize_provider_mro`. Missing symbols defer until later semantic-analysis passes; strict mode reports missing final symbols. Runtime records replace `TypeInfo.bases` and `mro` and install receiver-visible surfaces. Declared records use `_promote` plus forwarded method symbols after the final iteration. Alias hooks resolve the written target declaration while preserving annotation arguments. The category-call hook checks which class actually defines `__call__` before selecting a projected parent return type. [Hooks](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L83), [MRO/forwarding split](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L232), [receiver surface](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/plugin.py#L460).

## State, dependencies and distribution

The manifest JSON and optional append-only JSONL hook trace are plugin-owned disk outputs; mypy owns its separate analysis cache. Runtime maps, sampled classes, traces and `TypeInfo` edits are process-local. Imported consumer packages and installed Sage supply the objects and declared compilers being inspected. Static source signatures and optional `sage-stubs` remain separate dependencies; production initialization writes a projection manifest, not a generated stub package. The optional sidecar dependency is declared at the `sage-stubs@main` Git ref in this snapshot. The developer canary creates disposable config/probe/cache paths and can write result artifacts, but those existing artifacts were not consulted for this map. [Persistence](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/manifest.py#L805), [source fingerprints](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/sage_mypy_category_plugin/resolver.py#L840), [dependency declaration](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/pyproject.toml), [canary outputs](https://github.com/dzackgarza/sagemath-mypy-plugin/blob/2b46274d308f440b787c04170deee0b8d725a6a2/devtools/consumer_structural_canary.py#L499).

## Source-tree coverage

The pinned Git tree contains **115 tracked entries**. The [source census](docs/architecture/source-files.csv) assigns **102 implementation, configuration, build, and test files** to model elements; **13 entries** are classified below. Git blob IDs and byte counts identify the inspected snapshot. File classification checks ownership coverage; it does not assert that every line of every file was semantically read.

| Source role | Files |
|---|---:|
| configuration | 6 |
| implementation | 8 |
| test | 87 |
| tooling | 1 |

| Owning model element | Census files |
|---|---:|
| `project.consumer` | 1 |
| `project.declared` | 1 |
| `project.discovery` | 1 |
| `project.fixtures` | 63 |
| `project.manifest` | 2 |
| `project.oracle` | 1 |
| `project.plugin` | 2 |
| `project.resolver` | 1 |
| `project.tests` | 24 |
| `project.tooling` | 6 |

The following counts concern excluded entries within the named prefixes or exact root paths. Implementation files under the same prefix remain in the census. These exclusions do not omit implementation based on a generic filename filter.

| Prefix or exact path | Excluded entries | Classification |
|---|---:|---|
| `.agents/` | 2 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `.serena/` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `AGENTS.md` | 1 | Repository instructions or narrative documentation |
| `CONTRACT.md` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `GOAL-COMPLETE.md` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `GOALS.md` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `HANDOFF.md` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `MINIMAL_STUB_CONTRACT.md` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `README.md` | 1 | Repository instructions or narrative documentation |
| `SPEC.md` | 1 | Narrative/reference text or stored data; implementation/configuration files are retained separately |
| `artifacts/` | 2 | Stored outputs, investigation records, or non-executable metadata; not used as architecture evidence |

## Regenerating the standard model exports

The canonical model is [model.c4](docs/architecture/model.c4). [Rendered views](docs/architecture/README.md) and [native model JSON](docs/architecture/model.json) are generated by LikeC4 1.61.1. From the repository root, with Node >=22.23.3:

```sh
npx --yes likec4@1.61.1 validate --max-warnings 0 docs/architecture
npx --yes likec4@1.61.1 export markdown docs/architecture
npx --yes likec4@1.61.1 export json --pretty --skip-layout -o docs/architecture/model.json docs/architecture
```

The model was validated and both exports were regenerated. This documentation change does not execute mathematical workloads or claim runtime test results.
