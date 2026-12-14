from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from products.models import Product
from .models import Cart, CartItem, FREE_SHIPPING_THRESHOLD, shipping_for


@login_required(login_url='login')
def cart_page(request):
    cart, _ = Cart.objects.get_or_create(user=request.user)
    total    = cart.get_cart_total()
    shipping = shipping_for(total)

    context = {
        'cart':                    cart,
        'items':                   cart.cart_items.select_related('product', 'color_variant', 'size_variant'),
        'shipping':                shipping,
        'grand_total':             total + shipping,
        'shipping_remaining':      max(Decimal('0'), FREE_SHIPPING_THRESHOLD - total),
        'free_shipping_threshold': FREE_SHIPPING_THRESHOLD,
    }
    return render(request, 'cart/cart.html', context)


@login_required(login_url='login')
@require_POST
def add_to_cart(request, product_slug):
    product = get_object_or_404(Product, slug=product_slug)

    if not product.is_in_stock():
        messages.error(request, f"Sorry, '{product.product_name}' is out of stock.")
        return redirect('get-product', slug=product.slug)

    color_name = request.POST.get('color')
    size_name  = request.POST.get('size')

    # Look variants up through the product, so a user can't post a variant it doesn't offer.
    color_variant = product.color_variant.filter(color_name=color_name).first() if color_name else None
    size_variant  = product.size_variant.filter(size_name=size_name).first()    if size_name  else None

    if product.color_variant.exists() and color_variant is None:
        messages.error(request, "Please choose a color.")
        return redirect('get-product', slug=product.slug)
    if product.size_variant.exists() and size_variant is None:
        messages.error(request, "Please choose a size.")
        return redirect('get-product', slug=product.slug)

    cart, _ = Cart.objects.get_or_create(user=request.user)

    cart_item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        color_variant=color_variant,
        size_variant=size_variant,
    )
    if not created:
        if cart_item.quantity >= product.stock:
            messages.error(request, f"Only {product.stock} of '{product.product_name}' in stock.")
            return redirect('cart')
        cart_item.quantity += 1
        cart_item.save()

    messages.success(request, f"'{product.product_name}' added to cart!")
    return redirect('cart')


@login_required(login_url='login')
@require_POST
def remove_from_cart(request, item_uid):
    cart_item    = get_object_or_404(CartItem, uid=item_uid, cart__user=request.user)
    product_name = cart_item.product.product_name
    cart_item.delete()
    messages.success(request, f"'{product_name}' removed from cart.")
    return redirect('cart')


@login_required(login_url='login')
@require_POST
def update_cart_quantity(request, item_uid):
    cart_item = get_object_or_404(CartItem, uid=item_uid, cart__user=request.user)
    action    = request.POST.get('action')

    if action == 'increase':
        if cart_item.quantity < cart_item.product.stock:
            cart_item.quantity += 1
            cart_item.save()
        else:
            messages.error(request, f"Only {cart_item.product.stock} in stock.")
    elif action == 'decrease':
        if cart_item.quantity > 1:
            cart_item.quantity -= 1
            cart_item.save()
        else:
            cart_item.delete()
            messages.info(request, "Item removed from cart.")

    return redirect('cart')