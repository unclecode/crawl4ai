from lxml import html

from crawl4ai import LLMConfig, LLMTableExtraction


def chunks_for(markup):
    strategy = LLMTableExtraction(
        llm_config=LLMConfig(provider="local/test", api_token="unused"),
        chunk_token_threshold=1,
    )
    chunks, _ = strategy._create_smart_chunks(markup)
    return [html.fromstring(chunk) for chunk in chunks]


def test_chunks_keep_all_body_groups_and_repeat_only_the_header():
    chunks = chunks_for("""
        <table>
          <tbody><tr><th>City</th></tr><tr><td>Oslo</td></tr></tbody>
          <tbody><tr><td>Lima</td></tr></tbody>
          <tfoot><tr><td>Total</td></tr></tfoot>
        </table>
    """)
    assert [chunk.xpath("./tbody/tr/td/text()") for chunk in chunks] == [["Oslo"], ["Lima"]]
    assert all(chunk.xpath("./thead/tr/th/text()") == ["City"] for chunk in chunks)
    assert [chunk.xpath("./tfoot/tr/td/text()") for chunk in chunks] == [[], ["Total"]]


def test_chunks_keep_nested_rows_inside_their_cell_and_footer_out_of_body():
    chunks = chunks_for("""
        <table>
          <tr><td><table><tr><td>detail</td></tr></table></td></tr>
          <tfoot><tr><td>Total</td></tr></tfoot>
        </table>
    """)
    assert len(chunks) == 1
    assert chunks[0].xpath("./tbody/tr/td/table/tr/td/text()") == ["detail"]
    assert chunks[0].xpath("./tfoot/tr/td/text()") == ["Total"]
