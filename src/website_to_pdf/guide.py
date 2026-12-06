"""Rendered Maxroll guides, including lazy diagrams, images and disclosure answers."""

import asyncio
import re
from base64 import b64encode
from datetime import UTC, datetime
from html import escape
from urllib.parse import urlsplit

import bleach
from lxml import html
from playwright.async_api import TimeoutError as BrowserTimeout
from playwright.async_api import async_playwright

from website_to_pdf.document import TAGS
from website_to_pdf.fetch import ConversionError, fetch_resource
from website_to_pdf.maxroll import PlannerNetwork, capture_board, capture_skill_diagram, diagram_png

GUIDE_PATH = re.compile(r'/d4/build-guides/[a-z0-9-]+/?$')
MAX_FIGURES = 80


def guide_path(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme == 'https' and parts.hostname == 'maxroll.gg'
                and parts.username is None and parts.password is None
                and parts.port in {None, 443} and GUIDE_PATH.fullmatch(parts.path)):
            return parts.path.rstrip('/')
    except ValueError:
        pass
    return None


class GuideNetwork(PlannerNetwork):
    def __init__(self, path):
        super().__init__('guide')
        self.path = path
        self.build_ids = set()

    def allowed(self, url):
        try:
            parts = urlsplit(url)
            if (parts.scheme != 'https' or parts.username is not None or parts.password is not None
                    or parts.port not in {None, 443}):
                return False
        except ValueError:
            return False
        if parts.hostname == 'maxroll.gg':
            return (parts.path.rstrip('/') == self.path or parts.path.startswith('/assets/')
                    or parts.path in {'/__manifest', '/api/me', '/api/twitch'})
        if parts.hostname == 'assets-ng.maxroll.gg':
            return parts.path.startswith(('/d4-tools/', '/images/d4/', '/wordpress/', '/images/team/'))
        if parts.hostname == 'imgproxy.maxroll.gg':
            return bool(re.search(r'\.(webp|png|jpe?g|avif)$', parts.path))
        if parts.hostname == 'img.youtube.com':
            return bool(re.fullmatch(r'/vi/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.jpg', parts.path))
        if parts.hostname == 'planners.maxroll.gg':
            return any(parts.path == f'/profiles/load/d4/{build}' for build in self.build_ids)
        return False


