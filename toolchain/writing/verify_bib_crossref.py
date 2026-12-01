"""Check BibTeX entries against Crossref per DOI: title, year, volume, pages, first author, author count.

Usage: python3 -I toolchain/writing/verify_bib_crossref.py FILE.md|FILE.bib [FILE ...] (V120; costs no LLM tokens)

Reads every ```bibtex block of a Markdown file, or a whole .bib file. One line per entry, then a SUMMARY line.
Exit 1 if any entry differs from Crossref (CHECK), has no DOI (NO-DOI, not checked), could not be fetched
(DOI-FAIL) or could not be read (UNPARSED, not checked), or if a file holds no entry. An entry is read only
when it opens with a brace and ends with a closing brace on a line of its own. It compares metadata only: it cannot tell whether a
source supports the sentence that cites it. Sent to Crossref: the DOI and a generic client name, nothing else."""
import difflib, json, re, sys, time, urllib.parse, urllib.request

AGENT = "bib-metadata-check/1.0"
# BibTeX also allows parentheses as entry delimiters; such an entry is reported UNPARSED, not skipped.
OPENER = re.compile(r"@(\w+)\s*[{(]\s*([^,\s{}()]*)")
NOT_ENTRIES = ("comment", "string", "preamble")


def bibtex(text):
    blocks = re.findall(r"```bibtex(.*?)```", text, re.S)
    return "\n".join(blocks) if blocks else text


def entries(text):
    """(key, fields) per entry opener; fields is None for an entry that does not end with a brace on its own line."""
    # Cut at every opener, so a @comment or @string block never becomes part of the entry before it.
    starts = list(OPENER.finditer(text))
    out = []
    for m, nxt in zip(starts, starts[1:] + [None]):
        if m.group(1).lower() in NOT_ENTRIES:
            continue
        e = re.match(r"@\w+\{([^,]+),(.*?)\n\}", text[m.start():nxt.start() if nxt else len(text)], re.S)
        out.append((e.group(1), e.group(2)) if e else (m.group(2) or "(no key)", None))
    return out


def fld(b, k):
    m = re.search(rf"\b{k}\s*=\s*(?:\{{(.*?)\}}|([^,\n]+))\s*,?\s*(?:\n|$)", b + "\n", re.S)
    if not m:
        return ""
    return re.sub(r"[{}\\'\"]", "", m.group(1) if m.group(1) is not None else m.group(2)).strip()


def crossref(doi):
    req = urllib.request.Request("https://api.crossref.org/works/" + urllib.parse.quote(doi), headers={"User-Agent": AGENT})
    return json.load(urllib.request.urlopen(req, timeout=30))["message"]


def issues(b, r):
    ct = (r.get("title") or [""])[0]
    au = [a.get("family", "") for a in (r.get("author") or [])]
    cy = str((r.get("issued", {}).get("date-parts") or [[None]])[0][0])
    iss = []
    if difflib.SequenceMatcher(None, fld(b, "title").lower(), ct.lower()).ratio() < 0.85: iss.append(f"title vs '{ct[:90]}'")
    if cy != fld(b, "year"): iss.append(f"year {fld(b, 'year')}->{cy}")
    if fld(b, "volume") and fld(b, "volume") != r.get("volume", ""): iss.append(f"vol {fld(b, 'volume')}->{r.get('volume', '')}")
    if fld(b, "pages") and fld(b, "pages").replace("--", "-") != r.get("page", ""): iss.append(f"pages {fld(b, 'pages')}->{r.get('page', '')}")
    if au and au[0].lower() not in fld(b, "author").split(",")[0].lower(): iss.append(f"1st author -> {au[0]}")
    n_bib = len(fld(b, "author").split(" and ")) if fld(b, "author") else 0
    if au and n_bib and n_bib != len(au): iss.append(f"author count {n_bib}->{len(au)} ({', '.join(au)})")
    return iss


def main(paths):
    n = {"entries": 0, "ok": 0, "check": 0, "no_doi": 0, "doi_fail": 0, "unparsed": 0}
    empty = 0
    for path in paths:
        found = entries(bibtex(open(path).read()))
        if not found:
            print(f"{path}: no BibTeX entry found")
            empty += 1
        for key, b in found:
            n["entries"] += 1
            if b is None:
                print(f"{key:20} UNPARSED  no closing brace on a line of its own  -> not checked")
                n["unparsed"] += 1
                continue
            doi = fld(b, "doi")
            if not doi:
                print(f"{key:20} NO-DOI  url={fld(b, 'url')[:70]}  -> check by hand")
                n["no_doi"] += 1
                continue
            try:
                r = crossref(doi)
            except Exception as e:
                print(f"{key:20} DOI-FAIL {doi} {e}")
                n["doi_fail"] += 1
                continue
            iss = issues(b, r)
            n["check" if iss else "ok"] += 1
            print(f"{key:20} {'OK' if not iss else 'CHECK'}  {'; '.join(iss)}")
            time.sleep(1)
    print("SUMMARY " + " ".join(f"{k}={v}" for k, v in n.items()))
    return 1 if empty or n["entries"] != n["ok"] else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
