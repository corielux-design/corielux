from decimal import Decimal, InvalidOperation

from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import ContactInquiry, Product

from .product_import_service import (
    preview_product_import,
    commit_product_import,
)

from .product_image_service import (
    attach_product_images_from_folder,
)

@staff_member_required
@require_http_methods(["GET"])
def product_list_api(request):
    products = Product.objects.all().order_by("-id")

    data = []

    for product in products:
        data.append(
            {
                "id": product.id,
                "name": product.name,
                "sku": product.sku or "",
                "category": product.category,
                "description": product.description,
                "price": str(product.price),
                "stock": product.stock,
                "is_active": product.is_active,
                "image": (
                    request.build_absolute_uri(product.image.url)
                    if product.image
                    else None
                ),
                "created_at": product.created_at.isoformat(),
                "updated_at": product.updated_at.isoformat(),
            }
        )

    return JsonResponse(
        {
            "success": True,
            "products": data,
        }
    )

@staff_member_required
@require_http_methods(["POST"])
def product_import_preview_api(request):

    uploaded_file = request.FILES.get("file")

    if not uploaded_file:
        return JsonResponse(
            {
                "success": False,
                "message": "Please upload a JSON file.",
            },
            status=400,
        )

    try:
        results = preview_product_import(
            uploaded_file
        )

    except ValueError as exc:
        return JsonResponse(
            {
                "success": False,
                "message": str(exc),
            },
            status=400,
        )

    valid = [
        row for row in results
        if row["valid"]
    ]

    new_count = sum(
        1 for row in valid
        if row["action"] == "create"
    )

    update_count = sum(
        1 for row in valid
        if row["action"] == "update"
    )

    error_count = sum(
        1 for row in results
        if not row["valid"]
    )

    return JsonResponse({
        "success": True,
        "total": len(results),
        "new": new_count,
        "updates": update_count,
        "errors": error_count,
        "products": results,
    })


@staff_member_required
@require_http_methods(["POST"])
def product_import_commit_api(request):

    uploaded_file = request.FILES.get("file")

    if not uploaded_file:
        return JsonResponse(
            {
                "success": False,
                "message": "Please upload a JSON file.",
            },
            status=400,
        )

    behavior = request.POST.get(
        "existing_behavior",
        "update",
    )

    if behavior not in {
        "update",
        "skip",
        "error",
    }:
        return JsonResponse(
            {
                "success": False,
                "message": "Invalid duplicate behavior.",
            },
            status=400,
        )

    try:
        result = commit_product_import(
            uploaded_file,
            existing_behavior=behavior,
        )

    except ValueError as exc:
        return JsonResponse(
            {
                "success": False,
                "message": str(exc),
            },
            status=400,
        )

    return JsonResponse({
        "success": True,
        "message": "Product import completed.",
        **result,
    })

@staff_member_required
@require_http_methods(["POST"])
def product_save_api(request):
    product_id = request.POST.get("id", "").strip()

    name = request.POST.get("name", "").strip()
    sku = request.POST.get("sku", "").strip()
    category = request.POST.get("category", "OTHER").strip()
    description = request.POST.get("description", "").strip()
    price_raw = request.POST.get("price", "").strip()
    stock_raw = request.POST.get("stock", "").strip()
    is_active_raw = request.POST.get("is_active", "true").strip().lower()

    if not name:
        return JsonResponse(
            {
                "success": False,
                "message": "Product name is required.",
            },
            status=400,
        )

    if category not in {
        choice[0]
        for choice in Product.CATEGORY_CHOICES
    }:
        return JsonResponse(
            {
                "success": False,
                "message": "Invalid product category.",
            },
            status=400,
        )

    try:
        price = Decimal(price_raw).quantize(
            Decimal("0.01")
        )

    except (InvalidOperation, ValueError):
        return JsonResponse(
            {
                "success": False,
                "message": "Invalid product price.",
            },
            status=400,
        )

    if price < Decimal("0.00"):
        return JsonResponse(
            {
                "success": False,
                "message": "Product price cannot be negative.",
            },
            status=400,
        )

    try:
        stock = int(stock_raw)

    except (TypeError, ValueError):
        return JsonResponse(
            {
                "success": False,
                "message": "Invalid stock quantity.",
            },
            status=400,
        )

    if stock < 0:
        return JsonResponse(
            {
                "success": False,
                "message": "Stock cannot be negative.",
            },
            status=400,
        )

    is_active = is_active_raw in {
        "true",
        "1",
        "yes",
        "on",
        "active",
    }

    if product_id:
        try:
            product = Product.objects.get(
                id=product_id
            )

        except Product.DoesNotExist:
            return JsonResponse(
                {
                    "success": False,
                    "message": "Product not found.",
                },
                status=404,
            )

    else:
        product = Product()

    if sku:
        existing_sku = (
            Product.objects
            .filter(sku=sku)
            .exclude(pk=product.pk if product.pk else None)
            .first()
        )

        if existing_sku:
            return JsonResponse(
                {
                    "success": False,
                    "message": (
                        "That SKU is already used by another product."
                    ),
                },
                status=400,
            )

    product.name = name
    product.sku = sku or None
    product.category = category
    product.description = description
    product.price = price
    product.stock = stock
    product.is_active = is_active

    image = request.FILES.get("image")

    if image:
        product.image = image

    product.save()

    return JsonResponse(
        {
            "success": True,
            "message": (
                "Product updated successfully."
                if product_id
                else "Product created successfully."
            ),
            "product": {
                "id": product.id,
                "name": product.name,
                "sku": product.sku or "",
                "category": product.category,
                "description": product.description,
                "price": str(product.price),
                "stock": product.stock,
                "is_active": product.is_active,
                "image": (
                    request.build_absolute_uri(
                        product.image.url
                    )
                    if product.image
                    else None
                ),
            },
        }
    )


