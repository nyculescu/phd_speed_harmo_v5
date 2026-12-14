"""The English text to translate: the paper without the author's checklist and the source comments, one paragraph per line.
usage: make_source.py     writes source_en.qmd"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
t = (HERE.parent / "qmd" / "index.qmd").read_text()
a = t.index("::: {.callout-important}")
b = t.index("\n:::\n", a) + len("\n:::\n")
assert "Author's checklist before submission" in t[a:b]
t = t[:a] + t[b:]
t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
lines = [l.rstrip() for l in t.splitlines()]
out = []
for l in lines:     # no run of blank lines
    if l or (out and out[-1]):
        out.append(l)
text = "\n".join(out).strip("\n") + "\n"
print("visible notes kept:", sum("[TODO" in l or "[DECISION" in l for l in out))
(HERE / "source_en.qmd").write_text(text)
cut = next(i for i, l in enumerate(out) if l.startswith("## Protocol"))
(HERE / "parts").mkdir(exist_ok=True)
# the halves given to the translators are not rewritten here; see parts/

print(len(out), "lines;", cut, "in part a;", len(out) - cut, "in part b;", len(text.split()), "words")
