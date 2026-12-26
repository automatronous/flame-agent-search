import reader


def test_version_query_prefers_requirements_over_overview():
    slices, _ = reader._parse("""
        <h2>Abstract</h2><p>Runtime support for widget annotations is proposed.</p>
        <h2>Compatibility</h2><p>Widget annotations require release 4.1.
        Runtime support is available since 4.3.</p>""")
    first = reader._rank_slices(slices, "widget annotations runtime version")[0]
    assert "4.1" in first["content"] and "4.3" in first["content"]


def test_requested_table_beats_document_metadata_and_keeps_named_rows(monkeypatch):
    labels = ["alpha", "beta"] + [f"other{i}" for i in range(18)]
    rows = "".join(f"<tr><td>{label}</td><td>{i + 1}.0</td></tr>" for i, label in enumerate(labels))
    html = ("""<h1>Library retirement proposal</h1><p>Status: Accepted</p>
               <h2>Schedule</h2><table><tr><th>Module</th><th>Release</th></tr>"""
            + rows + "</table>")
    slices, notes = reader._parse(html)
    monkeypatch.setattr(reader, "_page", lambda *args: (html, slices, notes))
    url = "https://example.org/schedule"
    query = "accepted library retirement proposal table alpha beta"
    first = reader.inspect_url(url, query)["outline"][0]
    assert first["kind"] == "table"
    result = reader.open_slice(url, first["slice_id"])["content"]
    assert "| Module | Release |" in result
    assert "| alpha | 1.0 |" in result and "| beta | 2.0 |" in result
    assert "other" not in result


def test_year_of_event_in_layout_cell_beats_navigation():
    intro = "City Museum history and visitor services. " * 18
    html = ("<h1>City Museum history</h1><p>City Museum visitor services and archive.</p>"
            "<table><tr><td>" + intro + "The City Museum was inaugurated in 1910. "
            "The mayor attended. Crowds filled the plaza.</td></tr></table>")
    slices, _ = reader._parse(html)
    first = reader._rank_slices(slices, "City Museum history dedication year")[0]
    assert first["kind"] == "section"
    assert "1910" in first["content"]
    assert len(first["content"]) < 200


def test_short_ranked_table_keeps_exact_region_and_headers():
    header = "| Rank | Region | Before | After | Change |\n| --- | --- | --- | --- | --- |"
    target = "| 2 | North | 3,100 | 3,900 | 800 |"
    table = header + "\n| 1 | North Coast | 4,200 | 4,600 | 400 |\n" + target
    assert reader._trim_rows(table, "North population change") == header + "\n" + target
    assert reader._trim_rows(table, "Regional population change") == table
