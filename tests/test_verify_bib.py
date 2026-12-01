"""toolchain/writing/verify_bib_crossref.py, run as a script with Crossref replaced by a table: no network."""
import io
import json
import runpy
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "toolchain/writing/verify_bib_crossref.py"
GOOD = """@article{Good2020,
  title = {A Study of Merging},
  author = {Smith, Ann and Jones, Bo},
  year = 2020,
  volume = {7},
  pages = {10--20},
  doi = {10.1000/good}
}
"""
SECOND = GOOD.replace("Good2020", "Second2021").replace("10.1000/good", "10.1000/second")
NO_DOI = """@book{NoDoi1999,
  title = {A Book},
  author = {Roe, Cy},
  year = 1999,
  url = {https://example.org/book}
}
"""
RECORD = {"title": ["A Study of Merging"], "author": [{"family": "Smith"}, {"family": "Jones"}],
          "issued": {"date-parts": [[2020]]}, "volume": "7", "page": "10-20"}
CROSSREF = {"10.1000/good": RECORD, "10.1000/second": RECORD,
            "10.1000/wrongyear": RECORD | {"issued": {"date-parts": [[2019]]}}}


def run(monkeypatch, capsys, *files):
    """Exit code, printed text and the requests sent."""
    sent = []

    def urlopen(req, timeout=None):
        sent.append(req)
        doi = urllib.parse.unquote(req.full_url.split("/works/", 1)[1])
        if doi not in CROSSREF:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)
        return io.BytesIO(json.dumps({"message": CROSSREF[doi]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *map(str, files)])
    try:
        runpy.run_path(str(SCRIPT), run_name="__main__")
        code = 0
    except SystemExit as e:
        code = e.code or 0
    return code, capsys.readouterr().out, sent


def bib(tmp_path, text, name="refs.bib"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_all_entries_ok_exits_zero_with_a_summary(tmp_path, monkeypatch, capsys):
    code, out, _ = run(monkeypatch, capsys, bib(tmp_path, GOOD + "\n" + SECOND))
    assert code == 0
    assert out.count(" OK") == 2
    assert out.rstrip().splitlines()[-1] == "SUMMARY entries=2 ok=2 check=0 no_doi=0 doi_fail=0 unparsed=0"


def test_every_bibtex_block_of_a_markdown_file_is_read(tmp_path, monkeypatch, capsys):
    md = f"# notes\n\n```bibtex\n{GOOD}```\n\ntext between\n\n```bibtex\n{SECOND}```\n"
    code, out, sent = run(monkeypatch, capsys, bib(tmp_path, md, "notes.md"))
    assert "Good2020" in out and "Second2021" in out
    assert len(sent) == 2 and code == 0


def test_entry_without_doi_is_unchecked_and_fails(tmp_path, monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, bib(tmp_path, GOOD + "\n" + NO_DOI))
    assert code == 1
    assert "NoDoi1999" in out and "NO-DOI" in out and len(sent) == 1
    assert out.rstrip().splitlines()[-1] == "SUMMARY entries=2 ok=1 check=0 no_doi=1 doi_fail=0 unparsed=0"


def test_metadata_mismatch_fails(tmp_path, monkeypatch, capsys):
    code, out, _ = run(monkeypatch, capsys, bib(tmp_path, GOOD.replace("10.1000/good", "10.1000/wrongyear")))
    assert code == 1
    assert "CHECK" in out and "year 2020->2019" in out
    assert out.rstrip().splitlines()[-1] == "SUMMARY entries=1 ok=0 check=1 no_doi=0 doi_fail=0 unparsed=0"


def test_failed_lookup_fails(tmp_path, monkeypatch, capsys):
    code, out, _ = run(monkeypatch, capsys, bib(tmp_path, GOOD.replace("10.1000/good", "10.1000/unknown")))
    assert code == 1
    assert "DOI-FAIL" in out
    assert out.rstrip().splitlines()[-1] == "SUMMARY entries=1 ok=0 check=0 no_doi=0 doi_fail=1 unparsed=0"


def test_file_without_entries_fails(tmp_path, monkeypatch, capsys):
    code, out, sent = run(monkeypatch, capsys, bib(tmp_path, "% nothing here\n"))
    assert code == 1 and sent == []
    assert "no BibTeX entry" in out


@pytest.mark.parametrize("key,entry", [
    ("OneLine", "@misc{OneLine, title = {A Study of Merging}, year = 2020, doi = {10.1000/good}}\n"),
    ("Indented", "@book{Indented,\n  title = {A Study of Merging},\n  doi = {10.1000/good}\n  }\n"),
    ("SameLine", "@book{SameLine,\n  title = {A Study of Merging},\n  doi = {10.1000/good}}\n"),
    ("Spaced", "@book {Spaced,\n  title = {A Study of Merging},\n  doi = {10.1000/good}\n}\n"),
    ("Cut", "@book{Cut,\n  title = {A Study of Merging},\n"),
    ("Paren", "@article(Paren,\n  title = {A Study of Merging},\n  doi = {10.1000/good}\n)\n"),
    ("ParenLine", "@article(ParenLine, title = {A Study of Merging}, year = 2020, doi = {10.1000/good})\n"),
], ids=["one line", "brace indented", "brace on the last field's line", "space before the brace", "no closing brace",
        "parenthesis delimiters", "parenthesis delimiters, one line"])
@pytest.mark.parametrize("first", [True, False], ids=["before a good entry", "after a good entry"])
def test_entry_the_parser_cannot_read_is_named_and_fails(tmp_path, monkeypatch, capsys, key, entry, first):
    code, out, sent = run(monkeypatch, capsys, bib(tmp_path, entry + GOOD if first else GOOD + entry))
    assert code == 1
    lines = out.rstrip().splitlines()
    assert [x for x in lines if x.startswith(key)] == [f"{key:20} UNPARSED  no closing brace on a line of its own  -> not checked"]
    assert any(x.startswith("Good2020") and " OK" in x for x in lines) and len(sent) == 1
    assert lines[-1] == "SUMMARY entries=2 ok=1 check=0 no_doi=0 doi_fail=0 unparsed=1"


def test_string_and_comment_blocks_are_not_entries(tmp_path, monkeypatch, capsys):
    code, out, _ = run(monkeypatch, capsys, bib(tmp_path, "@string{jt = {A Journal}}\n@comment{a note}\n@preamble{\"x\"}\n@string(js = {B})\n" + GOOD))
    assert code == 0
    assert out.rstrip().splitlines()[-1] == "SUMMARY entries=1 ok=1 check=0 no_doi=0 doi_fail=0 unparsed=0"


@pytest.mark.parametrize("block", ["@comment{\n  doi = {10.1000/good}\n}\n", "@string{\n  doi = {10.1000/good}\n}\n"], ids=["comment", "string"])
def test_a_block_after_an_entry_is_not_read_as_part_of_it(tmp_path, monkeypatch, capsys, block):
    unread = "@book{SameLine,\n  title = {A Study of Merging},\n  doi = {10.1000/good}}\n"
    no_doi = "@book{NoDoi2020,\n  title = {A Study of Merging},\n  year = 2020}\n"
    code, out, sent = run(monkeypatch, capsys, bib(tmp_path, unread + block + no_doi + block))
    lines = out.rstrip().splitlines()
    assert code == 1 and sent == []
    assert [x.split()[:2] for x in lines[:-1]] == [["SameLine", "UNPARSED"], ["NoDoi2020", "UNPARSED"]]


def test_several_files_are_summed(tmp_path, monkeypatch, capsys):
    code, out, _ = run(monkeypatch, capsys, bib(tmp_path, GOOD, "a.bib"), bib(tmp_path, SECOND + "\n" + NO_DOI, "b.bib"))
    assert code == 1
    assert out.rstrip().splitlines()[-1] == "SUMMARY entries=3 ok=2 check=0 no_doi=1 doi_fail=0 unparsed=0"


def test_request_carries_no_personal_data(tmp_path, monkeypatch, capsys):
    _, _, sent = run(monkeypatch, capsys, bib(tmp_path, GOOD))
    req = sent[0]
    assert req.full_url == "https://api.crossref.org/works/10.1000/good"
    agent = req.get_header("User-agent")
    assert agent and "@" not in agent and "mailto" not in agent.lower()
    assert req.data is None and set(k.lower() for k in req.headers) == {"user-agent"}
