"""Collect the catalog, page texts and images from the current mila-style.by site.

Usage:
    python tools/scrape.py content/

Writes:
    content/catalog.json          structured data (categories, products, pages)
    content/images/categories/    one image per category
    content/images/products/      one image per product, named <category>__<product>.<ext>
    content/images/site/          logo, banner, certificates, partner logos

Security notes (the source site is treated as untrusted input):
  * only images hosted on mila-style.by are downloaded;
  * file names are built from a strict character allowlist, so a crafted URL
    cannot write outside the output folder;
  * downloads have a timeout and a size cap;
  * only plain text is stored, never raw HTML, so nothing from the old site
    can inject markup or scripts into the new one.
"""

import json
import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://mila-style.by"
ALLOWED_HOST = "mila-style.by"
PAGES = {"home": "/", "about": "/about/", "quality": "/quality/",
         "contacts": "/contacts/", "partners": "/partners/"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
REQUEST_TIMEOUT = 30
POLITE_DELAY = 0.3  # seconds between product requests

session = requests.Session()
session.headers["User-Agent"] = "Mozilla/5.0 (catalog export for site redesign)"


def fetch(url):
    """GET a URL with a few retries; raise on failure."""
    last_error = None
    for _ in range(3):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            last_error = error
            time.sleep(2)
    raise last_error


def fetch_soup(url):
    response = fetch(url)
    response.encoding = response.encoding or "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def safe_name(text):
    """Keep only characters that are safe in a file name."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", text).strip("._") or "file"


def is_allowed_image(url):
    return urlparse(url).hostname in (ALLOWED_HOST, "www." + ALLOWED_HOST)


def download_image(url, folder, name):
    """Save an image from the allowed host; return its path relative to the output root."""
    if not is_allowed_image(url):
        return None
    extension = os.path.splitext(urlparse(url).path)[1].lower()
    if extension not in IMAGE_EXTENSIONS:
        extension = ".jpg"
    path = os.path.join(folder, safe_name(name) + extension)
    if not os.path.exists(path):
        data = fetch(url).content
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError(f"image too large: {url}")
        with open(path, "wb") as file:
            file.write(data)
    return path


def plain_text(element):
    """Visible text of an element, one line per block, without blank lines."""
    if element is None:
        return ""
    text = element.get_text("\n", strip=True)
    return re.sub(r"\n{2,}", "\n", text)


def main_column(soup):
    """The page's main content column (left of it is the catalog menu)."""
    return soup.select_one("div.products") or soup.select_one(".col-md-9") or soup.body


def parse_product(url, image_folder, image_name, out_root):
    soup = fetch_soup(url)
    column = main_column(soup)
    heading = column.find("h1")
    details = column.select_one(".col-xs-7")  # description block next to the picture
    title = details.find("span", style=re.compile("xx-large")) if details else None

    colors = []
    for cell in details.select("td[style]") if details else []:
        match = re.search(r"background-color:\s*(#[0-9a-fA-F]{3,6})", cell["style"])
        if match:
            colors.append(match.group(1).lower())

    images = []
    for index, img in enumerate(column.select("img")):
        source = urljoin(BASE_URL, img.get("src", ""))
        suffix = "" if index == 0 else f"_{index}"
        path = download_image(source, image_folder, image_name + suffix)
        if path:
            images.append({"file": os.path.relpath(path, out_root),
                           "source": source, "alt": img.get("alt", "")})

    return {
        "name": heading.get_text(strip=True) if heading else "",
        "title": title.get_text(strip=True) if title else None,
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
        url = urljoin(BASE_URL, category_link["href"])

        category = {"slug": slug, "name": category_link.get_text(strip=True),
                    "url": url, "image": None, "products": []}

        tile = catalog_soup.select_one(f'a[href="/catalog/{slug}/"] img')
        if tile:
            path = download_image(urljoin(BASE_URL, tile["src"]),
                                  os.path.join(out_root, "images", "categories"), slug)
            category["image"] = os.path.relpath(path, out_root) if path else None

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
    pages = {}
    folder = os.path.join(out_root, "images", "site")
    for key, path in PAGES.items():
        url = BASE_URL + path
        soup = fetch_soup(url)
        column = main_column(soup)
        images = []
        for img in column.select("img"):
            source = urljoin(BASE_URL, img.get("src", ""))
            name = os.path.splitext(os.path.basename(urlparse(source).path))[0]
            saved = download_image(source, folder, name)
            if saved:
                images.append({"file": os.path.relpath(saved, out_root),
                               "source": source, "alt": img.get("alt", "")})
        pages[key] = {"url": url,
                      "title": soup.title.get_text(strip=True) if soup.title else "",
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
    download_image(BASE_URL + "/img/logo.png", os.path.join(out_root, "images", "site"), "logo")
    download_image(BASE_URL + "/img/slide1.jpg", os.path.join(out_root, "images", "site"), "slide1")

    with open(os.path.join(out_root, "catalog.json"), "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    total = sum(len(category["products"]) for category in data["categories"])
    print(f"done: {total} products")


if __name__ == "__main__":
    main()
