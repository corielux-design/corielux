from pathlib import Path

from django.core.files import File
from django.db import transaction

from .models import Product


@transaction.atomic
def attach_product_images_from_folder(folder_path):
    folder = Path(folder_path)

    if not folder.exists():
        raise ValueError("Image folder does not exist.")

    if not folder.is_dir():
        raise ValueError("Image path must be a folder.")

    supported_extensions = {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
    }

    matched = 0
    missing_product = 0
    skipped = 0
    failed = []

    for image_path in folder.iterdir():

        if not image_path.is_file():
            continue

        if image_path.suffix.lower() not in supported_extensions:
            continue

        sku = image_path.stem.strip()

        try:
            product = Product.objects.filter(
                sku=sku
            ).first()

            if not product:
                missing_product += 1

                failed.append({
                    "file": image_path.name,
                    "sku": sku,
                    "error": "No product found with this SKU.",
                })

                continue

            # Skip if the product already has an image.
            if product.image:
                skipped += 1
                continue

            with image_path.open("rb") as image_file:
                product.image.save(
                    image_path.name,
                    File(image_file),
                    save=True,
                )

            matched += 1

        except Exception as exc:
            failed.append({
                "file": image_path.name,
                "sku": sku,
                "error": str(exc),
            })

    return {
        "matched": matched,
        "missing_product": missing_product,
        "skipped": skipped,
        "failed": len(failed),
        "errors": failed,
    }