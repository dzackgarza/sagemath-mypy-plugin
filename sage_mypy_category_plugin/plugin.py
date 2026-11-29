from __future__ import annotations

import json
import sys
from configparser import ConfigParser
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Callable

from mypy.errors import CompileError
from mypy.nodes import (
    Decorator,
    FuncDef,
    MypyFile,
    OverloadedFuncDef,
    PlaceholderNode,
    SymbolTableNode,
    TypeAlias,
    TypeInfo,
)
from mypy.options import Options
from mypy.plugin import AnalyzeTypeContext, ClassDefContext, MethodContext, Plugin, ReportConfigContext
from mypy.typeanal import TypeAnalyser
from mypy.types import Instance, Type, get_proper_type
from pydantic import ValidationError
from sage.categories.category import Category as _SageCategory

from sage_mypy_category_plugin.manifest import (
    ProjectionManifest,
    SourceModuleRecord,
    load_manifest,
    write_manifest,
)
from sage_mypy_category_plugin.projection import ProviderProjection, ProviderRole

CONFIG_SECTION = "sage-mypy-category-plugin"
MYPY_OBJECT = "builtins.object"
SAGE_PARENT = "sage.structure.parent.Parent"
RECEIVER_SURFACE_METADATA = "sage_category_receiver_surface"
SAGE_CATEGORY = f"{_SageCategory.__module__}.{_SageCategory.__qualname__}"
MYPY_DEP_PRIORITY = 10
IGNORED_FORWARDED_METHODS = frozenset(
    {"__class__", "__dict__", "__doc__", "__init__", "__module__", "__weakref__"}
)

DEFAULT_CACHE_DIR = ".mypy_cache/sage-category-plugin"
DEFAULT_ROLES: tuple[ProviderRole, ...] = ("parent",)


@dataclass(frozen=True)
class PluginConfig:
    packages: tuple[str, ...] = ()
    roles: tuple[ProviderRole, ...] = DEFAULT_ROLES
    cache_dir: Path | None = None
    strict: bool = False
    trace_path: Path | None = None


