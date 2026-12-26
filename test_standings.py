import finder
import reader


def test_overall_standings_use_team_column_after_group():
    query = "2030 Example Cup final standings all rounds Falcons GF"
    rows = [
        ("https://example.org/2030_Example_Cup_final", "2030 Example Cup final", query),
        ("https://example.org/Falcons_at_the_2030_Example_Cup", "Falcons at the 2030 Example Cup", query),
        ("https://example.org/2030_Example_Cup", "2030 Example Cup", query),
    ]
    assert finder._rank(rows, query, None, None)["results"][0]["url"] == rows[2][0]
    tables = {
        "group": {"kind": "table", "title": "Group C", "content":
                  "| Pos | Team | GF |\n| --- | --- | --- |\n| 1 | Falcons | 5 |"},
        "all": {"kind": "table", "title": "Overall standings", "content":
                "| Pos | Grp | Team | GF |\n| --- | --- | --- | --- |\n"
                "| 1 | B | Lions | 8 |\n| 2 | C | Falcons | 7 |"},
    }
    first = reader._rank_slices(tables, query)[0]
    result = reader._trim_rows(first["content"], query)
    assert "Falcons | 7" in result and "Lions" not in result
