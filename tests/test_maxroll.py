import asyncio
from pathlib import Path

import pytest
from pypdf import PdfReader

from website_to_pdf.fetch import ConversionError
from website_to_pdf.maxroll import capture_planner, hover_details, permitted_resource, planner_id
from website_to_pdf.pdf import render_pdf

URL = 'https://maxroll.gg/d4/planner/7vu83u0t#3'


def test_detects_build_and_preserves_fragment():
    assert planner_id(URL) == '7vu83u0t'
    assert planner_id('https://example.com') is None
    assert planner_id('https://maxroll.gg.evil.test/d4/planner/7vu83u0t') is None
    assert planner_id('http://maxroll.gg/d4/planner/7vu83u0t') is None


@pytest.mark.parametrize('url', [
    'http://127.0.0.1/private', 'https://maxroll.gg.evil.test/assets/app.js',
    'https://planners.maxroll.gg/profiles/save/d4/7vu83u0t',
    'https://planners.maxroll.gg/profiles/load/d4/different',
    'https://user:pass@maxroll.gg/assets/app.js', 'file:///etc/passwd',
    'https://assets-ng.maxroll.gg/other-game/data.json',
])
def test_resource_scope_excludes_unrelated_and_write_endpoints(url):
    assert not permitted_resource(url, '7vu83u0t')


def test_includes_public_planner_assets():
    for url in [URL, 'https://maxroll.gg/assets/app.js',
                'https://planners.maxroll.gg/profiles/load/d4/7vu83u0t',
                'https://assets-ng.maxroll.gg/d4-tools/game/data.json']:
        assert permitted_resource(url, '7vu83u0t')


def test_interactive_fixture_produces_searchable_report_and_diagrams(monkeypatch, tmp_path):
    source = (Path(__file__).parent / 'fixtures' / 'maxroll_planner.html').read_bytes()
    fetched = []

    def fetch(url, **kwargs):
        fetched.append(url)
        result = (source, 'text/html; charset=utf-8', url)
        return (*result, 200) if kwargs.get('include_status') else result

    monkeypatch.setattr('website_to_pdf.maxroll.fetch_resource', fetch)
    title, document, warnings = asyncio.run(capture_planner(URL))
    assert title == 'Fixture Warlock Build'
    assert 'Variant: <b>Endgame</b>' in document
    assert 'javascript:' not in document
    assert 'Glyph level 100' in document
    assert warnings == []
    # Browsers keep the variant fragment locally and never transmit it in HTTP.
    assert fetched == [URL.split('#')[0]]
    destination = tmp_path / 'maxroll.pdf'
    render_pdf(document, destination)
    reader = PdfReader(destination)
    text = '\n'.join(page.extract_text() for page in reader.pages)
    for expected in ['Endgame', 'Crown of Testing', '2,004 Armor', 'Rank 15',
                     'Superiority', 'Start / Superiority', '46,922', 'Skill Rotation']:
        assert expected in text
    assert sum(len(page.images) for page in reader.pages) >= 4


def test_rejects_unsupported_planner_fragment():
    with pytest.raises(ConversionError, match='variant'):
        planner_id('https://maxroll.gg/d4/planner/7vu83u0t#invalid')


def test_reads_hover_details_from_a_clipped_node_without_clicking():
    from playwright.async_api import async_playwright

    async def run():
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            try:
                page = await browser.new_page()
                await page.set_content('''<div style="width:10px;height:10px;overflow:hidden">
                  <button id="node" style="margin-left:200px" onclick="throw Error('must not click')"
                    onmouseover="tip.hidden=false" onmouseout="tip.hidden=true">Allocated skill</button>
                  </div><div class="d4t-GameTooltip" id="tip" hidden>Rank 15: Fire damage</div>''')
                warnings = []
                details = await hover_details(page, page.locator('#node'), 10, warnings, 'Skills')
                assert details[0]['text'] == 'Rank 15: Fire damage'
                assert warnings == []
            finally:
                await browser.close()

    asyncio.run(run())