class SageCategoryProjectionPlugin(Plugin):
    def __init__(self, options: Options) -> None:
        super().__init__(options)
        config = _read_plugin_config(options)

        if not config.packages:
            self._strict = config.strict
            self._manifest = ProjectionManifest.model_construct(
                projections=(), source_modules=[]
            )
            self._manifest_path: Path | None = None
            self._manifest_digest = ""
            self._projection_by_provider: dict[str, ProviderProjection] = {}
            self._source_modules: tuple[str, ...] = ()
            self._trace_path = config.trace_path
            return

        self._strict = config.strict
        self._trace_path = config.trace_path
        self._manifest, self._manifest_path = _generate_and_cache(config)
        self._manifest = load_manifest(self._manifest_path)

        _validate_source_module_metadata(self._manifest.source_modules)
        self._manifest_digest = sha256(self._manifest_path.read_bytes()).hexdigest()
        self._projection_by_provider = self._manifest.projection_by_provider
        self._source_modules = tuple(
            record.module for record in self._manifest.source_modules
        )

    def get_customize_class_mro_hook(
        self,
        fullname: str,
    ) -> Callable[[ClassDefContext], None] | None:
        if fullname not in self._projection_by_provider:
            return None
        self._trace_projection_hook(
            "hook_selected",
            fullname,
            projection=self._projection_by_provider[fullname],
        )
        return self._customize_provider_mro

    def get_type_analyze_hook(self, fullname: str) -> Callable[[AnalyzeTypeContext], Type] | None:
        """Analyze a reported role alias using its declaration and original arguments.

        Native aliases keep native semantics. Projected declarations may inherit
        written role containers, so use mypy's member lookup. An incomplete
        reference causes mypy to reanalyze the original annotation later.
        """
        target = self._manifest.type_aliases.get(fullname)
        if target is None:
            return None
        symbol = self.lookup_fully_qualified(fullname)
        if symbol is not None and isinstance(symbol.node, TypeAlias):
            return None

        def analyze_alias(ctx: AnalyzeTypeContext) -> Type:
            assert isinstance(ctx.api, TypeAnalyser)
            owner, _, member = target.rpartition(".")
            owner_symbol = self.lookup_fully_qualified(owner)
            if owner_symbol is not None and isinstance(owner_symbol.node, TypeInfo):
                symbol = owner_symbol.node.get(member)
            else:
                symbol = self.lookup_fully_qualified(target)
            if symbol is None or not isinstance(symbol.node, TypeInfo):
                unresolved = symbol if symbol is not None else owner_symbol
                if (
                    not ctx.api.api.final_iteration
                    and (
                        (
                            unresolved is not None
                            and isinstance(unresolved.node, PlaceholderNode)
                            and unresolved.node.becomes_typeinfo
                        )
                        or ctx.api.api.is_incomplete_namespace(owner)
                        or ctx.api.api.is_incomplete_namespace(
                            _provider_module(target, source_modules=self._source_modules)
                        )
                    )
                ):
                    ctx.api.api.record_incomplete_ref()
                    return ctx.type
                raise CompileError([f"Compiler type alias {fullname!r} references missing declaration {target!r}"])
            return ctx.api.analyze_type_with_type_info(
                symbol.node, ctx.type.args, ctx.context, ctx.type.empty_tuple_index
            )

        return analyze_alias

    def get_method_hook(
        self,
        fullname: str,
    ) -> Callable[[MethodContext], Type] | None:
        """Type `C(data)` as an object of the category `C`.

        `Category.__call__` constructs an object of the category, an instance
        of `C.parent_class`, whose methods the parent provider of `C` projects.
        The sidecar stub can only say `SageObject`. GOALS.md Suppression
        Registry records this hook under CONTRACT.md BP7. Mypy names the method
        after the receiver's class; the callback checks its actual definition.
        """
        if not fullname.endswith(".__call__"):
            return None
        return self._category_call_type

    def _category_call_type(self, ctx: MethodContext) -> Type:
        receiver = get_proper_type(ctx.type)
        if not isinstance(receiver, Instance):
            return ctx.default_return_type
        defining_info = next(
            (info for info in receiver.type.mro if "__call__" in info.names), None
        )
        if defining_info is None or defining_info.fullname != SAGE_CATEGORY:
            return ctx.default_return_type
        for category_info in receiver.type.mro:
            symbol = category_info.names.get("ParentMethods")
            if symbol is None or not isinstance(symbol.node, TypeInfo):
                continue
            projection = self._projection_by_provider.get(symbol.node.fullname)
            if projection is not None and projection.role == "parent":
                return Instance(symbol.node, [])
        return ctx.default_return_type

    def get_additional_deps(self, file: MypyFile) -> list[tuple[int, str, int]]:
        provider_module = file.fullname
        dependent_modules = {
            _provider_module(
                base_fullname,
                source_modules=self._source_modules,
            )
            for projection in self._manifest.projections
            if _provider_module(
                projection.provider,
                source_modules=self._source_modules,
            )
            == provider_module
            for base_fullname in (
                *projection.provider_bases,
                *projection.provider_mro,
                *projection.promoted_bases,
            )
            if _provider_module(
                base_fullname,
                source_modules=self._source_modules,
            )
            != provider_module
        }
        dependent_modules.update(
            _provider_module(target, source_modules=self._source_modules)
            for alias, target in self._manifest.type_aliases.items()
            if _provider_module(alias, source_modules=self._source_modules) == provider_module
            and _provider_module(target, source_modules=self._source_modules) != provider_module
        )
        return [
            (MYPY_DEP_PRIORITY, module_name, -1)
            for module_name in sorted(dependent_modules)
        ]

    def report_config_data(self, ctx: ReportConfigContext) -> dict[str, str]:
        if self._manifest_path is None:
            return {"passthrough": "true"}
        return {
            "manifest_path": str(self._manifest_path),
            "manifest_digest": self._manifest_digest,
            "manifest_projection_oracle": self._manifest.projection_oracle,
            "manifest_semantic_projection_digest": (
                self._manifest.semantic_projection_digest
            ),
            "manifest_plugin_schema_version": self._manifest.plugin_schema_version,
            "manifest_sage_version": self._manifest.sage_version,
            "manifest_sage_git_revision": self._manifest.sage_git_revision or "",
            "manifest_mypy_min_version": self._manifest.mypy_min_version,
            "manifest_mypy_max_version": self._manifest.mypy_max_version,
            "manifest_source_module_digest": self._manifest.source_module_digest,
        }

    def _customize_provider_mro(self, ctx: ClassDefContext) -> None:
        info = ctx.cls.info
        projection = self._projection_by_provider[info.fullname]
        self._trace_projection_hook(
            "hook_entered",
            info.fullname,
            projection=projection,
            ctx=ctx,
        )
        base_infos = _lookup_provider_bases(ctx, projection, strict=self._strict)
        if base_infos is None:
            self._trace_projection_hook(
                "hook_deferred_or_missing",
                info.fullname,
                projection=projection,
                ctx=ctx,
                projection_field="provider_bases",
                missing=_missing_typeinfo_names(ctx, projection.provider_bases),
            )
            return

        mro_infos = _lookup_provider_mro(ctx, projection, strict=self._strict)
        if mro_infos is None:
            missing_mro = _missing_typeinfo_names(ctx, projection.provider_mro)
            self._trace_projection_hook(
                "hook_deferred_or_missing",
                info.fullname,
                projection=projection,
                ctx=ctx,
                projection_field="provider_mro",
                missing=missing_mro,
            )
            return
        if projection.projection_oracle == "sage_runtime":
            object_info = _lookup_typeinfo(ctx, MYPY_OBJECT)
            if object_info is None:
                return
            info.bases = [Instance(base_info, []) for base_info in base_infos]
            info.mro = [*mro_infos, object_info]
            if _is_source_projection(
                projection,
                source_modules=self._source_modules,
            ):
                _install_provider_receiver_surface(
                    ctx,
                    projection,
                    strict=self._strict,
                )
            observed_provider_mro = tuple(
                mro_info.fullname
                for mro_info in info.mro
                if mro_info.fullname != MYPY_OBJECT
            )
            if self._strict and observed_provider_mro != projection.provider_mro:
                ctx.api.fail(
                    "Sage category provider MRO mismatch: "
                    f"expected {projection.provider_mro!r}, "
                    f"observed {observed_provider_mro!r}",
                    ctx.cls,
                )
            return
        promoted_infos = _lookup_typeinfos(
            ctx=ctx,
            fullnames=projection.promoted_bases,
            projection_field="promoted_bases",
            projection_fullname=projection.provider,
            strict=self._strict,
        )
        if promoted_infos is None:
            return
        if not ctx.api.final_iteration:
            ctx.api.defer()
            return

        for promoted_info in promoted_infos:
            promotion = Instance(promoted_info, [])
            if promotion not in info._promote:
                info._promote.append(promotion)
        _install_forwarded_methods(info, mro_infos[1:])
        self._trace_projection_hook(
            "hook_installed",
            info.fullname,
            projection=projection,
            ctx=ctx,
        )

    def _trace_projection_hook(
        self,
        event: str,
        fullname: str,
        *,
        projection: ProviderProjection,
        ctx: ClassDefContext | None = None,
        projection_field: str | None = None,
        missing: tuple[str, ...] = (),
    ) -> None:
        if self._trace_path is None:
            return
        payload: dict[str, object] = {
            "event": event,
            "provider": fullname,
            "projection_bases": projection.provider_bases,
            "projection_mro": projection.provider_mro,
            "promoted_bases": projection.promoted_bases,
        }
        if projection_field is not None:
            payload["projection_field"] = projection_field
        if missing:
            payload["missing"] = missing
        if ctx is not None:
            info = ctx.cls.info
            payload["final_iteration"] = bool(ctx.api.final_iteration)
            payload["observed_bases"] = tuple(base.type.fullname for base in info.bases)
            payload["observed_mro"] = tuple(
                mro_info.fullname
                for mro_info in info.mro
                if mro_info.fullname != MYPY_OBJECT
            )
        self._trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self._trace_path.open("a", encoding="utf-8") as trace_file:
            trace_file.write(json.dumps(payload, sort_keys=True) + "\n")


