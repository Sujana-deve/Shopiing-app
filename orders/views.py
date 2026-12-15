import base64
import hashlib
import hmac
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from cart.models import Cart, shipping_for
from products.models import Product
from .models import Order, OrderItem


class OutOfStock(Exception):
    """Raised inside the order transaction so everything rolls back."""


# -- eSewa helpers ------------------------------------------------------------

def _sign(message):
    h = hmac.new(
        settings.ESEWA_SECRET_KEY.encode('utf-8'),
        message.encode('utf-8'),
        hashlib.sha256,
    )
    return base64.b64encode(h.digest()).decode('utf-8')


def generate_esewa_signature(total_amount, transaction_uuid, product_code):
    return _sign(
        f"total_amount={total_amount},transaction_uuid={transaction_uuid},product_code={product_code}"
    )


def verify_esewa_signature(decoded_data):
    signed_fields = decoded_data.get('signed_field_names', '').split(',')
    message = ','.join(f"{f}={decoded_data.get(f, '')}" for f in signed_fields)
    return hmac.compare_digest(_sign(message), decoded_data.get('signature', ''))


def _get_cart_items(user):
    cart = Cart.objects.filter(user=user).first()
    if cart is None:
        return None, None
    return cart, cart.cart_items.select_related('product', 'color_variant', 'size_variant')


# -- Checkout -----------------------------------------------------------------

@login_required
def checkout_page(request):
    cart, items = _get_cart_items(request.user)
    if not items:
        messages.error(request, "Your cart is empty.")
        return redirect('cart')

    subtotal    = sum((i.get_total_price() for i in items), Decimal('0'))
    shipping    = shipping_for(subtotal)
    grand_total = subtotal + shipping

    initial = {
        'first_name': request.user.first_name,
        'last_name':  request.user.last_name,
        'email':      request.user.email,
    }

    return render(request, 'orders/checkout.html', {
        'items':       items,
        'subtotal':    subtotal,
        'shipping':    shipping,
        'grand_total': grand_total,
        'initial':     initial,
    })


@login_required
def place_order(request):
    if request.method != 'POST':
        return redirect('checkout')

    cart, items = _get_cart_items(request.user)
    if not items:
        messages.error(request, "Your cart is empty.")
        return redirect('cart')

    required = ['first_name', 'last_name', 'email', 'phone', 'address', 'city']
    form = {f: request.POST.get(f, '').strip() for f in required + ['state', 'zip_code']}
    form['country'] = request.POST.get('country', '').strip() or 'Nepal'

    if not all(form[f] for f in required):
        messages.error(request, "Please fill in all required fields.")
        return redirect('checkout')

    payment_method = request.POST.get('payment_method', 'cash_on_delivery')
    if payment_method not in ('cash_on_delivery', 'esewa'):
        payment_method = 'cash_on_delivery'

    try:
        with transaction.atomic():      # order + items + stock + cart clearing: all or nothing
            subtotal = sum((i.get_total_price() for i in items), Decimal('0'))
            shipping = shipping_for(subtotal)

            order = Order.objects.create(
                user            = request.user,
                subtotal        = subtotal,
                shipping_charge = shipping,
                grand_total     = subtotal + shipping,
                payment_method  = payment_method,
                **form,
            )

            for item in items:
                # One conditional UPDATE: succeeds only if enough stock is left,
                # so two buyers can never both take the last unit.
                updated = Product.objects.filter(
                    pk=item.product_id, stock__gte=item.quantity
                ).update(stock=F('stock') - item.quantity)
                if not updated:
                    raise OutOfStock(item.product.product_name)

                OrderItem.objects.create(
                    order         = order,
                    product       = item.product,
                    product_name  = item.product.product_name,
                    color_variant = item.color_variant,
                    size_variant  = item.size_variant,
                    quantity      = item.quantity,
                    price         = item.get_unit_price(),
                )

            items.delete()
    except OutOfStock as exc:
        messages.error(request, f"Sorry, not enough stock left for '{exc}'. Please update your cart.")
        return redirect('cart')

    if order.payment_method == 'esewa':
        return redirect('initiate-esewa-payment', order_uid=order.uid)

    messages.success(request, f"Order #{order.get_short_id()} placed successfully!")
    return redirect('order-success', order_uid=order.uid)


