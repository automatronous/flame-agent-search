import finder


def test_cutoff_excludes_future_releases_and_counts_distinct_lts_series():
    rows = [
        ("https://docs.example.org/next", "Example 7.0 released", "LTS April 3, 2025"),
        ("https://docs.example.org/current", "Example 6.0 release notes", "LTS April 2, 2025"),
        ("https://docs.example.org/copy", "Example 6.0 released", "LTS April 2, 2025"),
        ("https://docs.example.org/2022/jan/01/old", "Example 5.0 released", "LTS until April 1, 2025"),
    ]
    query = "Example latest LTS series as of April 2, 2025 release date"
    previous = query.replace("latest", "previous to latest")
    assert finder._lts_search(query)[0] == finder._lts_search(previous)[0]
    assert finder._lts_search(query)[0].endswith("before:2025-04-03")
    assert finder._rank(rows, query, None, None)["results"][0]["date"] == "2025-04-02"
    assert finder._rank(rows, previous, None, None)["results"][0]["date"] == "2022-01-01"
    assert finder._lts_search("Example release notes") is None