def _lookup_provider_bases(
    ctx: ClassDefContext,
    projection: ProviderProjection,
    *,
    strict: bool,
) -> tuple[TypeInfo, ...] | None:
    return _lookup_typeinfos(
        ctx=ctx,
        fullnames=projection.provider_bases,
        projection_field="provider_bases",
        projection_fullname=projection.provider,
        strict=strict,
    )


def _lookup_provider_mro(
    ctx: ClassDefContext,
    projection: ProviderProjection,
    *,
    strict: bool,
) -> tuple[TypeInfo, ...] | None:
    return _lookup_typeinfos(
        ctx=ctx,
        fullnames=projection.provider_mro,
        projection_field="provider_mro",
        projection_fullname=projection.provider,
        strict=strict,
    )


def _lookup_typeinfos(
    ctx: ClassDefContext,
    *,
    projection_field: str,
    projection_fullname: str,
    fullnames: tuple[str, ...],
    strict: bool,
) -> tuple[TypeInfo, ...] | None:
    """Defer incomplete symbol references until their TypeInfos are available."""
    typeinfos: list[TypeInfo] = []
    missing_names: list[str] = []
    for fullname in fullnames:
        typeinfo = _lookup_typeinfo(ctx, fullname, report_missing=False)
        if typeinfo is None:
            missing_names.append(fullname)
            continue
        typeinfos.append(typeinfo)

    if missing_names:
        if not ctx.api.final_iteration:
            ctx.api.defer()
            return None
        if not strict:
            return None
        ctx.api.fail(
            "Sage category provider projection for "
            f"{projection_fullname!r} cannot be applied because {projection_field} "
            f"references missing symbols: {', '.join(missing_names)}",
            ctx.cls,
        )
        return None

    return tuple(typeinfos)


