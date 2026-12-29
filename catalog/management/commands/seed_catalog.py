import random
import textwrap
from datetime import timedelta
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from cart.models import Coupon
from catalog.models import Category, Product, ProductImage, ProductVariant

# (name, price, sale price or None)
CATALOG = {
    "Clothing": {
        "Men": [("Oversized Cotton Tee", 29, None), ("Slim Fit Jeans", 69, 55), ("Oxford Button Shirt", 55, None),
                ("Bomber Jacket", 99, None), ("Essential Hoodie", 59, 45)],
        "Women": [("Ribbed Tank Top", 25, None), ("High-Rise Straight Jeans", 72, None), ("Relaxed Linen Shirt", 49, 39),
                  ("Cropped Denim Jacket", 85, None), ("Fleece Zip Hoodie", 62, None)],
        "Kids": [("Kids Graphic Tee", 18, None), ("Kids Jogger Pants", 28, 22), ("Kids Zip Hoodie", 35, None),
                 ("Kids Denim Jacket", 42, None)],
    },
    "Shoes": {
        "Sneakers": [("Court Leather Sneaker", 95, None), ("Everyday Canvas Sneaker", 55, 45), ("Chunky Runner", 110, None)],
        "Formal": [("Oxford Leather Shoe", 130, None), ("Classic Derby", 120, 99), ("Suede Loafer", 115, None)],
        "Sandals": [("Slide Sandal", 35, None), ("Leather Strap Sandal", 60, None)],
        "Sports": [("Road Running Shoe", 105, None), ("Trail Runner", 120, 95), ("Training Shoe", 98, None)],
    },
    "Watches": {
        "Analog": [("Minimal Analog Watch", 120, None), ("Steel Chronograph", 189, 159), ("Leather Strap Watch", 140, None)],
        "Digital": [("Retro Digital Watch", 65, None), ("Sport Digital Watch", 79, 59)],
        "Smart": [("Smart Watch S2", 199, 159), ("Smart Watch Active", 249, None), ("Smart Band One", 89, None)],
    },
    "Accessories": {
        "Bags": [("Everyday Backpack", 75, None), ("Leather Tote", 98, 79), ("Crossbody Bag", 68, None)],
        "Belts": [("Classic Leather Belt", 35, None), ("Woven Belt", 28, None)],
        "Wallets": [("Leather Bifold Wallet", 39, None), ("Slim Card Holder", 25, 19)],
        "Caps": [("Cotton Cap", 22, None), ("Wool Beanie", 20, None)],
        "Sunglasses": [("Square Frame Sunglasses", 45, None), ("Round Metal Sunglasses", 52, 39)],
        "Jewellery": [("Silver Chain Necklace", 48, None), ("Stainless Steel Ring", 30, None)],
    },
}

TOP_INFO = {
    "Clothing": "T-shirts, shirts, jeans, jackets and hoodies for men, women and kids.",
    "Shoes": "Sneakers, formal shoes, sandals and sports shoes.",
    "Watches": "Analog, digital and smart watches.",
    "Accessories": "Bags, belts, wallets, caps, sunglasses and jewellery.",
}
MATERIAL = {
    "Clothing": "Cut from soft, breathable cotton blends with a clean fit and reinforced stitching.",
    "Shoes": "Built on a cushioned sole with a durable upper that holds its shape.",
    "Watches": "Scratch-resistant crystal, a secure clasp and water resistance for daily wear.",
    "Accessories": "Made from quality materials and finished with care for everyday use.",
}
BRANDS = {
    "Clothing": ["Next Generations"],
    "Shoes": ["Stride", "Next Generations", "Atlas"],
    "Watches": ["Orion", "Kairo", "Vanta"],
    "Accessories": ["Next Generations", "Atlas"],
}
SIZES = {
    "Men": ["S", "M", "L", "XL"], "Women": ["XS", "S", "M", "L"], "Kids": ["4-5Y", "6-7Y", "8-9Y", "10-11Y"],
    "Sneakers": ["39", "40", "41", "42", "43", "44"], "Formal": ["39", "40", "41", "42", "43", "44"],
    "Sandals": ["39", "40", "41", "42", "43", "44"], "Sports": ["39", "40", "41", "42", "43", "44"],
    "Belts": ["S", "M", "L"],
}
COLORS = {
    "Clothing": ["Black", "White", "Gray", "Navy"], "Shoes": ["Black", "White", "Brown"],
    "Watches": ["Black", "Silver"], "Accessories": ["Black", "Brown", "Silver"],
}
# (background, text): grayscale only, matching the store theme
TONES = [("#F2F2F2", "#1A1A1A"), ("#D9D9D9", "#1A1A1A"), ("#6B6B6B", "#FFFFFF"), ("#1A1A1A", "#FFFFFF")]


