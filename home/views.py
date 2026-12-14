from django.shortcuts import render

from products.models import Product

HOME_PRODUCT_LIMIT = 8


def index(request):
    products = (
        Product.objects
        .select_related('category')                                      # card shows the category name
        .prefetch_related('images', 'color_variant', 'size_variant')     # image + "Options" check, no per-card queries
        .order_by('-created_at')[:HOME_PRODUCT_LIMIT]                    # newest first; "View all" covers the rest
    )
    return render(request, 'home/index.html', {'products': products})