import base64
import hashlib
import hmac
import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.contrib.messages.storage.cookie import CookieStorage
from django.test import RequestFactory, TestCase, override_settings

from cart.models import Cart, CartItem, shipping_for
from products.models import Product
from . import views
from .models import Order

ESEWA = dict(ESEWA_SECRET_KEY='test-secret', ESEWA_MERCHANT_CODE='EPAYTEST')


def make_request(user, method='get', data=None):
    """Build a request for calling a view function directly."""
    request = getattr(RequestFactory(), method)('/', data or {})
    request.user = user
    request._messages = CookieStorage(request)
    return request


def new_user():
    return User.objects.create_user('buyer@example.com', 'buyer@example.com', 'pass12345-xyz')


class CartAndOrderTests(TestCase):

    def setUp(self):
        self.user    = new_user()
        self.cart    = Cart.objects.create(user=self.user)
        # 1000 with 10% off -> 900 each
        self.product = Product.objects.create(
            product_name='Tee', slug='tee', price=1000, discount=10, stock=5)

    def form(self, **extra):
        data = {
            'first_name': 'Sujana', 'last_name': 'Sharma', 'email': 'a@b.com',
            'phone': '9800000000', 'address': 'Lakeside', 'city': 'Pokhara',
            'payment_method': 'cash_on_delivery',
        }
        data.update(extra)
        return data

    def test_cart_total_and_shipping_rule(self):
        item = CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)
        self.assertEqual(self.cart.get_cart_total(), Decimal('1800.00'))
        self.assertEqual(shipping_for(self.cart.get_cart_total()), Decimal('150'))

        item.quantity = 3          # 2700 >= 2000 -> free shipping
        item.save()
        self.assertEqual(shipping_for(self.cart.get_cart_total()), Decimal('0'))

    def test_place_order_snapshots_price_decrements_stock_clears_cart(self):
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)

        views.place_order(make_request(self.user, 'post', self.form()))

        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal('1800.00'))
        self.assertEqual(order.grand_total, Decimal('1950.00'))      # + 150 shipping
        item = order.items.get()
        self.assertEqual(item.price, Decimal('900.00'))
        self.assertEqual(item.product_name, 'Tee')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertFalse(self.cart.cart_items.exists())

    def test_out_of_stock_rolls_back_everything(self):
        scarce = Product.objects.create(
            product_name='Cap', slug='cap', price=500, discount=0, stock=1)
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)  # ok
        CartItem.objects.create(cart=self.cart, product=scarce, quantity=2)        # only 1 left

        views.place_order(make_request(self.user, 'post', self.form()))

        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        scarce.refresh_from_db()
        self.assertEqual(self.product.stock, 5)      # decrement was rolled back
        self.assertEqual(scarce.stock, 1)
        self.assertEqual(self.cart.cart_items.count(), 2)

    def test_missing_address_creates_no_order(self):
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=1)
        views.place_order(make_request(self.user, 'post', self.form(address='')))
        self.assertEqual(Order.objects.count(), 0)


@override_settings(**ESEWA)
class EsewaReturnTests(TestCase):

    def setUp(self):
        self.user  = new_user()
        self.order = Order.objects.create(
            user=self.user, first_name='A', last_name='B', email='a@b.com',
            phone='9800000000', address='x', city='y', state='', zip_code='',
            subtotal=Decimal('1800'), shipping_charge=Decimal('150'),
            grand_total=Decimal('1950.00'), payment_method='esewa')

    def payload(self, signed_amount, sent_amount=None, status='COMPLETE'):
        """Base64 payload like eSewa's. Signed over signed_amount, sent with sent_amount."""
        fields = 'transaction_code,status,total_amount,transaction_uuid,product_code,signed_field_names'
        data = {
            'transaction_code': '000ABC', 'status': status,
            'total_amount': signed_amount, 'transaction_uuid': str(self.order.uid),
            'product_code': 'EPAYTEST', 'signed_field_names': fields,
        }
        message = ','.join(f"{f}={data[f]}" for f in fields.split(','))
        data['signature'] = base64.b64encode(
            hmac.new(b'test-secret', message.encode(), hashlib.sha256).digest()).decode()
        if sent_amount is not None:
            data['total_amount'] = sent_amount          # tamper after signing
        return base64.b64encode(json.dumps(data).encode()).decode()

    def call(self, encoded):
        views.esewa_success(make_request(self.user, 'get', {'data': encoded}))
        self.order.refresh_from_db()

    def test_valid_payment_marks_order_paid(self):
        self.call(self.payload('1950.0'))
        self.assertEqual(self.order.payment_status, 'paid')
        self.assertEqual(self.order.status, 'processing')
        self.assertEqual(self.order.transaction_code, '000ABC')

    def test_tampered_payload_is_rejected(self):
        self.call(self.payload('1950.0', sent_amount='1.0'))     # signature no longer matches
        self.assertEqual(self.order.payment_status, 'unpaid')

    def test_correctly_signed_but_wrong_amount_is_rejected(self):
        self.call(self.payload('1.0'))
        self.assertEqual(self.order.payment_status, 'unpaid')

    def test_incomplete_status_is_rejected(self):
        self.call(self.payload('1950.0', status='PENDING'))
        self.assertEqual(self.order.payment_status, 'unpaid')