import reader


def test_version_query_prefers_requirements_over_overview():
    slices, _ = reader._parse("""
        <h2>Abstract</h2><p>Runtime support for widget annotations is proposed.</p>
        <h2>Compatibility</h2><p>Widget annotations require release 4.1.
        Runtime support is available since 4.3.</p>""")
    first = reader._rank_slices(slices, "widget annotations runtime version")[0]
    assert "4.1" in first["content"] and "4.3" in first["content"]
