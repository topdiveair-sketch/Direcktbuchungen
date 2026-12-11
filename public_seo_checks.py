"""Read-only checks for the public site and the Windis referral to direct booking."""

from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

WINDIS = "https://www.diewildenwachauerwindis.at"
WINDIS_STAY = "/zuhause-am-bach-privatzimmer/"
WACHAU_BOOKING_PAGES = (
    "/en/",
    "/en/wachau-accommodation",
    "/unterkunft-donauradweg-wachau",
    "/unterkunft-welterbesteig-wachau",
)


class PageMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonicals = []
        self.alternates = {}
        self.robots = []
        self.ids = set()
        self.links = []
        self.viewport = False

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonicals.append(attrs.get("href"))
        if tag == "link" and attrs.get("rel") == "alternate" and attrs.get("hreflang"):
            self.alternates[attrs["hreflang"]] = attrs.get("href")
        if tag == "meta" and attrs.get("name", "").lower() in {"robots", "googlebot"}:
            self.robots.append(attrs.get("content") or "")
        if tag == "meta" and attrs.get("name") == "viewport":
            self.viewport = True
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])


def page_issues(response, expected_url, *, alternates=None, booking_url=None, booking_form=False):
    page = PageMetadata()
    page.feed(response.text)
    issues = []
    if response.url != expected_url or page.canonicals != [expected_url]:
        issues.append("kanonische URL oder Weiterleitung")
    if any("noindex" in rule.lower() for rule in [*page.robots, response.headers.get("X-Robots-Tag", "")]):
        issues.append("noindex")
    if not page.viewport:
        issues.append("Viewport für Mobilgeräte")
    for language, target in (alternates or {}).items():
        if page.alternates.get(language) != target:
            issues.append(f"hreflang {language}")
    if booking_url:
        def goes_to_booking(link):
            resolved = urlsplit(urljoin(expected_url, link))
            expected = urlsplit(booking_url)
            return (resolved.scheme, resolved.netloc, resolved.path, resolved.fragment) == (
                expected.scheme, expected.netloc, expected.path, expected.fragment,
            )
        if not any(map(goes_to_booking, page.links)):
            issues.append("Link zum Buchungsabschnitt")
    if booking_form and not {"booking", "bookingForm", "checkAvailability"} <= page.ids:
        issues.append("Buchungsformular oder Verfügbarkeitsprüfung")
    return issues


def sitemap_issues(response, required):
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError:
        return ["lesbare XML-Sitemap"]
    urls = [entry.text for entry in root.findall("./{*}url/{*}loc")]
    if root.tag != "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset" or len(set(urls)) != len(urls):
        return ["gültige und eindeutige Sitemap-Einträge"]
    return [f"Sitemap-Eintrag {url}" for url in required if url not in urls]


def robots_issues(response, sitemap_urls, protected_paths=()):
    directives = [line.partition("#")[0].strip().lower() for line in response.text.splitlines()]
    issues = []
    if not any(f"sitemap: {url.lower()}" in directives for url in sitemap_urls):
        issues.append("Sitemap-Verweis")
    if "disallow: /" in directives:
        issues.append("globale Crawl-Sperre")
    issues.extend(f"Disallow {path}" for path in protected_paths if f"disallow: {path}" not in directives)
    return issues


def public_seo_checks(base):
    booking = base + "/#booking"
    de = base + "/unterkunft-wachau"
    dach = base + "/wachau-urlaub-deutschland-schweiz"
    en = base + "/en/wachau-accommodation"
    return {
        "home": (base + "/", lambda r: page_issues(r, base + "/", alternates={"en": base + "/en/"}, booking_form=True)),
        "robots": (base + "/robots.txt", lambda r: robots_issues(r, [base + "/sitemap.xml"], ["/admin/", "/api/", "/health/"])),
        "sitemap": (base + "/sitemap.xml", lambda r: sitemap_issues(r, [de, dach, *(base + path for path in WACHAU_BOOKING_PAGES)])),
        "wachau-de": (de, lambda r: page_issues(r, de, alternates={"de": de, "en": en, "de-DE": dach}, booking_url=booking)),
        "wachau-dach": (dach, lambda r: page_issues(r, dach, alternates={"de": de, "en": en, "de-DE": dach}, booking_url=booking)),
        "wachau-en-stage": (en, lambda r: page_issues(r, en, alternates={"de": de, "en": en, "de-DE": dach}, booking_url=booking)),
        "wachau-en": (base + "/en/", lambda r: page_issues(r, base + "/en/", alternates={"de": base + "/"}, booking_url=booking)),
        "wachau-cycling": (base + WACHAU_BOOKING_PAGES[2], lambda r: page_issues(r, base + WACHAU_BOOKING_PAGES[2], booking_url=booking)),
        "wachau-hiking": (base + WACHAU_BOOKING_PAGES[3], lambda r: page_issues(r, base + WACHAU_BOOKING_PAGES[3], booking_url=booking)),
        "windis-home": (WINDIS + "/", lambda r: page_issues(r, WINDIS + "/")),
        "windis-stay": (WINDIS + WINDIS_STAY, lambda r: page_issues(r, WINDIS + WINDIS_STAY, booking_url=booking)),
        "windis-robots": (WINDIS + "/robots.txt", lambda r: robots_issues(r, [host + "/sitemap.xml" for host in (WINDIS, "https://diewildenwachauerwindis.at")])),
        "windis-sitemap": (WINDIS + "/sitemap.xml", lambda r: sitemap_issues(r, [WINDIS + "/", WINDIS + WINDIS_STAY])),
    }
