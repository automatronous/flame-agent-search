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