def guide_document(title, url, content, warnings):
    # Source image URLs never enter this document. Only converter-created PNGs do.
    def attributes(tag, name, value):
        if tag == 'img':
            return name == 'alt' or (name == 'src' and value.startswith('data:image/png;base64,'))
        return tag == 'a' and name == 'href'

    content = bleach.clean(content, tags=TAGS | {'figure', 'figcaption', 'img'},
                           attributes=attributes, protocols={'http', 'https', 'mailto', 'data'},
                           strip=True)
    captured = datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')
    notices = ''.join('<li>' + escape(warning) + '</li>' for warning in warnings)
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';
style-src 'unsafe-inline'; img-src data:"><title>{escape(title)}</title><style>
body {{ font:11pt/1.55 Arial,sans-serif; color:#20252b; overflow-wrap:anywhere; }}
h1 {{ font-size:24pt; line-height:1.2; }} h2 {{ font-size:20pt; break-before:page; }}
h2,h3,h4 {{ break-after:avoid; }} header {{ border-bottom:1px solid #ccd5db; }}
.meta,figcaption {{ font-size:9pt; color:#4c5964; }} a {{ color:#245b75; }}
figure {{ margin:16px 0; break-inside:avoid; }} img {{ display:block; max-width:100%;
max-height:225mm; width:auto; height:auto; margin:10px auto; }}
table {{ border-collapse:collapse; width:100%; }} td,th {{ border:1px solid #ddd; padding:5px; }}
blockquote {{ border-left:3px solid #ddd; margin-left:0; padding-left:16px; }}
</style></head><body><header><h1>{escape(title)}</h1>
<p class="meta">Source: <a href="{escape(url, quote=True)}">{escape(url)}</a><br>
Captured: {captured}</p></header><p>Rendered guide with the displayed build variant,
expanded FAQ and changelog answers, and embedded images. Videos remain links.</p>
<ul>{notices}</ul><main>{content}</main></body></html>'''


# Serialize the article once its figures have been captured. Keep collapsed answer
# regions, while omitting hidden alternate build variants and unrelated controls.
SERIALIZE_ARTICLE = r'''(root, captures) => {
  const {figures, fragments={}} = captures;
  function copy(node) {
    if (node.nodeType === Node.TEXT_NODE) return document.createTextNode(node.textContent);
    if (node.nodeType !== Node.ELEMENT_NODE) return null;
    const fragmentKey = node.getAttribute('data-pdf-fragment');
    if (fragmentKey && fragments[fragmentKey]) {
      const block = document.createElement('div'); block.innerHTML = fragments[fragmentKey];
      return block;
    }
    const key = node.getAttribute('data-pdf-figure');
    if (key && figures[key]) {
      const figure = document.createElement('figure');
      const image = document.createElement('img');
      image.src = figures[key].src; image.alt = figures[key].caption;
      figure.appendChild(image);
      const caption = document.createElement('figcaption');
      caption.textContent = figures[key].caption; figure.appendChild(caption);
      return figure;
    }
    if (node.matches('script,style,svg,iframe,video,canvas,input,select,textarea,'
      + '[data-pogo], [class*="_VariantBar"]')) return null;
    const answer = node.matches('[class*="ArticleAccordion__itemContent"],'
      + '[class*="ArticleChangelog__itemContent"],details');
    if (!answer && (node.hidden || getComputedStyle(node).display === 'none')) return null;
    if (node.matches('img')) return null; // Uncaptured images are never remotely loaded by the PDF.
    const result = document.createElement(node.tagName === 'BUTTON' ? 'span' : node.tagName.toLowerCase());
    if (node.tagName === 'A' && /^https?:|^mailto:/.test(node.href)) result.href = node.href;
    const children = node.shadowRoot ? node.shadowRoot.childNodes : node.childNodes;
    for (const child of children) { const item = copy(child); if (item) result.appendChild(item); }
    return result;
  }
  return copy(root).innerHTML;
}'''


async def capture_guide(url, progress=None):
    path = guide_path(url)
    if not path:
        raise ConversionError('Use an https://maxroll.gg/d4/build-guides/GUIDE URL.')
    network = GuideNetwork(path)
    # Discover public planner references in this guide; unrelated profiles stay blocked.
    source, content_type, final_url = await asyncio.to_thread(
        fetch_resource, url, allowed_url=network.allowed, deadline=network.deadline)
    network.build_ids.update(re.findall(rb'/d4/planner/([A-Za-z0-9]{8,9})', source))
    network.build_ids = {build.decode('ascii') for build in network.build_ids}
    network.cache[final_url.split('#')[0]] = (source, content_type, 200)
    network.total_bytes = len(source)
    warnings = []
    figures = {}
    fragments = {}
    source_images = {}
    for image in html.fromstring(source).xpath('//img[@src]'):
        if image.get('alt') and network.allowed(image.get('src')):
            source_images[image.get('alt')] = image.get('src')

    def report(message):
        if progress:
            progress(message)

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=['--disable-quic', '--disable-background-networking',
            '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
        try:
            context = await browser.new_context(viewport={'width': 1440, 'height': 1500},
                                                service_workers='block', accept_downloads=False)
            await context.route('**/*', network.route)
            await context.route_web_socket('**/*', lambda socket: socket.close())
            page = await context.new_page()
            page.set_default_timeout(15000)
            await page.goto(url, wait_until='domcontentloaded', timeout=60000)
            root = page.locator('#main-article')
            await root.locator('h2').first.wait_for(timeout=45000)
            title = await page.locator('h1').first.inner_text()
            report('Loading guide sections and lazy diagrams…')
            if await root.locator('[class*="_D4PlannerPageBlock_"]').count():
                await root.locator('[class*="equipment_Gear__"]').first.wait_for(timeout=45000)
            for heading in await root.locator('h2').all():
                await heading.scroll_into_view_if_needed()
                await page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
            # The site replaces these zero-height placeholders with live sections.
            # Keep element handles: indexed locators shift as placeholders disappear.
            for host in await root.locator('.d4t-embed-host').element_handles():
                if not await host.evaluate('el=>el.isConnected'):
                    continue
                heading = await host.evaluate('''el=>{
                  for(let n=el.previousElementSibling;n;n=n.previousElementSibling){
                    const h=n.matches('h2')?n:n.querySelector('h2'); if(h)return h.textContent;
                  } return '';
                }''')
                if re.search('faq|loot|changelog', heading, re.IGNORECASE):
                    continue
                await host.evaluate('el=>el.scrollIntoView({block:"center"})')
                try:
                    await page.wait_for_function('el=>!el.isConnected || el.childElementCount>0 '
                                                 '|| el.textContent.trim().length>0',
                                                 arg=host, timeout=20000)
                except BrowserTimeout:
                    warnings.append('An embedded guide widget did not become ready.')
            try:
                await page.wait_for_load_state('networkidle', timeout=45000)
            except BrowserTimeout:
                warnings.append('Some guide resources did not finish loading before capture.')
            decline = page.get_by_role('button', name='No Thanks', exact=True)
            if await decline.is_visible():
                await decline.click()

            async def add_figure(locator, caption, png=None):
                if len(figures) >= MAX_FIGURES:
                    raise ConversionError('The guide exceeds the supported 80 figures.')
                key = f'guide-figure-{len(figures)}'
                await locator.evaluate('(el,key)=>el.setAttribute("data-pdf-figure",key)', key)
                png = png if png is not None else await diagram_png(locator, warnings)
                figures[key] = {'src': 'data:image/png;base64,' + b64encode(png).decode('ascii'),
                                'caption': caption}

            report('Capturing equipment, diagrams, and article images…')
            gear = root.locator('[class*="equipment_Gear__"]').first
            if await gear.count():
                await add_figure(gear, 'Equipment and selected build variant')
            skill = root.locator('[class*="skills_SkillTree__"]').first
            if await skill.count():
                await add_figure(skill, 'Complete skill tree', await capture_skill_diagram(page, warnings))
            for selector, caption in [('[class*="mercenary_MercenaryView__"]', 'Mercenary setup'),
                                      ('[class*="warplans_WarPlans__"]', 'Selected War Plan')]:
                widget = root.locator(selector).first
                if await widget.count():
                    await add_figure(widget, caption)
            # Legacy planner embeds become visible as their sections scroll into view.
            widgets = root.locator('.d4t-embed-host:visible, .d4-embed:visible')
            for widget in await widgets.all():
                if await widget.evaluate('el => el.closest("[data-pdf-figure]") !== null'):
                    continue
                bounds = await widget.bounding_box()
                if bounds and bounds['height'] > 20:
                    await add_figure(widget, 'Embedded build diagram')
            for image in await root.locator('img:visible').all():
                if await image.evaluate('el => el.closest("[data-pdf-figure]") !== null'):
                    continue
                await image.evaluate('el => {el.loading="eager"}')
                await image.scroll_into_view_if_needed()
                try:
                    try:
                        await page.wait_for_function('(el)=>el.complete && el.naturalWidth>0',
                                                     arg=await image.element_handle(), timeout=10000)
                    except BrowserTimeout:
                        original = source_images.get(await image.get_attribute('alt'))
                        if not original or original == await image.get_attribute('src'):
                            raise
                        # Prefer the guide's original public image when its resized proxy fails.
                        await image.evaluate('(el,url)=>{el.removeAttribute("srcset");el.src=url}', original)
                        await page.wait_for_function('(el)=>el.complete && el.naturalWidth>0',
                                                     arg=await image.element_handle(), timeout=10000)
                    await add_figure(image, await image.get_attribute('alt') or 'Guide image')
                except BrowserTimeout:
                    warnings.append('A guide image could not be loaded and was omitted.')
            boards = root.locator('.d4t-ParagonBoard')
            for index in range(min(await boards.count(), 10)):
                board = boards.nth(index)
                if await board.evaluate('el => el.closest("[data-pdf-figure]") !== null'):
                    continue
                await add_figure(board, f'Paragon board {index+1}',
                                 await capture_board(page, board, warnings))
            report('Preserving guide text, FAQ answers, and changelog…')
            # Some disclosures mount their answer only after a click; retain each
            # expanded snapshot even if opening another entry closes this one.
            buttons = await root.locator('button[class*="ArticleAccordion__itemHeader"]:visible, '
                'button[class*="ArticleChangelog__itemHeader"]:visible').element_handles()
            if len(buttons) > 60:
                raise ConversionError('The guide exceeds the supported 60 disclosure entries.')
            for button in buttons:
                if await button.get_attribute('aria-expanded') == 'false':
                    await button.click()
                    await page.wait_for_function('el=>el.getAttribute("aria-expanded")==="true"',
                                                 arg=button, timeout=5000)
                item = await button.evaluate_handle('el=>el.closest("li")')
                if await item.evaluate('el=>el!==null'):
                    key = f'guide-answer-{len(fragments)}'
                    fragment = await item.evaluate(SERIALIZE_ARTICLE, {'figures': figures})
                    await item.evaluate('(el,key)=>el.setAttribute("data-pdf-fragment",key)', key)
                    fragments[key] = fragment
            content = await root.evaluate(SERIALIZE_ARTICLE, {'figures': figures, 'fragments': fragments})
            videos = set(re.findall(rb'https://img\.youtube\.com/vi/([A-Za-z0-9_-]+)/', source))
            if videos:
                content += '<h2>Video links</h2>' + ''.join(
                    '<p><a href="https://www.youtube.com/watch?v=' + video.decode('ascii')
                    + '">Watch video showcase</a></p>' for video in sorted(videos))
            if not figures:
                warnings.append('No rendered guide images were available on this page.')
            if network.errors:
                warnings.append(f'{len(network.errors)} permitted resources failed to load; '
                                'some images may be unavailable.')
            return title, guide_document(title, url, content, warnings), warnings
        finally:
            await browser.close()
