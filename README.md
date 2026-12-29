# Next Generations - E-Commerce (Django)

## Run locally
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_catalog      # sample categories, 46 products and placeholder images
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000/

## Stack
Django, SQLite, Bootstrap 5 (grid and JS components), Tailwind CSS (prefix `tw-`, preflight off), Bootstrap Icons, Inter font.

## Theme
Black #000000, White #FFFFFF, Charcoal #1A1A1A, Gray #6B6B6B, Light gray #D9D9D9, Off-white #F2F2F2.
All theme tokens live in `static/css/theme.css`.

## Sample data
`python manage.py seed_catalog` is safe to re-run. Use `--reset` to wipe products and categories first.

## Tests
`python manage.py test`

## Accounts
- Customers sign up and log in with their email. Staff accounts made with `createsuperuser` can log in with their username.
- Forgot password: while developing, the reset email is printed in the terminal running `runserver`. Copy the link from there.
- Built-in Django admin: `/django-admin/`.

## Shopping
- Session cart, coupons (`WELCOME10` is 10% off a first order, `SAVE5` is 5 off orders of 30 or more; both are created by `seed_catalog`), wishlist, checkout and order tracking.
- Signed-in customers can submit one review per product; reviews are moderated in `/django-admin/` before appearing on product pages.
- Payment is a test gateway: card `4242 4242 4242 4242` succeeds, `4000 0000 0000 0002` is declined, any future expiry and 3 digit CVC. Card numbers are never stored.
- Standard delivery is free from the `FREE_SHIPPING_THRESHOLD` setting (75). Create more coupons in `/django-admin/`.
- Order status changes go through `Order.set_status()`, which keeps stock, payment status and the tracking history in step.

## Info pages
- About, Contact, FAQ and Terms and Privacy are at `/about/`, `/contact/`, `/faq/` and `/terms/`.
- Edit the store address, phone, email and opening hours in `config/settings.py` (`STORE_*`). They appear on the Contact page and in the footer.
- Contact messages and newsletter subscribers are listed in `/django-admin/`. In development, the notification and welcome emails print in the terminal.
- The About copy, FAQ answers and policies are starter text. Check them and edit them to match the real business before publishing.

## Admin panel (Step 6)
- Open `/dashboard/` (staff only; the "Admin panel" link shows in the account menu for staff). Visitors are sent to the login page, and customers get a 403.
- **Dashboard**: revenue, orders, customers, a 7 day sales chart, orders by status, low stock, best sellers and recent orders.
- **Products**: search, filters (category, visible/hidden/featured, low or out of stock), sorting, pagination, quick show/hide and feature buttons, add and edit with images and size/colour stock rows, delete.
- **Categories**: two level tree with product counts. The four store menu categories (clothing, shoes, watches, accessories) can be edited but not deleted. A category with products or sub-categories can't be deleted.
- **Orders**: status tabs with counts, search, payment and date filters, full order page and status updates. Orders move forward (or are cancelled) through `Order.set_status()`, so stock, payment status and tracking history stay correct. Delivered and cancelled orders are locked.
- **Users**: search and filters, order count and spend per user, account page, deactivate/reactivate. Only superusers can give or remove staff access, and nobody can change their own account or a superuser here.
- `LOW_STOCK_THRESHOLD` in `config/settings.py` (default 5) sets what counts as low stock.
- Coupons, contact messages and newsletter subscribers are still managed in `/django-admin/` (linked from the panel's menu).
- Make a staff login with `python manage.py createsuperuser`, or tick "staff status" on a user in `/django-admin/`.
