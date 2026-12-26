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


def test_pdf_asset_schedule_preserves_units_notes_and_only_requested_rows():
    import reader

    text = """(In thousands)
At June 30: Notes 2024 2023
Assets
Inventory C 1,200 994
Total current assets 5,234 5,304
Deferred taxes H 330 305
Total assets $ 7,050 $ 7,104
Liabilities and equity
Deferred taxes H 15 18
Consolidated Balance Sheets"""
    slices, _ = reader._parse(reader._balance_table(text))
    table = next(iter(slices.values()))["content"]
    result = reader._trim_rows(table, "Inventory and total current assets")
    assert "In thousands" in result and "2024 | 2023" in result
    assert "| Inventory | C | 1,200 | 994 |" in result
    assert "Total current assets" in result and "Total assets" not in result
    assert "Deferred taxes" not in result
    taxes = reader._trim_rows(table, "Deferred taxes")
    assert "330 | 305" in taxes and "15 | 18" not in taxes
    assert reader._balance_table(text.replace("Notes", "")) == ""