def _lookup_typeinfo(
    ctx: ClassDefContext,
    fullname: str,
    *,
    report_missing: bool = True,
) -> TypeInfo | None:
    symbol = ctx.api.lookup_fully_qualified_or_none(fullname)
    if symbol is None or not isinstance(symbol.node, TypeInfo):
        if report_missing:
            ctx.api.fail(f"Sage category TypeInfo is missing: {fullname}", ctx.cls)
        return None
    return symbol.node


def _missing_typeinfo_names(
    ctx: ClassDefContext,
    fullnames: tuple[str, ...],
) -> tuple[str, ...]:
    return tuple(
        fullname
        for fullname in fullnames
        if _lookup_typeinfo(ctx, fullname, report_missing=False) is None
    )


def _is_source_projection(
    projection: ProviderProjection,
    *,
    source_modules: tuple[str, ...],
) -> bool:
    provider_module = projection.provider.rsplit(".", maxsplit=1)[0]
    return any(
        provider_module == source_module
        or provider_module.startswith(f"{source_module}.")
        for source_module in source_modules
    )


def _install_provider_receiver_surface(
    ctx: ClassDefContext,
    projection: ProviderProjection,
    *,
    strict: bool,
) -> None:
    """Resolve genuine provider declarations before receiver fallbacks.

    Record inserted symbols so reanalysis and descendants distinguish them from
    declarations, including when a preceding provider's fallback would otherwise
    shadow a later genuine declaration. The runtime-projected MRO stays unchanged.
    """
    receiver_fullname = _receiver_fullname_for_role(projection)
    if receiver_fullname is None:
        return
    receiver_info = _lookup_typeinfo(ctx, receiver_fullname, report_missing=False)
    if receiver_info is None:
        if strict:
            ctx.api.fail(
                "Sage category receiver TypeInfo is missing: "
                f"{receiver_fullname}",
                ctx.cls,
            )
        return
    if (
        projection.role == "subcategory"
        and not ctx.api.final_iteration
        and not _public_provider_methods(ctx.cls.info)
    ):
        ctx.api.defer()
        return
    promotion_info = _promotion_typeinfo(projection, receiver_info)
    if promotion_info is not None:
        promotion_type = Instance(promotion_info, [])
        if promotion_type not in ctx.cls.info._promote:
            ctx.cls.info._promote.append(promotion_type)
    info = ctx.cls.info
    previous = info.metadata.pop(RECEIVER_SURFACE_METADATA, {})
    for name, fullname in previous.items():
        existing = info.names.get(name)
        if (
            existing is not None
            and existing.node is not None
            and existing.node.fullname == fullname
        ):
            del info.names[name]

    declared_names = _declared_method_names(info)
    declared_in_bases = [(base, _declared_method_names(base)) for base in info.mro[1:]]
    inserted: dict[str, str] = {}
    deferred = False
    for receiver_base in receiver_info.mro:
        for name, symbol in receiver_base.names.items():
            if name.startswith("_") or name in info.names or name in declared_names:
                continue
            genuine = None
            genuine_base = None
            pending = False
            for provider_base, base_declarations in declared_in_bases:
                member = provider_base.names.get(name)
                if (
                    member is None
                    or member.node is None
                    or isinstance(member.node, PlaceholderNode)
                ):
                    if name in base_declarations:
                        pending = True
                        break
                    continue
                if not _is_inserted_receiver_symbol(provider_base, name, member):
                    genuine = member
                    genuine_base = provider_base
                    break
            if pending:
                if not ctx.api.final_iteration:
                    deferred = True
                elif strict:
                    ctx.api.fail(f"Sage category provider member is missing: {name}", ctx.cls)
                continue
            if genuine is not None and genuine_base is info.mro[1]:
                continue
            selected = genuine if genuine is not None else symbol
            if selected.node is not None:
                info.names[name] = selected
                inserted[name] = selected.node.fullname
    info.metadata[RECEIVER_SURFACE_METADATA] = inserted
    if deferred:
        ctx.api.defer()
    if projection.role == "subcategory":
        _install_subcategory_methods_on_category(receiver_info, ctx.cls.info)


