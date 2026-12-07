"""Collect the catalog, page texts and images from the current mila-style.by site.

Usage:
    python tools/scrape.py content/

Writes:
    content/catalog.json          structured data (categories, products, pages)
    content/images/categories/    one image per category
    content/images/products/      one image per product, named <category>__<product>.<ext>
    content/images/site/          logo, banner, certificates, partner logos

Large JPEG images (the certificate scans) are scaled down to MAX_IMAGE_SIDE pixels.

Security notes (the source site is treated as untrusted input):
  * only http(s) URLs on mila-style.by are requested, and redirects are not
    followed, so a redirect cannot send a request to another host (SSRF);
  * file names are built from a strict character allowlist, so a crafted URL
    cannot write outside the output folder;
  * downloads have a timeout, are streamed with a size cap and must have an
    image/* Content-Type;
  * only plain text is stored, never raw HTML, so nothing from the old site
    can inject markup or scripts into the new one.
"""

import io
import json
import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image

BASE_URL = "https://mila-style.by"
ALLOWED_HOSTS = {"mila-style.by", "www.mila-style.by"}
PAGES = {"home": "/", "about": "/about/", "quality": "/quality/",
         "contacts": "/contacts/", "partners": "/partners/"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_SIDE = 1600  # longer side, in pixels; smaller images are kept as is
REQUEST_TIMEOUT = 30
RETRIES = 3
POLITE_DELAY = 0.3  # seconds between product requests

session = requests.Session()
session.headers["User-Agent"] = "Mozilla/5.0 (catalog export for site redesign)"
saved_files = set()  # every image path written in this run, to catch name collisions


def is_allowed_url(url):
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and parsed.hostname in ALLOWED_HOSTS


def fetch(url, stream=False):
    """GET an allowed URL without following redirects.

    Network errors and 5xx answers are retried; 4xx answers and redirects fail at once.
    """
    if not is_allowed_url(url):
        raise ValueError(f"URL not allowed: {url}")
    for attempt in range(1, RETRIES + 1):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT,
                                   allow_redirects=False, stream=stream)
        except requests.RequestException:
            if attempt == RETRIES:
                raise
        else:
            if response.status_code < 500 or attempt == RETRIES:
                if response.is_redirect:
                    raise ValueError(f"redirect not followed: {url}")
                response.raise_for_status()
                return response
            response.close()
        time.sleep(2)


def fetch_soup(url):
    response = fetch(url)
    response.encoding = response.encoding or "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def read_image_bytes(url):
    """Download an image, refusing non-images and anything over MAX_IMAGE_BYTES."""
    with fetch(url, stream=True) as response:
        content_type = response.headers.get("Content-Type", "")
        if not content_type.startswith("image/"):
            raise ValueError(f"not an image ({content_type}): {url}")
        declared = int(response.headers.get("Content-Length") or 0)
        if declared > MAX_IMAGE_BYTES:
            raise ValueError(f"image too large: {url}")
        chunks, total = [], 0
        for chunk in response.iter_content(64 * 1024):
            total += len(chunk)
            if total > MAX_IMAGE_BYTES:
                raise ValueError(f"image too large: {url}")
            chunks.append(chunk)
    return b"".join(chunks)


def shrink_if_large(data, extension):
    """Scale a JPEG down so its longer side is at most MAX_IMAGE_SIDE."""
    if extension not in (".jpg", ".jpeg"):
        return data
    image = Image.open(io.BytesIO(data))
    if max(image.size) <= MAX_IMAGE_SIDE:
        return data
    image = image.convert("RGB")
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=82, optimize=True, progressive=True)
    return buffer.getvalue()


def safe_name(text):
    """Keep only characters that are safe in a file name."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", text).strip("._") or "file"


def download_image(url, folder, name, out_root):
    """Save an image from an allowed host; return its path relative to out_root."""
    if not is_allowed_url(url):
        return None
    extension = os.path.splitext(urlparse(url).path)[1].lower()
    if extension not in IMAGE_EXTENSIONS:
        extension = ".jpg"
    path = os.path.join(folder, safe_name(name) + extension)
    if path in saved_files:
        raise ValueError(f"two images map to the same file: {path}")
    saved_files.add(path)

    data = shrink_if_large(read_image_bytes(url), extension)
    with open(path, "wb") as file:
        file.write(data)
    return os.path.relpath(path, out_root)


def tidy(text):
    """Collapse repeated spaces and stray line breaks left over from inline markup."""
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.split("\n")]
    result = []
    for line in filter(None, lines):
        # A line that starts with punctuation belongs to the previous one.
        if result and line[0] in ",.;)":
            result[-1] += line
        else:
            result.append(line)
    return "\n".join(result)


def plain_text(element):
    """Visible text of an element, one line per block."""
    if element is None:
        return ""
    for sup in element.find_all("sup"):
        if sup.get_text(strip=True) == "2":
            sup.replace_with("²")
    # Inline tags must not break a line; only block-level elements do.
    for tag in element.find_all(["span", "strong", "b", "em", "i", "sup", "sub", "a", "font"]):
        tag.unwrap()
    element.smooth()  # merge the text pieces left after unwrapping
    return tidy(element.get_text("\n"))


def main_column(soup):
    """The page's main content column (left of it is the catalog menu)."""
    return soup.select_one("div.products") or soup.select_one(".col-md-9") or soup.body


