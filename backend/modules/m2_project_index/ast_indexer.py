"""Module 2 Stage 2 Pass A — Tree-sitter AST symbol & structure extractor (pure read-only)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

# Lazy-loaded Tree-sitter parsers so startup stays fast and resilient
_PARSERS: dict[str, Any] = {}


@dataclass
class SymbolInfo:
    name: str
    kind: str
    start_line: int
    end_line: int


@dataclass
class FileAstSummary:
    path: str
    language: str
    symbols: list[SymbolInfo] = field(default_factory=list)
    is_test: bool = False
    is_cicd: bool = False


def detect_language(path: str) -> Optional[str]:
    low = path.lower()
    if low.endswith(".py"):
        return "python"
    if low.endswith(".go"):
        return "go"
    if low.endswith(".rs"):
        return "rust"
    if low.endswith((".ts", ".tsx")):
        return "typescript"
    if low.endswith((".js", ".jsx", ".mjs")):
        return "javascript"
    if low.endswith((".yml", ".yaml")) and ".github/workflows/" in low:
        return "yaml_cicd"
    return None


def _get_ts_parser(lang: str) -> Optional[Any]:
    if lang in _PARSERS:
        return _PARSERS[lang]
    try:
        from tree_sitter import Language, Parser

        lang_obj = None
        if lang == "python":
            import tree_sitter_python as tsp

            lang_obj = Language(tsp.language())
        elif lang == "go":
            import tree_sitter_go as tsg

            lang_obj = Language(tsg.language())
        elif lang == "rust":
            import tree_sitter_rust as tsr

            lang_obj = Language(tsr.language())
        elif lang == "javascript":
            import tree_sitter_javascript as tsj

            lang_obj = Language(tsj.language())
        elif lang == "typescript":
            import tree_sitter_typescript as tst

            lang_obj = Language(tst.language_typescript())

        if lang_obj is not None:
            parser = Parser(lang_obj)
            _PARSERS[lang] = parser
            return parser
    except Exception:
        _PARSERS[lang] = None
    return None


_NODE_TYPES_BY_LANG = {
    "python": {"function_definition": "func", "class_definition": "class"},
    "go": {"function_declaration": "func", "method_declaration": "method", "type_spec": "type"},
    "rust": {"function_item": "func", "struct_item": "struct", "trait_item": "trait", "impl_item": "impl"},
    "javascript": {"function_declaration": "func", "class_declaration": "class", "method_definition": "method"},
    "typescript": {"function_declaration": "func", "class_declaration": "class", "interface_declaration": "interface", "method_definition": "method"},
}


def _extract_symbols_tree_sitter(lang: str, source: str) -> list[SymbolInfo]:
    parser = _get_ts_parser(lang)
    if not parser:
        return []
    node_map = _NODE_TYPES_BY_LANG.get(lang, {})
    tree = parser.parse(source.encode("utf-8", errors="replace"))
    symbols: list[SymbolInfo] = []

    def _walk(node: Any) -> None:
        if node.type in node_map:
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                name = name_node.text.decode("utf-8", errors="replace") if name_node.text else ""
                if name:
                    symbols.append(
                        SymbolInfo(
                            name=name,
                            kind=node_map[node.type],
                            start_line=node.start_point[0] + 1,
                            end_line=node.end_point[0] + 1,
                        )
                    )
        for child in node.children:
            _walk(child)

    _walk(tree.root_node)
    return symbols[:60]


def _extract_symbols_regex(lang: str, source: str) -> list[SymbolInfo]:
    patterns = {
        "python": re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)", re.MULTILINE),
        "go": re.compile(r"^\s*func\s+(?:\([^)]+\)\s*)?([A-Za-z_]\w*)\s*\(", re.MULTILINE),
        "rust": re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?(?:fn|struct|trait)\s+([A-Za-z_]\w*)", re.MULTILINE),
        "javascript": re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class)\s+([A-Za-z_]\w*)", re.MULTILINE),
        "typescript": re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|interface)\s+([A-Za-z_]\w*)", re.MULTILINE),
        "yaml_cicd": re.compile(r"^\s*(?:name|runs-on):\s*(.+)$", re.MULTILINE),
    }
    pat = patterns.get(lang)
    if not pat:
        return []
    out: list[SymbolInfo] = []
    for match in pat.finditer(source):
        line_no = source[: match.start()].count("\n") + 1
        out.append(SymbolInfo(name=match.group(1).strip(), kind="symbol", start_line=line_no, end_line=line_no))
        if len(out) >= 40:
            break
    return out


def index_file_ast(path: str, source: str) -> Optional[FileAstSummary]:
    """Parse a single source file read-only into an AST symbol summary."""
    lang = detect_language(path)
    if not lang:
        return None
    low = path.lower()
    is_test = ("test" in low or "spec." in low or "bench" in low)
    is_cicd = (lang == "yaml_cicd")

    symbols = _extract_symbols_tree_sitter(lang, source) if lang != "yaml_cicd" else []
    if not symbols:
        symbols = _extract_symbols_regex(lang, source)

    return FileAstSummary(path=path, language=lang, symbols=symbols, is_test=is_test, is_cicd=is_cicd)