@staff_member_required
@require_http_methods(["POST"])
def product_toggle_api(request, product_id):
    try:
        product = Product.objects.get(
            id=product_id
        )

    except Product.DoesNotExist:
        return JsonResponse(
            {
                "success": False,
                "message": "Product not found.",
            },
            status=404,
        )

    product.is_active = not product.is_active

    product.save(
        update_fields=[
            "is_active",
            "updated_at",
        ]
    )

    return JsonResponse(
        {
            "success": True,
            "message": (
                "Product activated."
                if product.is_active
                else "Product deactivated."
            ),
            "is_active": product.is_active,
        }
    )


# ============================================================
# CUSTOMER CONTACT INQUIRIES
# ============================================================

@csrf_exempt
@require_http_methods(["POST"])
def contact_inquiry_create_api(request):
    name = request.POST.get("name", "").strip()
    email = request.POST.get("email", "").strip()
    subject = request.POST.get("subject", "").strip()
    message = request.POST.get("message", "").strip()

    if not name:
        return JsonResponse(
            {
                "success": False,
                "message": "Please enter your name.",
            },
            status=400,
        )

    if not email:
        return JsonResponse(
            {
                "success": False,
                "message": "Please enter your email.",
            },
            status=400,
        )

    if not subject:
        return JsonResponse(
            {
                "success": False,
                "message": "Please enter a subject.",
            },
            status=400,
        )

    if not message:
        return JsonResponse(
            {
                "success": False,
                "message": "Please enter your message.",
            },
            status=400,
        )

    if len(name) > 255:
        return JsonResponse(
            {
                "success": False,
                "message": "Name is too long.",
            },
            status=400,
        )

    if len(email) > 254:
        return JsonResponse(
            {
                "success": False,
                "message": "Email is too long.",
            },
            status=400,
        )

    if len(subject) > 255:
        return JsonResponse(
            {
                "success": False,
                "message": "Subject is too long.",
            },
            status=400,
        )

    inquiry = ContactInquiry.objects.create(
        name=name,
        email=email,
        subject=subject,
        message=message,
    )

    return JsonResponse(
        {
            "success": True,
            "message": "Thank you. We have received your message.",
            "inquiry_id": inquiry.id,
        }
    )


@staff_member_required
@require_http_methods(["GET"])
def inquiry_list_api(request):
    inquiries = ContactInquiry.objects.all().order_by("-created_at")

    data = []

    for inquiry in inquiries:
        data.append(
            {
                "id": inquiry.id,
                "name": inquiry.name,
                "email": inquiry.email,
                "subject": inquiry.subject,
                "message": inquiry.message,
                "is_read": inquiry.is_read,
                "created_at": inquiry.created_at.isoformat(),
                "read_at": (
                    inquiry.read_at.isoformat()
                    if inquiry.read_at
                    else None
                ),
            }
        )

    return JsonResponse(
        {
            "success": True,
            "inquiries": data,
            "unread_count": sum(
                1 for inquiry in data if not inquiry["is_read"]
            ),
        }
    )


@staff_member_required
@require_http_methods(["POST"])
def inquiry_mark_read_api(request, inquiry_id):
    try:
        inquiry = ContactInquiry.objects.get(
            id=inquiry_id
        )

    except ContactInquiry.DoesNotExist:
        return JsonResponse(
            {
                "success": False,
                "message": "Inquiry not found.",
            },
            status=404,
        )

    inquiry.is_read = True
    inquiry.read_at = timezone.now()

    inquiry.save(
        update_fields=[
            "is_read",
            "read_at",
        ]
    )

    return JsonResponse(
        {
            "success": True,
            "message": "Inquiry marked as read.",
        }
    )

@staff_member_required
@require_http_methods(["POST"])
def product_image_bulk_attach_api(request):
    folder_path = request.POST.get(
        "folder_path",
        "",
    ).strip()

    if not folder_path:
        return JsonResponse(
            {
                "success": False,
                "message": "Image folder path is required.",
            },
            status=400,
        )

    try:
        result = attach_product_images_from_folder(
            folder_path
        )

    except ValueError as exc:
        return JsonResponse(
            {
                "success": False,
                "message": str(exc),
            },
            status=400,
        )

    return JsonResponse({
        "success": True,
        "message": "Bulk image attachment completed.",
        **result,
    })
