import re
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from store_db import StoreError, database

ASSETS = Path(__file__).resolve().parent / "Assets"
UPLOADS = ASSETS.parent / "uploads"
IMAGE_LIMIT = 5 * 1024 * 1024
SEED_IMAGES = {
    "ELEC001": "headphones_test.webp",
    "ELEC002": "smart_watch.webp",
    "ELEC003": "wireless_mouse.webp",
    "FASH001": "mens_tshirts.webp",
    "FASH002": "womens_jeans.webp",
    "HOME001": "electric_kettle.webp",
    "HOME002": "mixer_grinder.webp",
    "BOOK001": "DBMS_book.webp",
}


def migrate_product_images():
    with database() as cursor:
        cursor.execute("SELECT GET_LOCK('ecommerce_product_images_migration', 10) AS acquired")
        if cursor.fetchone()["acquired"] != 1:
            raise StoreError("Could not lock the product image migration. Restart the storefront.", 503)
        cursor.execute(
            """SELECT 1 FROM information_schema.columns
               WHERE table_schema = DATABASE() AND table_name = 'products' AND column_name = 'image_path'"""
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE products ADD COLUMN image_path VARCHAR(255) NULL")
        cursor.executemany(
            "UPDATE products SET image_path = %s WHERE sku = %s AND image_path IS NULL",
            [(f"assets/{name}", sku) for sku, name in SEED_IMAGES.items() if (ASSETS / name).is_file()],
        )
        # MySQL releases the named lock when the connection closes after commit.


def read_upload(upload):
    if upload is None or not upload.filename:
        return None
    upload.stream.seek(0, 2)
    length = upload.stream.tell()
    upload.stream.seek(0)
    if length > IMAGE_LIMIT:
        raise StoreError("Choose an image up to 5 MB.", 413)
    try:
        with Image.open(upload.stream, formats=["JPEG", "PNG", "WEBP"]) as original:
            if original.width * original.height > 16_000_000:
                raise StoreError("Choose an image with at most 16 million pixels.")
            photo = ImageOps.exif_transpose(original)
            photo.thumbnail((1600, 1600))
            return photo.convert("RGBA" if "A" in photo.getbands() or "transparency" in photo.info else "RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as error:
        raise StoreError("Choose a valid JPEG, PNG, or WebP image.") from error


def new_upload_path():
    return f"uploads/{uuid4().hex}.webp"


def upload_name(path):
    if path and re.fullmatch(r"uploads/[0-9a-f]{32}\.webp", path):
        return path.split("/", 1)[1]
    return None


def write_upload(image, path):
    UPLOADS.mkdir(exist_ok=True)
    target = UPLOADS / upload_name(path)
    try:
        with target.open("xb") as destination:
            try:
                image.save(destination, format="WEBP", quality=88)
            except OSError:
                destination.close()
                target.unlink(missing_ok=True)
                raise
    except OSError as error:
        raise StoreError("Could not save the product image.", 503) from error
