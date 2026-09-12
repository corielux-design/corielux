import json
from decimal import Decimal, InvalidOperation

from django.db import transaction

from .models import Product


CATEGORY_MAP = {
    "Bracelet": "BRACELET",
    "Earring": "EARRINGS",
    "Necklace": "NECKLACE",
    "Pendant": "PENDANTS",
}


def normalize_product(record):
    facts = record.get("verifiedFacts") or {}

    name = (
        record.get("finalName")
        or record.get("workingName")
        or record.get("sourceName")
        or record.get("sku")
        or ""
    ).strip()

    sku = (record.get("sku") or "").strip()

    sku_prefix = sku.split("-")[0].upper() if sku else ""

    SKU_CATEGORY_MAP = {
        "BRC": "BRACELET",
        "ERG": "EARRINGS",
        "NCK": "NECKLACE",
        "PDT": "PENDANTS",
    }

    category = SKU_CATEGORY_MAP.get(
        sku_prefix,
        "OTHER",
    )

    description = facts.get("description") or ""

    original_price_raw = facts.get("originalPrice")
    if original_price_raw in (None, ""):
        original_price = None
    else:
        try:
            original_price = Decimal(str(original_price_raw)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise ValueError("Invalid original price.")

    if original_price is not None and original_price < Decimal("0.00"):
        raise ValueError("Original price cannot be negative.")

    price_raw = facts.get("price")

    if price_raw in (None, ""):
        price = Decimal("0.00")
    else:
        try:
            price = Decimal(str(price_raw)).quantize(
                Decimal("0.01")
            )
        except (InvalidOperation, ValueError):
            raise ValueError("Invalid price.")

    quantity_raw = facts.get("quantity")

    if quantity_raw in (None, ""):
        stock = 0
    else:
        try:
            stock = int(quantity_raw)
        except (TypeError, ValueError):
            raise ValueError("Invalid stock quantity.")

    if price < Decimal("0.00"):
        raise ValueError("Price cannot be negative.")

    if stock < 0:
        raise ValueError("Stock cannot be negative.")

    status = (record.get("status") or "").lower()

    is_active = status in {
        "active",
        "published",
        "live",
    }

    return {
        "name": name,
        "sku": sku,
        "category": category,
        "description": description,
        "price": price,
        "original_price": original_price,
        "stock": stock,
        "is_active": is_active,
        "image_path": record.get("image") or "",
    }


def load_catalogue(uploaded_file):
    try:
        raw_data = uploaded_file.read().decode("utf-8")
        catalogue = json.loads(raw_data)
    except UnicodeDecodeError:
        raise ValueError("The JSON file must use UTF-8 encoding.")
    except json.JSONDecodeError:
        raise ValueError("The uploaded file is not valid JSON.")

    if not isinstance(catalogue, list):
        raise ValueError(
            "The catalogue JSON must contain a top-level array."
        )

    return catalogue


def preview_product_import(uploaded_file):
    catalogue = load_catalogue(uploaded_file)

    results = []
    seen_skus = set()

    for index, record in enumerate(catalogue, start=1):

        if not isinstance(record, dict):
            results.append({
                "row": index,
                "valid": False,
                "action": "error",
                "sku": "",
                "name": "",
                "error": "Product record must be a JSON object.",
            })
            continue

        try:
            product = normalize_product(record)

            if not product["name"]:
                raise ValueError("Product name is missing.")

            if not product["sku"]:
                raise ValueError("SKU is missing.")

            if product["sku"] in seen_skus:
                raise ValueError(
                    "Duplicate SKU inside uploaded JSON."
                )

            seen_skus.add(product["sku"])

            existing = Product.objects.filter(
                sku=product["sku"]
            ).first()

            action = "update" if existing else "create"

            results.append({
                "row": index,
                "valid": True,
                "action": action,
                "sku": product["sku"],
                "name": product["name"],
                "category": product["category"],
                "price": str(product["price"]),
                "stock": product["stock"],
                "is_active": product["is_active"],
                "image_path": product["image_path"],
                "error": None,
            })

        except Exception as exc:
            results.append({
                "row": index,
                "valid": False,
                "action": "error",
                "sku": record.get("sku", ""),
                "name": (
                    record.get("finalName")
                    or record.get("workingName")
                    or record.get("sourceName")
                    or ""
                ),
                "error": str(exc),
            })

    return results


@transaction.atomic
def commit_product_import(uploaded_file, existing_behavior="update"):
    catalogue = load_catalogue(uploaded_file)

    created = 0
    updated = 0
    skipped = 0
    errors = []

    seen_skus = set()

    for index, record in enumerate(catalogue, start=1):

        if not isinstance(record, dict):
            errors.append({
                "row": index,
                "sku": "",
                "error": "Product record must be a JSON object.",
            })
            continue

        try:
            product_data = normalize_product(record)

            name = product_data["name"]
            sku = product_data["sku"]

            if not name:
                raise ValueError("Product name is missing.")

            if not sku:
                raise ValueError("SKU is missing.")

            if sku in seen_skus:
                raise ValueError(
                    "Duplicate SKU inside uploaded JSON."
                )

            seen_skus.add(sku)

            existing = Product.objects.filter(
                sku=sku
            ).first()

            if existing:
                if existing_behavior == "skip":
                    skipped += 1
                    continue

                if existing_behavior == "error":
                    raise ValueError(
                        f"SKU {sku} already exists."
                    )

                existing.name = name
                existing.category = product_data["category"]
                existing.description = product_data["description"]
                existing.price = product_data["price"]
                existing.original_price = product_data["original_price"]
                existing.stock = product_data["stock"]
                existing.is_active = product_data["is_active"]

                existing.save()

                updated += 1

            else:
                Product.objects.create(
                    name=name,
                    sku=sku,
                    category=product_data["category"],
                    description=product_data["description"],
                    price=product_data["price"],
                    original_price=product_data["original_price"],
                    stock=product_data["stock"],
                    is_active=product_data["is_active"],
                )

                created += 1

        except Exception as exc:
            errors.append({
                "row": index,
                "sku": record.get("sku", ""),
                "error": str(exc),
            })

    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "failed": len(errors),
        "errors": errors,
    }
