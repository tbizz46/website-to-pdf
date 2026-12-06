"""Read-only Maxroll D4 planner capture, rendered into an offline print report."""

import asyncio
import re
import time
from base64 import b64encode
from datetime import UTC, datetime
from html import escape
from urllib.parse import urlsplit

import bleach
from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeout
from playwright.async_api import async_playwright

from website_to_pdf.document import TAGS
from website_to_pdf.fetch import ConversionError, fetch_resource

PLANNER_PATH = re.compile(r"/d4/planner/([A-Za-z0-9]{8,9})/?$")
MAX_RESOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_REQUESTS = 600
MAX_DETAILS = 120


def planner_id(url):
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ConversionError('Enter a valid webpage URL.') from exc
    match = PLANNER_PATH.fullmatch(parts.path)
    if (parts.scheme != "https" or parts.hostname != "maxroll.gg" or not match
            or parts.username is not None or parts.password is not None
            or port not in {None, 443}):
        return None
    if parts.fragment and not re.fullmatch(r'[1-9][0-9]{0,2}', parts.fragment):
        raise ConversionError("Maxroll variant fragments must be a positive number, such as #3.")
    return match.group(1)


def permitted_resource(url, build_id):
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    if (parts.scheme != "https" or parts.username is not None or parts.password is not None
            or port not in {None, 443}):
        return False
    if parts.hostname == "maxroll.gg":
        return (parts.path.rstrip("/") == f"/d4/planner/{build_id}"
                or parts.path.startswith("/assets/"))
    if parts.hostname == "assets-ng.maxroll.gg":
        return parts.path.startswith(("/d4-tools/", "/images/d4/"))
    if parts.hostname == "planners.maxroll.gg":
        return parts.path == f"/profiles/load/d4/{build_id}"
    return False


class PlannerNetwork:
    """All browser HTTP goes through the existing DNS-pinned fetcher.

    Only GETs for this build and its public assets are allowed. No cookies,
    browser credentials, ads, tracking, WebSockets, or service workers are used.
    """

    def __init__(self, build_id, seconds=200):
        self.build_id = build_id
        self.deadline = time.monotonic() + seconds
        self.requests = 0
        self.total_bytes = 0
        self.cache = {}
        self.errors = []
        self.semaphore = asyncio.Semaphore(8)

    def allowed(self, url):
        return permitted_resource(url, self.build_id)

    async def route(self, route):
        request = route.request
        if request.method != "GET" or not self.allowed(request.url):
            await route.abort()
            return
        async with self.semaphore:
            try:
                self.requests += 1
                if self.requests > MAX_REQUESTS or self.total_bytes >= MAX_TOTAL_BYTES:
                    raise ConversionError("The planner exceeded its resource budget.")
                if request.url not in self.cache:
                    body, content_type, _, status = await asyncio.to_thread(
                        fetch_resource, request.url, max_bytes=MAX_RESOURCE_BYTES,
                        allowed_url=self.allowed, deadline=self.deadline, include_status=True)
                    self.total_bytes += len(body)
                    if self.total_bytes > MAX_TOTAL_BYTES:
                        raise ConversionError("The planner exceeded its resource budget.")
                    self.cache[request.url] = (body, content_type, status)
                    if status >= 400 and status != 401:
                        self.errors.append(f'A permitted resource returned HTTP {status}.')
                body, content_type, status = self.cache[request.url]
                await route.fulfill(status=status, body=body, headers={
                    "content-type": content_type or "application/octet-stream",
                    "access-control-allow-origin": "*",
                    "cache-control": "no-store",
                })
            except (ConversionError, OSError) as exc:
                self.errors.append(str(exc))
                await route.abort()


def clean_fragment(markup):
    return bleach.clean(markup, tags=TAGS, attributes={"a": ["href"]},
                        protocols={"http", "https", "mailto"}, strip=True)


