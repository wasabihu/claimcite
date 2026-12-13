"""Fail-closed, opt-in custom citation verifier plugin protocol.

Security invariants:
- External plugins are DISABLED by default (zero entry-point scanning on normal runs).
- Plugins load ONLY when explicitly allowlisted via process env ``CLAIMCITE_PLUGINS`` or
  CLI ``--enable-plugin``; never exposed as an MCP tool argument.
- Built-in core schemes (doi, pmid, arxiv, url, http, https, xerj, corpus, text, marker)
  are permanently reserved and cannot be shadowed or hijacked by external plugins.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .extract import _body_lines, _is_quotation
from .models import Finding, QuoteSpan, Reference

ENTRY_POINT_GROUP = "claimcite.verifiers"
RESERVED_SCHEMES = frozenset(
    {"doi", "pmid", "arxiv", "url", "http", "https", "xerj", "corpus", "text", "marker"}
)
_PLUGIN_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]{1,31}$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_QUOTE_RES = (re.compile(r"「(.+?)」"), re.compile(r"“(.+?)”"), re.compile(r'"([^"]*)"'))


class VerifierPluginError(ValueError):
    """Raised when plugin allowlist configuration or plugin loading fails closed."""


@dataclass(frozen=True)
class VerifierContext:
    """Minimal read-only context passed to external verifiers."""

    web: bool = True
    search: bool = True
    options: Mapping[str, Any] = ()


@dataclass(frozen=True)
class VerifierSpec:
    """Contract implemented by an opt-in external verifier plugin."""

    name: str
    schemes: tuple[str, ...]
    verify: Callable[[Reference, VerifierContext], Finding]
    prefetch: Callable[[list[Reference], VerifierContext], None] | None = None


def parse_plugin_allowlist(raw: str | None) -> tuple[str, ...]:
    """Parse a comma-separated plugin allowlist fail-closed."""
    if raw is None:
        return ()
    stripped = raw.strip()
    if not stripped:
        raise VerifierPluginError("plugin allowlist is empty")
    out: list[str] = []
    for part in stripped.split(","):
        name = part.strip().lower()
        if not name or not _PLUGIN_NAME_RE.match(name):
            raise VerifierPluginError(f"invalid plugin name: {part!r}")
        if name not in out:
            out.append(name)
    return tuple(out)


def plugins_from_env(environ: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Read CLAIMCITE_PLUGINS strictly from process environment variables."""
    env = os.environ if environ is None else environ
    if "CLAIMCITE_PLUGINS" not in env:
        return ()
    return parse_plugin_allowlist(env["CLAIMCITE_PLUGINS"])


class VerifierRegistry:
    """Registry of explicitly enabled external verifiers keyed by URI scheme."""

    def __init__(self, specs: Sequence[VerifierSpec] = ()) -> None:
        self._by_name: dict[str, VerifierSpec] = {}
        self._by_scheme: dict[str, VerifierSpec] = {}
        for spec in specs:
            self.register(spec)

    @property
    def schemes(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_scheme))

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_name))

    def __bool__(self) -> bool:
        return bool(self._by_scheme)

    def register(self, spec: VerifierSpec) -> None:
        if not isinstance(spec, VerifierSpec):
            raise VerifierPluginError(f"verifier must be a VerifierSpec, got {type(spec).__name__}")
        name = spec.name.strip().lower()
        if not _PLUGIN_NAME_RE.match(name):
            raise VerifierPluginError(f"invalid verifier plugin name: {spec.name!r}")
        if not spec.schemes:
            raise VerifierPluginError(f"verifier plugin {name!r} declares no URI schemes")
        if not callable(spec.verify):
            raise VerifierPluginError(f"verifier plugin {name!r} has non-callable verify")

        normalized_schemes: list[str] = []
        for raw_scheme in spec.schemes:
            scheme = raw_scheme.strip().lower()
            if not _SCHEME_RE.match(scheme):
                raise VerifierPluginError(f"invalid URI scheme {raw_scheme!r} in plugin {name!r}")
            if scheme in RESERVED_SCHEMES:
                raise VerifierPluginError(
                    f"plugin {name!r} cannot override reserved built-in scheme {scheme!r}"
                )
            if scheme in self._by_scheme and self._by_scheme[scheme].name != name:
                raise VerifierPluginError(
                    f"URI scheme {scheme!r} already registered by {self._by_scheme[scheme].name!r}"
                )
            normalized_schemes.append(scheme)

        clean = VerifierSpec(
            name=name,
            schemes=tuple(dict.fromkeys(normalized_schemes)),
            verify=spec.verify,
            prefetch=spec.prefetch,
        )
        self._by_name[name] = clean
        for scheme in clean.schemes:
            self._by_scheme[scheme] = clean

    def for_kind(self, kind: str) -> VerifierSpec | None:
        return self._by_scheme.get(kind.lower())

    def prefetch(self, refs: Sequence[Reference], ctx: VerifierContext) -> None:
        grouped: dict[str, list[Reference]] = {}
        for r in refs:
            spec = self._by_scheme.get(r.kind.lower())
            if spec is not None and spec.prefetch is not None:
                grouped.setdefault(spec.name, []).append(r)
        for name, batch in grouped.items():
            spec = self._by_name[name]
            assert spec.prefetch is not None
            spec.prefetch(batch, ctx)

    def verify(self, ref: Reference, ctx: VerifierContext) -> Finding | None:
        spec = self._by_scheme.get(ref.kind.lower())
        if spec is None:
            return None
        try:
            finding = spec.verify(ref, ctx)
        except Exception as exc:  # noqa: BLE001
            return Finding(ref, status="unchecked", error=f"plugin {spec.name}: {type(exc).__name__}: {exc}")
        if not isinstance(finding, Finding):
            return Finding(
                ref,
                status="unchecked",
                error=f"plugin {spec.name} returned invalid result type {type(finding).__name__}",
            )
        return finding


