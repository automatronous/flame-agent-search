import finder


def test_issuer_report_matches_requested_fiscal_year_not_comparison_year():
    query = "Acme 2022 annual report consolidated balance sheet inventory total assets 2022 2021"
    rows = [
        ("https://www.sec.gov/index.htm", "Acme 2022 10-K", query),
        ("https://www.acme.com/Acme_Annual_Report_2021.pdf", "Report", query),
        ("https://www.other.com/Acme_Annual_Report_2022.pdf", "Report", query),
        ("https://www.acme.com/Acme_Annual_Report_2022.pdf", "Report", ""),
    ]
    first = finder._rank(rows, query, None, None)["results"][0]
    assert first["url"] == rows[-1][0]
    assert first["trust"] >= 0.85
    assert finder._rank(rows[:-1], query, None, None)["results"][0]["url"] == rows[0][0]