# -- eSewa views --------------------------------------------------------------

@login_required
def initiate_esewa_payment(request, order_uid):
    order = get_object_or_404(Order, uid=order_uid, user=request.user, payment_method='esewa')

    if order.payment_status == 'paid':
        return redirect('order-success', order_uid=order.uid)

    # Demo mode: skip eSewa and mark the order paid. Never enable on a real shop.
    if settings.DEMO_PAYMENT:
        order.payment_status   = 'paid'
        order.status           = 'processing'
        order.transaction_code = 'DEMO'
        order.save()
        messages.success(request, f"Demo payment accepted. Order #{order.get_short_id()} confirmed.")
        return redirect('order-success', order_uid=order.uid)

    total_amount     = f"{order.grand_total:.2f}"
    transaction_uuid = str(order.uid)
    product_code     = settings.ESEWA_MERCHANT_CODE
    signature        = generate_esewa_signature(total_amount, transaction_uuid, product_code)
    site             = settings.SITE_URL.rstrip('/')

    return render(request, 'orders/esewa_redirect.html', {
        'order':            order,
        'esewa_url':        settings.ESEWA_PAYMENT_URL,
        'total_amount':     total_amount,
        'transaction_uuid': transaction_uuid,
        'product_code':     product_code,
        'signature':        signature,
        'success_url':      site + reverse('esewa-success'),
        'failure_url':      site + reverse('esewa-failure'),
    })


@login_required
def esewa_success(request):
    encoded_data = request.GET.get('data')
    if not encoded_data:
        messages.error(request, "Invalid payment response.")
        return redirect('order-history')

    try:
        decoded_data = json.loads(base64.b64decode(encoded_data).decode('utf-8'))
        if not isinstance(decoded_data, dict):
            raise ValueError("payload is not an object")
    except Exception:
        messages.error(request, "Could not read payment response.")
        return redirect('order-history')

    if not verify_esewa_signature(decoded_data):
        messages.error(request, "Payment verification failed.")
        return redirect('order-history')

    if decoded_data.get('product_code') != settings.ESEWA_MERCHANT_CODE:
        messages.error(request, "Payment verification failed.")
        return redirect('order-history')

    try:
        order = Order.objects.get(
            uid=decoded_data.get('transaction_uuid'),
            user=request.user,
            payment_method='esewa',
        )
    except (Order.DoesNotExist, ValidationError):
        messages.error(request, "Order not found.")
        return redirect('order-history')

    if decoded_data.get('status') != 'COMPLETE':
        messages.error(request, "Payment incomplete.")
        return redirect('order-history')

    try:
        paid_amount = Decimal(str(decoded_data.get('total_amount', '0')).replace(',', ''))
    except InvalidOperation:
        paid_amount = Decimal('0')
    if paid_amount != order.grand_total:
        messages.error(request, "Paid amount does not match the order total.")
        return redirect('order-history')

    if order.payment_status != 'paid':      # a refresh or old link must not redo this
        order.payment_status   = 'paid'
        order.status           = 'processing'
        order.transaction_code = str(decoded_data.get('transaction_code', ''))[:100]
        order.save()

    messages.success(request, f"Payment successful! Order #{order.get_short_id()} confirmed.")
    return redirect('order-success', order_uid=order.uid)


@login_required
def esewa_failure(request):
    messages.error(request, "Payment failed or was cancelled. Your order is saved. You can retry from order history.")
    return redirect('order-history')


# -- Order success / history --------------------------------------------------

@login_required
def order_success(request, order_uid):
    order = get_object_or_404(Order, uid=order_uid, user=request.user)
    return render(request, 'orders/order_success.html', {'order': order})


@login_required
def order_history(request):
    orders = Order.objects.filter(user=request.user).prefetch_related('items__product')
    return render(request, 'orders/order_history.html', {'orders': orders})