def _declared_method_names(info: TypeInfo) -> set[str]:
    return {
        statement.name
        for statement in info.defn.defs.body
        if isinstance(statement, (FuncDef, Decorator, OverloadedFuncDef))
    }


def _is_inserted_receiver_symbol(
    info: TypeInfo, name: str, symbol: SymbolTableNode,
) -> bool:
    return (
        symbol.node is not None
        and info.metadata.get(RECEIVER_SURFACE_METADATA, {}).get(name) == symbol.node.fullname
    )


def _public_provider_methods(provider_info: TypeInfo) -> tuple[str, ...]:
    method_names: list[str] = []
    for name, symbol in provider_info.names.items():
        if name.startswith("_"):
            continue
        node = symbol.node
        if isinstance(node, Decorator):
            node = node.func
        if isinstance(node, FuncDef):
            method_names.append(name)
    return tuple(method_names)


def _install_subcategory_methods_on_category(
    category_info: TypeInfo,
    provider_info: TypeInfo,
) -> None:
    public_methods = set(_public_provider_methods(provider_info))
    for name, symbol in provider_info.names.items():
        if name in public_methods and name not in category_info.names:
            category_info.names[name] = symbol


def _receiver_fullname_for_role(projection: ProviderProjection) -> str | None:
    if projection.role == "parent":
        return SAGE_PARENT
    if projection.role == "subcategory":
        return projection.provider.rsplit(".", maxsplit=1)[0]
    return None


def _promotion_typeinfo(
    projection: ProviderProjection,
    receiver_info: TypeInfo,
) -> TypeInfo | None:
    if projection.role in {"parent", "subcategory"}:
        return receiver_info
    return None


def _install_forwarded_methods(
    provider_info: TypeInfo,
    inherited_infos: tuple[TypeInfo, ...],
) -> None:
    """Expose the methods that the runtime compiler forwards."""
    available_names = {
        name for runtime_info in provider_info.mro for name in runtime_info.names
    }
    for inherited_info in inherited_infos:
        for name, symbol in inherited_info.names.items():
            if name in IGNORED_FORWARDED_METHODS:
                continue
            if name.startswith("_") and not name.startswith("__"):
                continue
            node = symbol.node
            if isinstance(node, Decorator):
                node = node.func
            if isinstance(node, FuncDef) and name not in available_names:
                provider_info.names[name] = symbol
                available_names.add(name)




