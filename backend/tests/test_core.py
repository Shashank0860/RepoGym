import io, stat, zipfile
import pytest
from repogym.ingestion.security import validate_github_url, extract_zip
from repogym.analysis.languages import detect_language
from repogym.analysis.parser import python_symbols, js_symbols, imports
from repogym.analysis.service import top_level_directories

def test_github_url_validation():
    assert validate_github_url("https://github.com/openai/example")==("openai","example")
    for value in ("http://github.com/a/b","https://evil.test/a/b","https://github.com/a/b/../../x"):
        with pytest.raises(ValueError): validate_github_url(value)

def test_zip_rejects_traversal(tmp_path):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z: z.writestr("../escape.py","pass")
    with pytest.raises(ValueError): extract_zip(b.getvalue(),tmp_path/"out")

def test_zip_rejects_symlinks_and_special_files(tmp_path):
    for file_type in (stat.S_IFLNK,stat.S_IFIFO):
        b=io.BytesIO();info=zipfile.ZipInfo("src/link.py");info.create_system=3;info.external_attr=(file_type|0o777)<<16
        with zipfile.ZipFile(b,"w") as z:z.writestr(info,"../../outside.py")
        with pytest.raises(ValueError,match="symlink|special file"):extract_zip(b.getvalue(),tmp_path/f"out-{file_type}")

def test_zip_enforces_declared_expanded_size_and_file_count(tmp_path,monkeypatch):
    from repogym.ingestion import security
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w",compression=zipfile.ZIP_DEFLATED) as z:z.writestr("src/large.py","x"*1000)
    monkeypatch.setattr(security.settings,"max_extract_bytes",100)
    with pytest.raises(ValueError,match="extracted size limit"):extract_zip(b.getvalue(),tmp_path/"large")
    monkeypatch.setattr(security.settings,"max_extract_bytes",2000);monkeypatch.setattr(security.settings,"max_files",1)
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("one.py","pass");z.writestr("two.py","pass")
    with pytest.raises(ValueError,match="too many files"):extract_zip(b.getvalue(),tmp_path/"many")

def test_zip_filters_generated_and_binary(tmp_path):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        z.writestr("src/main.py","def ok(): pass")
        z.writestr("node_modules/x.js","bad")
        z.writestr("image.png",b"\0\1")
    assert extract_zip(b.getvalue(),tmp_path/"out")==["src/main.py"]

def test_zip_relative_destination(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z: z.writestr("src/main.py","def ready(): pass")
    assert extract_zip(b.getvalue(),__import__("pathlib").Path("data/repo"))==["src/main.py"]

def test_language_and_symbols():
    assert detect_language("src/app.tsx")=="TypeScript"
    assert {x["name"] for x in python_symbols("class Box:\n def go(self): pass\ndef run(): pass")}=={"Box","go","run"}

def test_javascript_symbols():
    assert {x["name"] for x in js_symbols("export function greet() {}\nclass App {}", "JavaScript")}=={"greet","App"}

def test_dependency_indexing():
    assert imports("from pathlib import Path\nimport os", "Python")==["pathlib","os"]
    assert imports("import React from 'react'; const x = require('x')", "JavaScript")==["react","x"]

def test_top_level_directories_are_names(tmp_path):
    (tmp_path/"backend").mkdir()
    (tmp_path/"frontend").mkdir()
    (tmp_path/"node_modules").mkdir()
    assert top_level_directories(tmp_path)==["backend","frontend"]
