"""Checks the Romanian text (ro_aligned.qmd) line by line against the English (source_en.qmd) and, only if nothing differs, writes
articol_ro.qmd. Compared per line: blank lines, citations and cross-references, table cells, the marks † and ‡, the numbers with
their signs and in their order, and the formulas (equal after the Romanian decimal comma and the translated words are undone).
Not compared: the wording. usage: assemble_ro.py     exit 0 if no line differs"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
en = (HERE / "source_en.qmd").read_text().split("\n")[:-1]
ro = (HERE / "ro_aligned.qmd").read_text().split("\n")[:-1]
WORDS = {"întârziere": "delay", "aproape": "close", "și": "and", "deservite": "served", "frânare": "braking", "acc. pătrat": "sq. acc."}
HEAD = """---
title: "{title}"
author:
  - name: Catalin Niculescu
date: today
lang: ro
author-title: "Autor"
abstract-title: "Rezumat"
abstract: |
{abstract}
keywords: {keywords}
bibliography: ../qmd/references.bib
format:
  html:
    toc: true
    toc-title: "Cuprins"
    number-sections: true
    embed-resources: true
---"""
MASK = re.compile(r"\[@[^\]]*\]|@[a-z]+-[A-Za-z0-9-]+|\{#[^}]*\}|fig_[a-z_]+\.svg|\b1\.27\.1\b|R412-12|ISO 15622|No\. 157|[Nn]r\. 157")
MATH = re.compile(r"\$[^$]*\$")


def numbers(s: str, roman: bool) -> list:
    """The numbers outside the formulas, signed, in their order, in one notation."""
    s = MASK.sub(" ", MATH.sub(" ", s))
    if roman:
        return [m.group(1).replace("−", "-") + m.group(2).rstrip(".").replace(".", "").replace(",", ".") for m in re.finditer(r"([+\-−]?)(\d[\d.]*(?:,\d+)?)", s)]
    s = re.sub(r"(\d),(?=\s|$)", r"\1 ,", s)
    return [m.group(1).replace("−", "-") + m.group(2).replace(",", "") for m in re.finditer(r"([+\-−]?)(\d[\d,]*(?:\.\d+)?)", s)]


def as_english(formula: str) -> str:
    formula = formula.replace("{,}", ".")
    for a, b in WORDS.items():
        formula = formula.replace("\\text{" + a + "}", "\\text{" + b + "}")
    return formula


bad = []
if len(en) != len(ro):
    bad.append(f"line counts differ: {len(en)} against {len(ro)}")
inside = False
for i, (x, y) in enumerate(zip(en, ro), 1):
    if x.startswith("$$"):
        inside = not inside
        if x != y:
            bad.append(f"{i}: formula fence differs")
        continue
    if inside:     # a line of a displayed formula
        if as_english(y) != x:
            bad.append(f"{i}: displayed formula differs")
        continue
    if x in ("---", "author:", "  - name: Catalin Niculescu", "date: today", "abstract: |", "bibliography: references.bib"):
        if x != y:
            bad.append(f"{i}: header line differs")
        continue
    if x.startswith(("title:", "keywords:")):
        if not y.startswith(x.split(":")[0] + ":") or len(y) < len(x.split(":")[0]) + 8 or numbers(x, False) != numbers(y, True):
            bad.append(f"{i}: {x.split(':')[0]} missing or its numbers differ")
        continue
    if bool(x.strip()) != bool(y.strip()):
        bad.append(f"{i}: blank against text")
    if sorted(re.findall(r"@[A-Za-z][A-Za-z0-9-]*", x)) != sorted(re.findall(r"@[A-Za-z][A-Za-z0-9-]*", y)):
        bad.append(f"{i}: citations or cross-references differ")
    if x.lstrip().startswith("|") and x.count("|") != y.count("|"):
        bad.append(f"{i}: table cells {x.count('|')} against {y.count('|')}")
    if (x.count("†"), x.count("‡")) != (y.count("†"), y.count("‡")):
        bad.append(f"{i}: the marks † or ‡ differ")
    if [as_english(m) for m in MATH.findall(y)] != MATH.findall(x):
        bad.append(f"{i}: formulas in the text differ")
    a, b = numbers(x, False), numbers(y, True)
    if a != b:
        bad.append(f"{i}: numbers differ: english {[v for v in a if v not in b][:5] or a[:8]}, romanian {[v for v in b if v not in a][:5] or b[:8]}")
print(f"{len(ro)} lines checked; {len(bad)} findings")
print("\n".join(bad[:60]))
if bad:
    sys.exit(1)
end = ro.index("---", 1)
head = ro[:end + 1]
value = lambda k: next(l for l in head if l.startswith(k + ":")).split(":", 1)[1].strip()
abstract = []
for l in head[head.index("abstract: |") + 1:]:
    if not l.startswith("  "):
        break
    abstract.append(l)
out = HEAD.format(title=value("title").strip('"'), abstract="\n".join(abstract), keywords=value("keywords")).split("\n") + ro[end + 1:]
(HERE / "articol_ro.qmd").write_text("\n".join(out) + "\n")
print("articol_ro.qmd written")
