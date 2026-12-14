from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models

from base.models import BaseModel
from products.models import Product, ColorVariant, SizeVariant

# One shipping rule for the whole project. Cart page and checkout both use this.
FREE_SHIPPING_THRESHOLD = Decimal('2000')
SHIPPING_FEE            = Decimal('150')


def shipping_for(subtotal):
    return Decimal('0') if subtotal >= FREE_SHIPPING_THRESHOLD else SHIPPING_FEE


class Cart(BaseModel):
    user    = models.OneToOneField(User, on_delete=models.CASCADE, related_name='cart')
    is_paid = models.BooleanField(default=False)   # no longer used by the views

    def __str__(self):
        return f"Cart of {self.user.email}"

    def get_cart_count(self):
        return self.cart_items.count()

    def get_cart_total(self):
        items = self.cart_items.select_related('product', 'color_variant', 'size_variant')
        return sum((item.get_total_price() for item in items), Decimal('0'))

    def get_shipping(self):
        return shipping_for(self.get_cart_total())


class CartItem(BaseModel):
    cart          = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='cart_items')
    product       = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity      = models.PositiveIntegerField(default=1)
    color_variant = models.ForeignKey(ColorVariant, on_delete=models.SET_NULL,
                                      null=True, blank=True)
    size_variant  = models.ForeignKey(SizeVariant, on_delete=models.SET_NULL,
                                      null=True, blank=True)

    def __str__(self):
        return f"{self.quantity}x {self.product.product_name}"

    def get_unit_price(self):
        price = self.product.get_discounted_price()
        if self.color_variant:
            price += self.color_variant.price
        if self.size_variant:
            price += self.size_variant.price
        return price

    def get_total_price(self):
        return self.get_unit_price() * self.quantity