def load_font(size):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def placeholder_image(label, tone, size=(800, 1000)):
    bg, fg = TONES[tone % len(TONES)]
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    big, small = load_font(54), load_font(24)
    lines = textwrap.wrap(label.upper(), 14)
    y = (size[1] - 68 * len(lines)) // 2
    for line in lines:
        w = draw.textlength(line, font=big)
        draw.text(((size[0] - w) / 2, y), line, font=big, fill=fg)
        y += 68
    tag = "NEXT GENERATIONS"
    draw.text(((size[0] - draw.textlength(tag, font=small)) / 2, size[1] - 70), tag, font=small, fill=fg)
    buf = BytesIO()
    img.save(buf, "JPEG", quality=82)
    return ContentFile(buf.getvalue())


class Command(BaseCommand):
    help = "Load sample categories, products, variants and placeholder images."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete all products and categories first.")

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(42)
        if options["reset"]:
            Product.objects.all().delete()
            Category.objects.all().delete()

        created = 0
        for t_idx, (top_name, subs) in enumerate(CATALOG.items()):
            top, _ = Category.objects.get_or_create(
                name=top_name, parent=None, defaults={"sort_order": t_idx, "description": TOP_INFO[top_name]})
            brands = BRANDS[top_name]
            for s_idx, (sub_name, items) in enumerate(subs.items()):
                sub, _ = Category.objects.get_or_create(name=sub_name, parent=top, defaults={"sort_order": s_idx})
                for i, (name, price, sale) in enumerate(items):
                    if Product.objects.filter(name=name, category=sub).exists():
                        continue
                    product = Product.objects.create(
                        name=name, category=sub, brand=brands[i % len(brands)], price=price, sale_price=sale,
                        description=(f"{name} from the Next Generations {top_name.lower()} range. {MATERIAL[top_name]} "
                                     "A simple, versatile piece that works with everything you already own."),
                        sales_count=random.randint(5, 300), is_featured=random.random() < 0.25)
                    Product.objects.filter(pk=product.pk).update(
                        created_at=timezone.now() - timedelta(days=random.randint(0, 60)))
                    for n in range(2):
                        img = ProductImage(product=product, alt=name, sort_order=n)
                        img.image.save(f"{product.slug}-{n + 1}.jpg", placeholder_image(name, i + n * 2 + t_idx), save=True)
                    colors = random.sample(COLORS[top_name], k=min(len(COLORS[top_name]), random.choice([2, 3])))
                    for size in SIZES.get(sub_name, [""]):
                        for color in colors:
                            ProductVariant.objects.create(
                                product=product, size=size, color=color,
                                stock=random.choice([0, 3, 5, 8, 12, 20, 25]))
                    created += 1
        Coupon.objects.get_or_create(code="WELCOME10", defaults={"kind": Coupon.PERCENT, "value": 10, "first_order_only": True})
        Coupon.objects.get_or_create(code="SAVE5", defaults={"kind": Coupon.FIXED, "value": 5, "min_subtotal": 30})
        self.stdout.write(self.style.SUCCESS(
            f"Done. {created} products added ({Product.objects.count()} total, {Category.objects.count()} categories)."))