def make_report(title, url, variant, sections, warnings):
    """Only converter-generated PNG data URLs are embedded; source HTML is sanitized."""
    parts = []
    for section in sections:
        parts.append(f'<section><h2>{escape(section["title"])}</h2>')
        if "png" in section:
            data = b64encode(section["png"]).decode("ascii")
            parts.append(f'<img alt="{escape(section["title"], quote=True)}" '
                         f'src="data:image/png;base64,{data}">')
        if "html" in section:
            parts.append(clean_fragment(section["html"]))
        parts.append('</section>')
    notices = "".join(f"<li>{escape(message)}</li>" for message in warnings)
    captured = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';
style-src 'unsafe-inline'; img-src data:"><title>{escape(title)}</title><style>
body {{ font:11pt/1.5 Arial,sans-serif; color:#20252b; overflow-wrap:anywhere; }}
h1 {{ font-size:25pt; line-height:1.2; }} h2 {{ font-size:18pt; break-after:avoid; }}
h3,h4 {{ break-after:avoid; }} header {{ border-bottom:1px solid #ccd5db; }}
.meta {{ color:#4c5964; font-size:9pt; }} section {{ break-before:page; }}
body > section:first-of-type, section section {{ break-before:auto; }}
img {{ display:block; max-width:100%;
max-height:230mm; height:auto; margin:12px auto; }}
li {{ margin-bottom:5px; }} a {{ color:#245b75; }}
table {{ border-collapse:collapse; width:100%; }} td,th {{ padding:5px; border:1px solid #ddd; }}
</style></head><body><header><h1>{escape(title)}</h1><p>Variant: <b>{escape(variant)}</b></p>
<p class="meta">Source: <a href="{escape(url, quote=True)}">{escape(url)}</a><br>
Captured: {captured}</p></header>
<p>This is a static export of the selected planner variant. Diagrams and available hover
details are captured below. Open the source link to change the build or play videos.</p>
<p>Available variants are listed in the export; select another using its URL fragment.</p>
<ul>{notices}</ul>{"".join(parts)}</body></html>'''


async def fit_skill_tree(page):
    """Fit every node, rather than exporting the site's cropped initial viewport."""
    await page.locator('[class*="skills_SkillTree__"] .d4t-TreeGraph').first.evaluate('''graph => {
      const nodes = [...graph.querySelectorAll('.d4t-node')];
      const box = graph.closest('.d4t-PlannerTreeScroll');
      const left = Math.min(...nodes.map(n => n.offsetLeft)) - 50;
      const top = Math.min(...nodes.map(n => n.offsetTop)) - 50;
      const right = Math.max(...nodes.map(n => n.offsetLeft + n.offsetWidth)) + 50;
      const bottom = Math.max(...nodes.map(n => n.offsetTop + n.offsetHeight)) + 50;
      const scale = Math.min(1, box.clientWidth / (right-left), box.clientHeight / (bottom-top));
      const x = (box.clientWidth - (right-left)*scale)/2 - left*scale;
      graph.style.transform = `translate(${x}px, ${-top*scale}px) scale(${scale})`;
      graph.style.setProperty('--scale', scale);
    }''')


async def diagram_png(locator, warnings):
    """Wait for lazy and CSS background images after scrolling/zooming the diagram."""
    await locator.scroll_into_view_if_needed()
    failed = await locator.evaluate(r'''async root => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const urls = new Set();
      for (const node of [root, ...root.querySelectorAll('*')]) {
        for (const match of getComputedStyle(node).backgroundImage.matchAll(/url\(["']?(.*?)["']?\)/g))
          urls.add(match[1]);
        if (node.tagName === 'IMG' && node.currentSrc) urls.add(node.currentSrc);
      }
      const results = await Promise.all([...urls].slice(0,300).map(src => new Promise(resolve => {
        const image = new Image();
        const timer = setTimeout(() => resolve(false), 15000);
        image.onload = () => {clearTimeout(timer); resolve(true)};
        image.onerror = () => {clearTimeout(timer); resolve(false)};
        image.src = src;
      })));
      return results.filter(success => !success).length;
    }''')
    if failed:
        warnings.append(f'{failed} diagram images were unavailable or timed out.')
    return await locator.screenshot(timeout=15000)


async def capture_skill_diagram(page, warnings):
    # A detached copy keeps the site's resize observer from resetting the export zoom.
    await page.locator('[class*="skills_SkillTree__"]').first.evaluate('''view => {
      const host = document.createElement('div'); host.id = 'pdf-skill-capture';
      host.style.cssText = 'position:fixed;top:0;left:0;z-index:2147483647;'
        + 'width:680px;height:1160px;padding:30px;background:#101014;box-sizing:border-box';
      const copy = view.cloneNode(true);
      copy.style.width = '620px'; copy.style.height = '1100px';
      copy.querySelectorAll('button').forEach(button => button.remove());
      host.appendChild(copy); document.body.appendChild(host);
      const box = copy.querySelector('.d4t-PlannerTreeScroll');
      box.style.width = '620px'; box.style.height = '1100px';
      const graph = copy.querySelector('.d4t-TreeGraph');
      const nodes = [...graph.querySelectorAll('.d4t-node')];
      const left = Math.min(...nodes.map(n=>n.offsetLeft)) - 50;
      const top = Math.min(...nodes.map(n=>n.offsetTop)) - 50;
      const width = Math.max(...nodes.map(n=>n.offsetLeft+n.offsetWidth)) + 50 - left;
      const height = Math.max(...nodes.map(n=>n.offsetTop+n.offsetHeight)) + 50 - top;
      const scale = Math.min(1, 620/width, 1100/height);
      const x = (620-width*scale)/2-left*scale;
      graph.style.transform = `translate(${x}px, ${-top*scale}px) scale(${scale})`;
      graph.style.setProperty('--scale', scale);
    }''')
    try:
        return await diagram_png(page.locator('#pdf-skill-capture'), warnings)
    finally:
        await page.locator('#pdf-skill-capture').evaluate('(node) => node.remove()')


async def hover_details(page, locator, limit, warnings, label):
    results = []
    count = await locator.count()
    if count > limit:
        warnings.append(f"{label}: captured the first {limit} of {count} hover targets.")
    missed = 0
    for index in range(min(count, limit)):
        # Use the site's own dismiss action if its optional support prompt appears.
        decline = page.get_by_role('button', name='No Thanks', exact=True)
        if await decline.is_visible():
            await decline.click()
        await page.mouse.move(0, 0)
        synthetic = False
        target = locator.nth(index)
        try:
            await page.locator('.d4t-GameTooltip').wait_for(state='hidden', timeout=1000)
            if not await target.is_visible():
                # Compact talisman slots hide their label but retain a visible icon.
                icon = target.locator('xpath=../..').locator('[class*="equipment_Slot__item__"]')
                if await icon.count():
                    target = icon.first
            try:
                await target.hover(force=True, timeout=1500)
            except BrowserError as exc:
                if (not isinstance(exc, BrowserTimeout) and 'not visible' not in str(exc)
                        and 'outside of the viewport' not in str(exc)):
                    raise
                # Panned/clipped tree nodes still have a data-bound read-only hover
                # handler. Dispatch to that node, without clicking or changing ranks.
                await target.dispatch_event('mouseover', {'clientX': 400, 'clientY': 200})
                synthetic = True
            tooltip = page.locator('.d4t-GameTooltip:visible').first
            try:
                await tooltip.wait_for(timeout=1500)
            except BrowserTimeout:
                if synthetic:
                    raise
                await target.dispatch_event('mouseover', {'clientX': 400, 'clientY': 200})
                synthetic = True
                await tooltip.wait_for(timeout=1500)
            text = await tooltip.inner_text()
            if text.strip() and all(existing['text'] != text for existing in results):
                results.append({'text': text, 'html': await tooltip.inner_html()})
        except BrowserError as exc:
            if not isinstance(exc, BrowserTimeout) and 'not visible' not in str(exc):
                raise
            missed += 1
        finally:
            if synthetic:
                await target.dispatch_event('mouseout')
    await page.mouse.move(0, 0)
    if missed:
        warnings.append(f"{label}: {missed} hover targets did not expose a readable tooltip.")
    return results


async def capture_board(page, board, warnings):
    """Clone a board at native resolution, outside the zoomed/panned viewport."""
    await board.evaluate('''board => {
      document.querySelector('#pdf-board-capture')?.remove();
      const host = document.createElement('div');
      host.id = 'pdf-board-capture';
      host.style.cssText = 'position:fixed;top:0;left:0;z-index:2147483647;'
        + 'width:1380px;height:1400px;background:#101014;padding:18px;box-sizing:border-box';
      const copy = board.cloneNode(true);
      copy.style.cssText = 'position:relative;left:0;top:0;transform:none;--scale:1';
      copy.querySelectorAll('.d4t-labels').forEach(n => n.style.transform = 'none');
      host.appendChild(copy);
      document.body.appendChild(host);
    }''')
    try:
        return await diagram_png(page.locator('#pdf-board-capture'), warnings)
    finally:
        await page.locator('#pdf-board-capture').evaluate('(node) => node.remove()')


async def capture_planner(url, progress=None):
    build_id = planner_id(url)
    if not build_id:
        raise ConversionError("This is not a supported Maxroll Diablo IV planner URL.")
    network = PlannerNetwork(build_id)
    warnings = []
    sections = []
    def report(message):
        if progress:
            progress(message)
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--disable-quic", "--disable-background-networking",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
        try:
            context = await browser.new_context(viewport={"width": 1440, "height": 1500},
                                                service_workers="block", accept_downloads=False)
            await context.route('**/*', network.route)
            await context.route_web_socket('**/*', lambda socket: socket.close())
            page = await context.new_page()
            page.set_default_timeout(10000)
            try:
                await page.goto(url, wait_until='domcontentloaded', timeout=90000)
                await page.locator('[class*="equipment_Slot__title"]').first.wait_for(timeout=60000)
                await page.locator('.d4t-TreeGraph [data-node-id]').first.wait_for(timeout=30000)
                await page.locator('.d4t-ParagonBoard').first.wait_for(timeout=30000)
                await page.wait_for_load_state('networkidle', timeout=45000)
            except BrowserTimeout as exc:
                reason = network.errors[0] if network.errors else "The build did not become ready."
                raise ConversionError(f"Maxroll planner could not load. {reason}") from exc
            decline = page.get_by_role('button', name='No Thanks', exact=True)
            if await decline.is_visible():
                await decline.click()
            title = await page.locator('h1').inner_text()
            variant_tabs = page.locator('[class*="_VariantBar"] [role="tab"]')
            variant = await variant_tabs.filter(has=page.locator('[class*="tabLabel"]')).evaluate_all(
                '(nodes) => nodes.find(n => n.getAttribute("aria-selected") === "true")?.innerText || "Default"')
            variants = await variant_tabs.evaluate_all('(nodes) => [...new Set(nodes.map(n=>n.innerText))]')
            selected_index = urlsplit(url).fragment
            if selected_index:
                first_tabs = page.locator('[class*="_VariantBar"]').first.locator('[role="tab"]')
                selected = await first_tabs.evaluate_all(
                    '(nodes) => nodes.findIndex(n => n.getAttribute("aria-selected") === "true") + 1')
                if selected != int(selected_index):
                    raise ConversionError("The requested Maxroll variant was not selected; export stopped.")
            sections.append({'title': 'Build variants', 'html': '<p>' + escape(', '.join(variants)) + '</p>'})
            report(f'Capturing equipment and hover details ({variant})…')
            gear = page.locator('[class*="equipment_Gear__"]').first
            sections.append({'title': f'Equipment — {variant}',
                             'png': await diagram_png(gear, warnings)})
            details = await hover_details(page, page.locator('[class*="equipment_Slot__title"]'),
                                          MAX_DETAILS, warnings, 'Equipment')
            if not details:
                raise ConversionError("Maxroll equipment details were unavailable; export stopped.")
            sections.append({'title': 'Equipment affixes and item details',
                             'html': ''.join('<article>' + d['html'] + '</article><hr>' for d in details)})
            runes = await hover_details(page,
                page.locator('[class*="equipment_Equipment__rune__"]'),
                MAX_DETAILS, warnings, 'Runes and gems')
            if runes:
                sections.append({'title': 'Runes and gem details',
                                 'html': ''.join(d['html'] + '<hr>' for d in runes)})
            stat_tab = page.get_by_role('tab', name='Stat Priority', exact=True)
            if await stat_tab.count():
                equipment_section = stat_tab.locator('xpath=ancestor::section[1]')
                if not await equipment_section.count():
                    equipment_section = gear
                await stat_tab.click()
                sections.append({'title': 'Equipment stat priority',
                                 'html': await equipment_section.inner_html()})
                await page.get_by_role('tab', name='Equipment', exact=True).click()
            report('Capturing skill tree and allocated skill details…')
            await fit_skill_tree(page)
            skills = await hover_details(page,
                page.locator('[class*="skills_SkillTree__"] '
                             '.d4t-TreeGraph .d4t-node.d4t-active[data-node-id]'),
                MAX_DETAILS, warnings, 'Allocated skills')
            sections.append({'title': 'Complete skill tree overview',
                             'png': await capture_skill_diagram(page, warnings)})
            sections.append({'title': 'Allocated skill details',
                             'html': ''.join('<article>' + d['html'] + '</article><hr>' for d in skills)})
            if not skills:
                warnings.append('Allocated skill tooltips were unavailable; see the skill tree image.')
            report('Capturing Paragon glyphs and full-resolution boards…')
            paragon_details = await hover_details(page,
                page.locator('.d4t-ParagonBoard .d4t-socket.d4t-active, '
                             '.d4t-ParagonBoard .d4t-r4.d4t-active'),
                MAX_DETAILS, warnings, 'Paragon glyphs and legendary nodes')
            if paragon_details:
                sections.append({'title': 'Paragon glyphs and legendary node details',
                                 'html': ''.join(d['html'] + '<hr>' for d in paragon_details)})
            boards = page.locator('.d4t-ParagonBoard')
            if await boards.count() > 10:
                raise ConversionError("The planner has more than the supported ten Paragon boards.")
            for index in range(await boards.count()):
                board = boards.nth(index)
                label = await board.inner_text()
                sections.append({'title': f'Paragon board {index + 1}',
                                 'png': await capture_board(page, board, warnings),
                                 'html': '<p>' + escape(' '.join(label.split())) + '</p>'})
            report('Capturing mercenary, calculated stats, and build notes…')
            mercenary = page.locator('section[class*="mercenary_MercenarySection"]')
            if await mercenary.count():
                sections.append({'title': 'Mercenary and selected War Plan',
                                 'png': await diagram_png(mercenary, warnings)})
            stats = page.get_by_role('region', name='Stats', exact=True)
            if await stats.count():
                groups = await stats.evaluate('''root =>
                  [...root.querySelectorAll('[class*="stats_StatSection__"]')].map(section => ({
                    title: section.querySelector('h3')?.innerText || 'Stats',
                    rows: [...section.querySelectorAll('li')].map(li =>
                      [...li.children].map(cell => cell.innerText))
                  }))''')
                markup = []
                for group in groups:
                    markup.append('<h3>' + escape(group['title']) + '</h3><table>')
                    for row in group['rows']:
                        markup.append('<tr>' + ''.join('<td>' + escape(cell) + '</td>'
                                                       for cell in row) + '</tr>')
                    markup.append('</table>')
                sections.append({'title': 'Calculated character stats',
                    'html': ''.join(markup) if groups else await stats.inner_html()})
            notes = await page.locator('[class*="_PlannerColumns__main"]').evaluate('''main => {
              const copy = main.cloneNode(true);
              copy.querySelectorAll('[class*="equipment_Gear__"], [class*="skills_SkillsPanel__"],'
                + '[class*="paragon_ParagonPanel__"], [class*="mercenary_MercenarySection__"],'
                + '[class*="_VariantBar"], button, input, svg, iframe, script, style')
                .forEach(n => n.remove());
              return copy.innerHTML;
            }''')
            sections.append({'title': 'Build guide, rotation, FAQ and notes', 'html': notes})
            if network.errors:
                warnings.append(f'{len(network.errors)} permitted resources failed to load; '
                                'some images or details may be missing.')
            return title, make_report(title, url, variant, sections, warnings), warnings
        finally:
            await browser.close()
