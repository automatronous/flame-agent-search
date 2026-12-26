import finder


def test_exact_report_beats_briefs_and_other_volumes():
    query = "Example v. Agency, 250 U.S. 17 (1920) majority opinion rule"
    rows = [
        ("https://www.supremecourt.gov/DocketPDF/brief.pdf", query, query),
        ("https://tile.loc.gov/usrep251017.pdf", query, ""),
        ("https://example.com/usrep250017.pdf", query, ""),
        ("https://tile.loc.gov/usrep250017.pdf", "Scanned report", ""),
    ]
    results = finder._rank(rows, query, None, None)["results"]
    assert results[0]["url"] == rows[-1][0]
    assert "exact U.S. Reports" in results[0]["why"]


def test_metadata_resolves_only_for_matching_citation():
    record = "https://www.govinfo.gov/metadata/granule/USREPORTS-250/USREPORTS-250-17/mods.xml"
    rows = [(record, "Example v. Agency", "")]
    rank = lambda q: finder._rank(rows, q, None, None)["results"][0]["url"]
    assert rank("Example v. Agency 250 U.S. 17").endswith("/usrep250017/usrep250017.pdf")
    assert rank("Example v. Agency 250 U.S. 18") == rows[0][0]


def test_appellate_opinion_precedes_docket():
    query = "Example v. Agency Fifth Amendment holding"
    rows = [
        ("https://ecf.ca1.uscourts.gov/docket", query, query),
        ("https://ecf.ca1.uscourts.gov/opndir/example.pdf", "Opinion", "Example v. Agency"),
    ]
    assert finder._rank(rows, query, None, None)["results"][0]["url"] == rows[1][0]


def test_majority_holding_opens_independently_of_later_queries(monkeypatch):
    import reader

    html = """<h2>Page 1</h2><p>Syllabus. Example v. Agency. Permit renewal.</p>
    <h2>Page 2</h2><p>Opinion of the Court. The agency argued that permit renewal
    was optional. Background facts follow. Several witnesses appeared.
    The record was completed. We hold that permit rene- wal is mandatory.
    No discretion remains. The order is affirmed.</p>"""
    slices, warnings = reader._parse(html)
    monkeypatch.setattr(reader, "_page", lambda *args: (html, slices, warnings))
    url = "https://example.org/opinion.pdf"
    query = "Example v. Agency majority opinion permit renewal holding"
    first = reader.inspect_url(url, query)["outline"][0]
    reader.inspect_url(url, "witnesses")
    content = reader.open_slice(url, first["slice_id"])["content"]
    assert "permit renewal is mandatory" in content
    assert "optional" not in content
    assert first["tokens"] == (len(content.encode()) + 3) // 4
    assert not reader.open_slice(url, "s2.p999")["content"]