def parse_product(url, image_folder, image_name, out_root):
    column = main_column(fetch_soup(url))
    heading = column.find("h1")
    details = column.select_one(".col-xs-7")  # description block next to the picture
    title = details.find("span", style=re.compile("xx-large")) if details else None
    title_text = tidy(title.get_text(" ")) if title else None

    colors = []
    for cell in details.select("td[style]") if details else []:
        match = re.search(r"background-color:\s*(#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3}))\b",
                          cell["style"])
        if match:
            colors.append(match.group(1).lower())

    images = []
    for index, img in enumerate(column.select("img")):
        source = urljoin(BASE_URL, img.get("src", ""))
        name = image_name if index == 0 else f"{image_name}_{index}"
        path = download_image(source, image_folder, name, out_root)
        if path:
            images.append({"file": path, "source": source, "alt": tidy(img.get("alt", ""))})

    return {
        "name": tidy(heading.get_text(" ")) if heading else "",
        "title": title_text,
        "description": plain_text(details),
        "color_swatches": colors,
        "price": None,  # the current site shows no prices
        "images": images,
    }


def scrape_catalog(out_root):
    catalog_soup = fetch_soup(BASE_URL + "/catalog/")
    categories = []
    for submenu in catalog_soup.select("ul.one"):
        category_link = submenu.find_parent("li").find("a")
        slug = safe_name(category_link["href"].rstrip("/").split("/")[-1])
        category = {"slug": slug, "name": tidy(category_link.get_text(" ")),
                    "url": urljoin(BASE_URL, category_link["href"]),
                    "image": None, "products": []}

        tile = catalog_soup.select_one(f'a[href="/catalog/{slug}/"] img')
        if tile:
            category["image"] = download_image(urljoin(BASE_URL, tile["src"]),
                                               os.path.join(out_root, "images", "categories"),
                                               slug, out_root)

        for product_link in submenu.select("a"):
            product_url = urljoin(BASE_URL, product_link["href"])
            product_slug = safe_name(product_url.rstrip("/").split("/")[-1])
            product = {"slug": product_slug, "url": product_url}
            product.update(parse_product(product_url,
                                         os.path.join(out_root, "images", "products"),
                                         f"{slug}__{product_slug}", out_root))
            category["products"].append(product)
            time.sleep(POLITE_DELAY)

        print(f"{slug}: {len(category['products'])} products", flush=True)
        categories.append(category)
    return categories


def scrape_pages(out_root):
    """Texts and images of the non-catalog pages (logo and banner come with "home")."""
    folder = os.path.join(out_root, "images", "site")
    downloaded = {}  # the logo is on every page: download it once, reuse its entry
    pages = {}
    for key, path in PAGES.items():
        url = BASE_URL + path
        soup = fetch_soup(url)
        column = main_column(soup)
        images = []
        for img in column.select("img"):
            source = urljoin(BASE_URL, img.get("src", ""))
            if source not in downloaded:
                name = os.path.splitext(os.path.basename(urlparse(source).path))[0]
                saved = download_image(source, folder, name, out_root)
                downloaded[source] = saved and {"file": saved, "source": source,
                                                "alt": tidy(img.get("alt", ""))}
            if downloaded[source]:
                images.append(downloaded[source])
        pages[key] = {"url": url,
                      "title": tidy(soup.title.get_text(" ")) if soup.title else "",
                      "text": plain_text(column), "images": images}
    return pages


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python tools/scrape.py OUTPUT_FOLDER")
    out_root = sys.argv[1]
    for sub in ("categories", "products", "site"):
        os.makedirs(os.path.join(out_root, "images", sub), exist_ok=True)

    data = {"source": BASE_URL, "scraped_at": time.strftime("%Y-%m-%d"),
            "categories": scrape_catalog(out_root), "pages": scrape_pages(out_root)}

    with open(os.path.join(out_root, "catalog.json"), "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    total = sum(len(category["products"]) for category in data["categories"])
    print(f"done: {total} products")


if __name__ == "__main__":
    main()
