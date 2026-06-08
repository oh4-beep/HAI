"""RepoGraph: pre-indexed AST symbol table with incremental updates and caching."""

from __future__ import annotations

import json
import pickle
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from loguru import logger
from tree_sitter import Language, Node, Parser

import tree_sitter_javascript as tsjavascript
import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript

CACHE_DIR_NAME = ".hai_cache"
CACHE_FILE = "repo_graph.pkl"
METADATA_FILE = "file_mtimes.json"


@dataclass
class SymbolInfo:
    """A symbol (function/method) indexed in the repo graph."""

    name: str
    file_path: str
    start_byte: int
    end_byte: int
    source: str
    language: str
    calls: list[str] = field(default_factory=list)
    called_by: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    is_test: bool = False


@dataclass
class ExtractedContext:
    """Surgical context for a symbol — ~500 tokens target."""

    function_node: str
    callees: list[str]
    callers: list[str]
    tests: list[str]
    imports: list[str]
    symbol_name: str
    file_path: str


class RepoGraph:
    """Pre-indexed AST graph for a code repository.

    Supports Python, JavaScript, and TypeScript. Caches to ``.hai_cache/``
    in the repo root and supports incremental re-parsing on file changes.
    """

    SUPPORTED_EXTENSIONS = {".py", ".js", ".ts", ".tsx", ".mjs", ".swift"}
    SKIP_DIRS = {
        "node_modules",
        ".git",
        "venv",
        ".venv",
        "dist",
        "build",
        "__pycache__",
        ".hai_cache",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
    }

    def __init__(self, repo_path: str | Path) -> None:
        self.repo_path = Path(repo_path).resolve()
        self._symbols: dict[str, list[SymbolInfo]] = {}
        self._file_symbols: dict[str, list[str]] = {}
        self._test_references: dict[str, list[str]] = {}
        self._indexed = False
        self._cache_dir = self.repo_path / CACHE_DIR_NAME

    def _parser_for_ext(self, ext: str) -> Parser | None:
        if ext == ".py":
            lang = Language(tspython.language())
        elif ext in (".js", ".mjs"):
            lang = Language(tsjavascript.language())
        elif ext in (".ts", ".tsx"):
            lang = Language(tstypescript.language_typescript())
        else:
            return None
        return Parser(lang)

    def _node_text(self, source: bytes, node: Node) -> str:
        return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def _is_test_file(self, path: Path) -> bool:
        name = path.name.lower()
        return (
            "test" in name
            or name.startswith("test_")
            or name.endswith("_test.py")
            or ".spec." in name
            or path.parts and path.parts[-2] in ("tests", "test", "__tests__")
        )

    def _extract_calls(self, node: Node, source: bytes) -> list[str]:
        calls: list[str] = []

        def walk(n: Node) -> None:
            if n.type == "call":
                for child in n.children:
                    if child.type in ("identifier", "attribute"):
                        calls.append(self._node_text(source, child).split(".")[-1])
                        break
            for child in n.children:
                walk(child)

        walk(node)
        return list(dict.fromkeys(calls))

    def _extract_imports(self, tree_root: Node, source: bytes, ext: str) -> list[str]:
        imports: list[str] = []

        def walk(n: Node) -> None:
            if ext == ".py" and n.type in ("import_statement", "import_from_statement"):
                imports.append(self._node_text(source, n))
            elif ext != ".py" and n.type in ("import_statement", "lexical_declaration"):
                text = self._node_text(source, n)
                if "import" in text:
                    imports.append(text)
            for child in n.children:
                walk(child)

        walk(tree_root)
        return imports

    def _function_types(self, ext: str) -> tuple[str, ...]:
        if ext == ".py":
            return ("function_definition",)
        return ("function_declaration", "method_definition", "arrow_function")

    def _extract_name(self, node: Node, source: bytes, ext: str) -> str | None:
        for child in node.children:
            if child.type in ("identifier", "property_identifier"):
                return self._node_text(source, child)
        return None

    def _iter_source_files(self) -> Iterator[Path]:
        for path in self.repo_path.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in self.SUPPORTED_EXTENSIONS:
                continue
            if any(part in self.SKIP_DIRS for part in path.parts):
                continue
            yield path

    def _parse_file(self, file_path: Path) -> list[SymbolInfo]:
        ext = file_path.suffix
        parser = self._parser_for_ext(ext)
        if parser is None:
            return []

        try:
            source = file_path.read_bytes()
        except OSError as exc:
            logger.warning("Cannot read {}: {}", file_path, exc)
            return []

        tree = parser.parse(source)
        rel_path = str(file_path.relative_to(self.repo_path))
        is_test = self._is_test_file(file_path)
        imports = self._extract_imports(tree.root_node, source, ext)
        func_types = self._function_types(ext)
        symbols: list[SymbolInfo] = []

        def walk(node: Node) -> None:
            if node.type in func_types:
                name = self._extract_name(node, source, ext)
                if name:
                    body = self._node_text(source, node)
                    calls = self._extract_calls(node, source)
                    symbols.append(
                        SymbolInfo(
                            name=name,
                            file_path=rel_path,
                            start_byte=node.start_byte,
                            end_byte=node.end_byte,
                            source=body,
                            language=ext.lstrip("."),
                            calls=calls,
                            imports=imports,
                            is_test=is_test,
                        )
                    )
            for child in node.children:
                walk(child)

        walk(tree.root_node)
        return symbols

    def _build_call_graph(self) -> None:
        """Populate called_by references across all symbols."""
        name_to_symbols: dict[str, list[SymbolInfo]] = {}
        for syms in self._symbols.values():
            for sym in syms:
                name_to_symbols.setdefault(sym.name, []).append(sym)

        for syms in self._symbols.values():
            for sym in syms:
                for callee in sym.calls:
                    for target in name_to_symbols.get(callee, []):
                        if callee not in sym.called_by:
                            sym.called_by.append(callee)
                        if sym.name not in target.called_by:
                            target.called_by.append(sym.name)

    def _index_test_references(self) -> None:
        """Map symbol names to test code snippets that reference them."""
        for name, syms in self._symbols.items():
            refs: list[str] = []
            for sym in syms:
                if sym.is_test and name in sym.source:
                    refs.append(sym.source[:500])
            for sym in self._symbols.get(name, []):
                if sym.is_test:
                    refs.append(sym.source[:500])
            self._test_references[name] = refs[:5]

    def index(self, force: bool = False) -> None:
        """Parse all files and build the symbol table. Uses cache when valid."""
        if self._indexed and not force:
            return

        if not force and self._load_cache():
            logger.info("Loaded RepoGraph cache from {}", self._cache_dir)
            self._indexed = True
            return

        logger.info("Indexing repository: {}", self.repo_path)
        self._symbols.clear()
        self._file_symbols.clear()

        for file_path in self._iter_source_files():
            symbols = self._parse_file(file_path)
            rel = str(file_path.relative_to(self.repo_path))
            names: list[str] = []
            for sym in symbols:
                self._symbols.setdefault(sym.name, []).append(sym)
                names.append(sym.name)
            self._file_symbols[rel] = names

        self._build_call_graph()
        self._index_test_references()
        self._save_cache()
        self._indexed = True
        logger.info("Indexed {} symbols across repo", sum(len(v) for v in self._symbols.values()))

    def update(self, file_path: str | Path) -> None:
        """Incrementally re-parse a single changed file."""
        self.index()
        path = Path(file_path)
        if not path.is_absolute():
            path = self.repo_path / path
        path = path.resolve()

        if not path.exists():
            rel = str(path.relative_to(self.repo_path))
            old_names = self._file_symbols.pop(rel, [])
            for name in old_names:
                self._symbols[name] = [s for s in self._symbols.get(name, []) if s.file_path != rel]
            self._save_cache()
            return

        rel = str(path.relative_to(self.repo_path))
        old_names = self._file_symbols.get(rel, [])
        for name in old_names:
            self._symbols[name] = [s for s in self._symbols.get(name, []) if s.file_path != rel]

        symbols = self._parse_file(path)
        names: list[str] = []
        for sym in symbols:
            self._symbols.setdefault(sym.name, []).append(sym)
            names.append(sym.name)
        self._file_symbols[rel] = names

        self._build_call_graph()
        self._index_test_references()
        self._save_cache()

    def _file_mtimes(self) -> dict[str, float]:
        mtimes: dict[str, float] = {}
        for f in self._iter_source_files():
            try:
                mtimes[str(f.relative_to(self.repo_path))] = f.stat().st_mtime
            except OSError:
                pass
        return mtimes

    def _save_cache(self) -> None:
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = self._cache_dir / CACHE_FILE
        meta_path = self._cache_dir / METADATA_FILE

        try:
            with cache_path.open("wb") as f:
                pickle.dump(
                    {
                        "symbols": self._symbols,
                        "file_symbols": self._file_symbols,
                        "test_references": self._test_references,
                    },
                    f,
                )
            meta_path.write_text(json.dumps(self._file_mtimes()), encoding="utf-8")
        except OSError as exc:
            logger.warning("Failed to save cache: {}", exc)

    def _load_cache(self) -> bool:
        cache_path = self._cache_dir / CACHE_FILE
        meta_path = self._cache_dir / METADATA_FILE
        if not cache_path.exists():
            return False

        try:
            if meta_path.exists():
                cached_mtimes = json.loads(meta_path.read_text(encoding="utf-8"))
                current = self._file_mtimes()
                if cached_mtimes != current:
                    logger.debug("Cache stale — file mtimes changed")
                    return False

            with cache_path.open("rb") as f:
                data = pickle.load(f)
            self._symbols = data["symbols"]
            self._file_symbols = data["file_symbols"]
            self._test_references = data.get("test_references", {})
            return True
        except (OSError, pickle.PickleError, json.JSONDecodeError, KeyError) as exc:
            logger.warning("Cache load failed: {}", exc)
            return False

    def find_symbol(self, name: str) -> SymbolInfo | None:
        """Return the first matching symbol by name."""
        self.index()
        matches = self._symbols.get(name, [])
        return matches[0] if matches else None

    def extract(self, symbol_name: str) -> ExtractedContext | None:
        """Surgically extract context for a symbol."""
        self.index()
        sym = self.find_symbol(symbol_name)
        if sym is None:
            return None

        callee_sources: list[str] = []
        for callee_name in sym.calls[:10]:
            callee = self.find_symbol(callee_name)
            if callee:
                callee_sources.append(callee.source[:300])

        caller_sources: list[str] = []
        for caller_name in sym.called_by[:10]:
            caller = self.find_symbol(caller_name)
            if caller:
                caller_sources.append(f"# called from {caller.name} in {caller.file_path}")

        tests = self._test_references.get(symbol_name, [])

        return ExtractedContext(
            function_node=sym.source,
            callees=callee_sources,
            callers=caller_sources,
            tests=tests,
            imports=sym.imports[:10],
            symbol_name=symbol_name,
            file_path=sym.file_path,
        )

    def extract_for_request(self, user_request: str, task_type: str) -> ExtractedContext | None:
        """Extract context by parsing symbol name from user request."""
        del task_type
        # Try explicit function_name() pattern
        match = re.search(r"(\w+)\s*\(", user_request)
        if match:
            ctx = self.extract(match.group(1))
            if ctx:
                return ctx

        # Try bare identifier mention
        words = re.findall(r"\b([a-z_][a-z0-9_]{2,})\b", user_request, re.IGNORECASE)
        for word in words:
            if word.lower() in {"the", "fix", "bug", "function", "method", "class", "file", "code"}:
                continue
            ctx = self.extract(word)
            if ctx:
                return ctx

        return None

    def list_symbols(self) -> list[str]:
        """Return all indexed symbol names."""
        self.index()
        return sorted(self._symbols.keys())
