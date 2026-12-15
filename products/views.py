from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .models import Category, Product, Review

# Everything a product card needs, loaded in a fixed number of queries.
CARD_RELATED = ('images', 'color_variant', 'size_variant')


def _cards():
    return (Product.objects
            .select_related('category')
            .prefetch_related(*CARD_RELATED))


def get_product(request, slug):
    product = get_object_or_404(_cards(), slug=slug)
    images  = product.images.all()
    colors  = product.color_variant.all()
    sizes   = product.size_variant.all()

    related = []
    if product.category_id:
        related = list(_cards()
                       .filter(category_id=product.category_id)
                       .exclude(pk=product.pk)[:4])

    reviews = list(product.reviews.select_related('user').order_by('-created_at'))
    review_count   = len(reviews)
    average_rating = round(sum(r.rating for r in reviews) / review_count, 1) if review_count else 0
    user_review = None
    if request.user.is_authenticated:
        user_review = next((r for r in reviews if r.user_id == request.user.id), None)

    context = {
        'product':        product,
        'images':         images,
        'colors':         colors,
        'sizes':          sizes,
        'related':        related,
        'reviews':        reviews,
        'user_review':    user_review,
        'average_rating': average_rating,
        'review_count':   review_count,
        'rating_range':   range(1, 6),
    }
    return render(request, 'products/product.html', context)


def category_products(request, slug):
    category = get_object_or_404(Category, slug=slug)
    products = _cards().filter(category=category).order_by('-created_at')
    return render(request, 'products/category.html',
                  {'category': category, 'products': products})


def all_products(request):
    products   = _cards()
    categories = Category.objects.all()

    q             = request.GET.get('q', '').strip()
    sort          = request.GET.get('sort', 'newest')
    category_slug = request.GET.get('category', '')

    if q:
        products = products.filter(product_name__icontains=q)
    if category_slug:
        products = products.filter(category__slug=category_slug)

    # Values match the <select> in all_products.html.
    ordering = {
        'price_low':  'price',
        'price_high': '-price',
        'newest':     '-created_at',
    }
    if sort not in ordering:
        sort = 'newest'
    products = products.order_by(ordering[sort])

    context = {
        'products':          products,
        'categories':        categories,
        'query':             q,
        'sort':              sort,
        'selected_category': category_slug,
    }
    return render(request, 'products/all_products.html', context)


@login_required
def add_review(request, slug):
    product = get_object_or_404(Product, slug=slug)

    if request.method == 'POST':
        rating  = request.POST.get('rating', '')
        comment = request.POST.get('comment', '').strip()

        if rating not in ('1', '2', '3', '4', '5'):
            messages.error(request, 'Please select a star rating from 1 to 5.')
            return redirect('get-product', slug=slug)

        Review.objects.update_or_create(
            product=product,
            user=request.user,
            defaults={'rating': int(rating), 'comment': comment},
        )
        messages.success(request, 'Your review has been submitted!')

    return redirect('get-product', slug=slug)