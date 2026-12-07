import asyncio
from pathlib import Path

from pypdf import PdfReader

from website_to_pdf.guide import GuideNetwork, capture_guide, guide_path
from website_to_pdf.pdf import render_pdf

URL = 'https://maxroll.gg/d4/build-guides/auradin-guide'


def test_guide_detection_and_resource_scope():
    assert guide_path(URL) == '/d4/build-guides/auradin-guide'
    assert guide_path(URL + '#equipment') == guide_path(URL)
    assert guide_path('https://maxroll.gg.evil.test/d4/build-guides/auradin-guide') is None
    network = GuideNetwork(guide_path(URL))
    assert network.allowed('https://assets-ng.maxroll.gg/wordpress/diagram.png')
    assert not network.allowed('https://maxroll.gg/d4/build-guides/unrelated')
    assert not network.allowed('http://127.0.0.1/secret')
    assert not network.allowed('https://planners.maxroll.gg/profiles/load/d4/12345678')
    network.build_ids.add('12345678')
    assert network.allowed('https://planners.maxroll.gg/profiles/load/d4/12345678')
    assert not network.allowed('https://planners.maxroll.gg/profiles/save/d4/12345678')


def test_guide_keeps_images_answers_and_selected_variant(monkeypatch, tmp_path):
    source = (Path(__file__).parent / 'fixtures' / 'maxroll_guide.html').read_bytes()
    fetched = []

    def fetch(url, **kwargs):
        fetched.append(url)
        result = (source, 'text/html', url)
        return (*result, 200) if kwargs.get('include_status') else result

    monkeypatch.setattr('website_to_pdf.guide.fetch_resource', fetch)
    monkeypatch.setattr('website_to_pdf.maxroll.fetch_resource', fetch)
    title, document, warnings = asyncio.run(capture_guide(URL))
    assert title == 'Auradin Fixture Guide'
    assert 'Complete collapsed answer' in document
    assert 'Earlier changelog detail' in document
    assert 'Selected Endgame variant text' in document
    assert 'Wrong starter variant text' not in document
    assert 'data:image/png;base64,' in document
    assert warnings == []
    assert fetched == [URL]
    output = tmp_path / 'guide.pdf'
    render_pdf(document, output)
    reader = PdfReader(output)
    text = '\n'.join(page.extract_text() for page in reader.pages)
    assert 'wolves inherit the aura' in text
    assert 'Guide illustration' in text
    assert sum(len(page.images) for page in reader.pages) >= 3
