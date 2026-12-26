import ast

def python_symbols(source: str) -> list[dict]:
    try: tree = ast.parse(source)
    except (SyntaxError, ValueError): return []
    out=[]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append({"name":node.name,"kind":"class" if isinstance(node,ast.ClassDef) else "function","start_line":node.lineno,"end_line":getattr(node,"end_lineno",node.lineno)})
    return out

def js_symbols(source: str, language: str) -> list[dict]:
    try:
        from tree_sitter_language_pack import get_parser
        parser = get_parser("typescript" if language == "TypeScript" else "javascript")
        tree = parser.parse(source.encode())
    except ImportError: return []
    kinds={"function_declaration":"function", "class_declaration":"class", "method_definition":"function", "arrow_function":"function", "function_expression":"function"}
    out=[]
    def visit(node):
        if node.type in kinds:
            name=node.child_by_field_name("name")
            value=source.encode()[name.start_byte:name.end_byte].decode(errors="replace") if name else "anonymous"
            out.append({"name":value,"kind":kinds[node.type],"start_line":node.start_point.row+1,"end_line":node.end_point.row+1})
        for child in node.children: visit(child)
    visit(tree.root_node)
    return out

def imports(source: str, language: str) -> list[str]:
    if language == "Python":
        try: tree=ast.parse(source)
        except (SyntaxError, ValueError): return []
        return [n.module or "" for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)] + [a.name for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names]
    import re
    return re.findall(r'(?:import\s+(?:[^;\n]*?\s+from\s+)?|require\s*\(\s*)[\"\']([^\"\']+)',source)

def exports(source: str, language: str) -> list[str]:
    if language not in {"JavaScript", "TypeScript"}: return []
    import re
    return re.findall(r"\bexport\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|var)\s+([A-Za-z_$][\w$]*)", source)