def load_verifier_registry(allowlist: Sequence[str]) -> VerifierRegistry:
    """Lazily load only allowlisted ``claimcite.verifiers`` entry points (fail-closed)."""
    if not allowlist:
        return VerifierRegistry()
    normalized: list[str] = []
    for raw in allowlist:
        name = raw.strip().lower()
        if not name or not _PLUGIN_NAME_RE.match(name):
            raise VerifierPluginError(f"invalid plugin name: {raw!r}")
        if name not in normalized:
            normalized.append(name)

    from importlib.metadata import entry_points

    eps = {ep.name.lower(): ep for ep in entry_points(group=ENTRY_POINT_GROUP)}
    registry = VerifierRegistry()
    for name in normalized:
        ep = eps.get(name)
        if ep is None:
            raise VerifierPluginError(f"enabled verifier plugin not installed: {name}")
        loaded = ep.load()
        spec = loaded() if callable(loaded) and not isinstance(loaded, VerifierSpec) else loaded
        if not isinstance(spec, VerifierSpec):
            raise VerifierPluginError(f"plugin {name!r} entry point did not return a VerifierSpec")
        if spec.name.strip().lower() != name:
            raise VerifierPluginError(
                f"plugin entry point {name!r} returned mismatched VerifierSpec name {spec.name!r}"
            )
        registry.register(spec)
    return registry


def extract_plugin_references(text: str, schemes: Sequence[str]) -> list[Reference]:
    """Extract ``<scheme>:<opaque>`` or ``<scheme>://<opaque>`` references for enabled plugins."""
    valid = [s.lower() for s in schemes if _SCHEME_RE.match(s.lower()) and s.lower() not in RESERVED_SCHEMES]
    if not valid:
        return []
    alt = "|".join(re.escape(s) for s in sorted(valid, key=len, reverse=True))
    token_re = re.compile(rf"(?<![A-Za-z0-9_+.-])(?P<scheme>{alt}):(?://)?(?P<rest>[^\s<>'\"\u0080-\uffff]+)", re.IGNORECASE)

    refs: list[Reference] = []
    fenced = False
    for lineno, raw_line in enumerate(_body_lines(text), start=1):
        if _FENCE_RE.match(raw_line):
            fenced = not fenced
            continue
        if fenced or not raw_line.strip():
            continue
        line = _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), raw_line)
        prev_end = 0
        for m in token_re.finditer(line):
            scheme = m.group("scheme").lower()
            ident = m.group(0).rstrip(".,;:!?*)]}")
            if not m.group("rest").rstrip(".,;:!?*)]}"):
                continue
            seg = line[prev_end : m.start()]
            quotes: list[str] = []
            quote_spans: dict[str, list[QuoteSpan]] = {}
            hits = sorted(
                (qm.start(), re.sub(r"\s+", " ", qm.group(1)).strip())
                for qre in _QUOTE_RES
                for qm in qre.finditer(seg)
                if _is_quotation(qm)
            )
            for _, q in hits:
                if not q:
                    continue
                if q not in quote_spans:
                    quotes.append(q)
                quote_spans.setdefault(q, []).append(QuoteSpan(lineno, lineno))
            refs.append(
                Reference(
                    kind=scheme,
                    id=ident,
                    line=lineno,
                    quotes=quotes,
                    context=seg.strip(),
                    quote_spans=quote_spans,
                )
            )
            prev_end = m.end()
    return refs