def _read_plugin_config(options: Options) -> PluginConfig:
    """An absent plugin section is unconfigured passthrough, not a strict fallback."""
    if options.config_file is None:
        raise CompileError(["mypy config file is required"])

    config_path = Path(options.config_file)
    parser = ConfigParser()
    parsed_files = parser.read(config_path)
    if parsed_files != [str(config_path)]:
        raise CompileError([f"Could not read {config_path}"])

    if not parser.has_section(CONFIG_SECTION):
        return PluginConfig()

    has_packages = parser.has_option(CONFIG_SECTION, "packages")

    if not has_packages:
        raise CompileError(
            [
                f"[{CONFIG_SECTION}] section in {config_path} must specify "
                "'packages'"
            ]
        )

    packages: tuple[str, ...] = ()
    if has_packages:
        packages = _parse_multiline_option(parser, CONFIG_SECTION, "packages")

    roles: tuple[ProviderRole, ...] = DEFAULT_ROLES
    if parser.has_option(CONFIG_SECTION, "roles"):
        raw_roles = _parse_multiline_option(parser, CONFIG_SECTION, "roles")
        roles = _parse_roles(config_path, raw_roles)

    cache_dir: Path | None = None
    if parser.has_option(CONFIG_SECTION, "cache_dir"):
        raw_cache_dir = parser.get(CONFIG_SECTION, "cache_dir")
        cache_dir = Path(raw_cache_dir)
        if not cache_dir.is_absolute():
            cache_dir = config_path.parent / cache_dir

    strict: bool = False
    if parser.has_option(CONFIG_SECTION, "strict"):
        strict = parser.getboolean(CONFIG_SECTION, "strict")

    trace_path: Path | None = None
    if parser.has_option(CONFIG_SECTION, "trace_path"):
        raw_trace_path = parser.get(CONFIG_SECTION, "trace_path")
        trace_path = Path(raw_trace_path)
        if not trace_path.is_absolute():
            trace_path = config_path.parent / trace_path

    return PluginConfig(
        packages=packages,
        roles=roles,
        cache_dir=cache_dir,
        strict=strict,
        trace_path=trace_path,
    )


def _parse_multiline_option(
    parser: ConfigParser,
    section: str,
    option: str,
) -> tuple[str, ...]:
    raw = parser.get(section, option)
    return tuple(
        item.strip()
        for line in raw.splitlines()
        for item in (line.split("#")[0].strip(),)
        if item
    )


def _parse_roles(
    config_path: Path,
    raw_roles: tuple[str, ...],
) -> tuple[ProviderRole, ...]:
    from typing import get_args

    valid_roles: tuple[ProviderRole, ...] = get_args(ProviderRole)
    roles: list[ProviderRole] = []
    for raw in raw_roles:
        role = _normalize_role_name(raw)
        if role not in valid_roles:
            raise CompileError(
                [
                    f"Invalid role {raw!r} in [{CONFIG_SECTION}] section of "
                    f"{config_path}. Valid roles: {', '.join(valid_roles)}"
                ]
            )
        roles.append(role)
    return tuple(dict.fromkeys(roles))


def _normalize_role_name(raw: str) -> str:
    """Map common role name variants to ProviderRole literals."""
    normalized = raw.strip().lower()
    role_map = {
        "parent": "parent",
        "element": "element",
        "subcategory": "subcategory",
        "morphism": "morphism",
        "homset_parent": "homset_parent",
        "homset parent": "homset_parent",
        "homsetparent": "homset_parent",
        "homset_element": "homset_element",
        "homset element": "homset_element",
        "homsetelement": "homset_element",
    }
    return role_map.get(normalized, normalized)




def _generate_and_cache(config: PluginConfig) -> tuple[ProjectionManifest, Path]:
    """Reuse a valid manifest before discovery; upstream visibility comes from the sidecar."""
    from sage_mypy_category_plugin.resolver import (
        discover_category_fullnames,
        resolve_projection_manifest,
    )

    cache_dir = _resolve_cache_dir(config)
    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_dir / "projection-manifest.json"

    if manifest_path.is_file():
        cached = _try_load_cached_manifest(manifest_path)
        if cached is not None:
            return cached, manifest_path

    category_fullnames = discover_category_fullnames(config.packages)
    if not category_fullnames:
        raise CompileError(
            [
                f"No Sage category classes found in configured packages: "
                f"{', '.join(config.packages)}"
            ]
        )

    manifest = resolve_projection_manifest(
        category_fullnames=category_fullnames,
        roles=config.roles,
    )

    write_manifest(manifest_path, manifest)

    return manifest, manifest_path


