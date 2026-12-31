"""Convert HTML body text without selecting main content."""

from urllib.parse import unquote, urlsplit

from lxml import etree, html

_LINE_BREAK_ELEMENTS = {
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "details",
    "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer",
    "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main",
    "nav", "ol", "p", "pre", "section", "summary", "table", "tr", "ul",
}


def html_to_text(source: str) -> str:
    """Read body text in document order with boundaries and contact links."""
    return html_to_text_with_title(source)[0]


def html_to_text_with_title(source: str) -> tuple[str, str | None]:
    """Read body text and the document title from one parsed HTML document."""
    try:
        # HTTP has already decoded the response. Keep that interpretation
        # even when the markup contains its own encoding declaration.
        parser = html.HTMLParser(encoding="utf-8", remove_comments=True, no_network=True)
        document = html.document_fromstring(source.encode("utf-8"), parser=parser)
    except etree.ParserError:
        return "", None
    title_element = document.find(".//title")
    title = title_element.text_content().strip() if title_element is not None else ""
    title = title or None
    body = document.find("body")
    if body is None:
        return "", title
    etree.strip_elements(body, "script", "style", with_tail=False)

    parts: list[str] = []
    for event, element in etree.iterwalk(body, events=("start", "end")):
        if element.tag in _LINE_BREAK_ELEMENTS:
            parts.append("\n")
        if event == "start":
            parts.append((element.text or "").replace("\n", " "))
            continue
        if element.tag == "a":
            destination = _contact_link_destination(element.get("href", ""))
            if destination:
                label = element.text_content().strip()
                if label != destination:
                    separator = ": " if label and not label.endswith(":") else " "
                    parts.extend((separator, destination))
        if element.tail:
            parts.append(element.tail.replace("\n", " "))
        elif element.getnext() is not None:
            # Adjacent elements can represent separate fields even in minified HTML.
            parts.append(" ")

    lines = (" ".join(line.split()) for line in "".join(parts).split("\n"))
    return "\n".join(line for line in lines if line), title


def _contact_link_destination(href: str) -> str:
    """Expose existing email and LinkedIn profile destinations as page data."""
    href = href.strip()
    if href.startswith("//"):
        href = f"https:{href}"
    try:
        url = urlsplit(href)
    except ValueError:
        return ""
    if url.scheme == "mailto":
        address = unquote(url.path)
        if address and not any(char.isspace() or ord(char) < 32 for char in address):
            return address
    hostname = (url.hostname or "").rstrip(".")
    if (
        url.scheme in {"http", "https"}
        and (hostname == "linkedin.com" or hostname.endswith(".linkedin.com"))
        and url.path.startswith("/in/")
    ):
        return href
    return ""
