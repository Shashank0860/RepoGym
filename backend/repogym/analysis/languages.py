from pathlib import Path
EXTENSIONS = {".py":"Python", ".js":"JavaScript", ".jsx":"JavaScript", ".mjs":"JavaScript", ".cjs":"JavaScript", ".ts":"TypeScript", ".tsx":"TypeScript", ".go":"Go", ".rs":"Rust", ".java":"Java", ".rb":"Ruby", ".php":"PHP", ".css":"CSS", ".scss":"SCSS", ".html":"HTML", ".json":"JSON", ".md":"Markdown", ".yml":"YAML", ".yaml":"YAML", ".toml":"TOML", ".sql":"SQL"}
def detect_language(path: str) -> str | None: return EXTENSIONS.get(Path(path).suffix.lower())