def _resolve_cache_dir(config: PluginConfig) -> Path:
    if config.cache_dir is not None:
        return config.cache_dir
    return Path(DEFAULT_CACHE_DIR)


def _format_validation_error(error: ValidationError) -> str:
    messages: list[str] = []
    for issue in error.errors():
        location = ".".join(str(part) for part in issue["loc"])
        if not location:
            location = "<manifest>"
        messages.append(f"{location}: {issue['msg']}")
    return "; ".join(messages)


def _validate_source_module_metadata(
    source_modules: tuple[SourceModuleRecord, ...],
) -> None:
    """Raise CompileError if any source module record is stale or missing."""
    reason = _source_modules_stale_reason(source_modules)
    if reason is not None:
        raise CompileError([reason])


def _source_modules_stale_reason(
    source_modules: tuple[SourceModuleRecord, ...],
) -> str | None:
    """Return a diagnostic string if any source module is stale, or None if all are fresh."""
    for record in source_modules:
        path = Path(record.path)
        if not path.is_file():
            return (
                f"Stale Sage category source module metadata for "
                f"{record.module}: file is missing"
            )
        current_mtime = path.stat().st_mtime_ns
        if current_mtime != record.mtime_ns:
            return (
                f"Stale Sage category source module metadata for "
                f"{record.module}: mtime_ns mismatch "
                f"({record.mtime_ns} → {current_mtime})"
            )
        if sha256(path.read_bytes()).hexdigest() != record.sha256:
            return (
                f"Stale Sage category source module metadata for "
                f"{record.module}: sha256 mismatch"
            )
    return None


def _try_load_cached_manifest(manifest_path: Path) -> ProjectionManifest | None:
    """Load and validate a cached manifest; return None (with stderr logging) on any miss.

    A cache miss is not an error — it means generation must be re-run.  The
    reason is logged to stderr so users can see why regeneration occurred.
    """
    try:
        cached = load_manifest(manifest_path)
    except ValidationError as error:
        print(
            f"[sage-mypy-plugin] corrupt manifest {manifest_path}: "
            f"{_format_validation_error(error)} — regenerating",
            file=sys.stderr,
        )
        return None
    except OSError as error:
        print(
            f"[sage-mypy-plugin] cannot read manifest {manifest_path}: "
            f"{error} — regenerating",
            file=sys.stderr,
        )
        return None

    stale_reason = _source_modules_stale_reason(cached.source_modules)
    if stale_reason is not None:
        print(
            f"[sage-mypy-plugin] stale manifest {manifest_path}: "
            f"{stale_reason} — regenerating",
            file=sys.stderr,
        )
        return None

    return cached


def _provider_module(
    provider_fullname: str,
    *,
    source_modules: tuple[str, ...] = (),
) -> str:
    source_module = _source_module_for_fullname(
        provider_fullname,
        source_modules=source_modules,
    )
    if source_module is not None:
        return source_module

    module_name, separator, _ = provider_fullname.rpartition(".")
    if separator != ".":
        raise ValueError(f"Expected provider fullname, got {provider_fullname!r}")
    module_name, separator, _ = module_name.rpartition(".")
    if separator != ".":
        raise ValueError(f"Expected nested provider fullname, got {provider_fullname!r}")
    return module_name


def _source_module_for_fullname(
    fullname: str,
    *,
    source_modules: tuple[str, ...],
) -> str | None:
    matching_modules = tuple(
        module for module in source_modules if fullname.startswith(f"{module}.")
    )
    if not matching_modules:
        return None
    return max(matching_modules, key=len)


def plugin(version: str) -> type[Plugin]:
    return SageCategoryProjectionPlugin


__all__ = [
    "SageCategoryProjectionPlugin",
    "plugin",
    "CONFIG_SECTION",
]
