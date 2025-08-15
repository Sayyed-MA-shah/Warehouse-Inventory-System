# Inventory Management System (Tkinter + SQLite)

A compact desktop app that covers your requested features:

- **Product & Attributes**: Add products, plus Sizes and Colors. Create per-product variants with their own quantities & prices.
- **Create/Update Inventory**: Restock by units or by boxes (e.g., 12 per box × N boxes). Update prices.
- **Search & Filter**: By Product Name, Rack Number, Size, Color; filter low/out-of-stock.
- **Invoices**: Build a cart from inventory, choose Retail/Wholesale, set customer info, apply tax, save **PDF** (if `reportlab` is installed) or **HTML/TXT** fallback. Stock is deducted on sale.
- **Persistence**: Uses a local `SQLite` database (`inventory.db`) in the app folder.
- **Edit/Delete**: Delete entire products (with variants) from the main view. Re-create as needed.
- **Reports**: Quick Low Stock report (Qty 1–5).

## Requirements

- Python 3.9+ recommended.
- Standard library only, **optional**: `reportlab` for PDF export.

```bash
pip install reportlab  # optional, for PDF invoices
```

## Run

```bash
python app.py
```

The app creates `inventory.db` and an `exports/` folder on first run.

## Notes & Tips

- Add attribute values (“Add / Setup” → Add Sizes/Colors) **before** creating variants.
- Variants are unique per Product+Size+Color. Each variant tracks **Retail** and **Wholesale** price and **Quantity**.
- Restocking:
  - **Units**: enter any integer.
  - **Boxes**: specify **items per box** and **number of boxes**; the app multiplies them.
- Searching: pick specific Size/Color in the left sidebar; use Stock = “Low Stock” or “Out of Stock” for quick triage.
- Invoices:
  - Use the **Invoices** menu to open the invoicing window.
  - Build a cart from the left inventory list; double-click cart rows to edit **Qty**, **Unit Price**, and **Price Type**.
  - Set Tax %; totals update live. On “Generate Invoice”, stock is reduced and files are saved in `exports/`.
  - If `reportlab` isn’t installed, you’ll get HTML and TXT files instead of PDF.
- Deleting a product removes its variants and related stock records (SQLite foreign keys).

## Schema (SQLite)

- `products(id, name, rack_number)`
- `sizes(id, name UNIQUE)`
- `colors(id, name UNIQUE)`
- `product_variants(id, product_id, size_id, color_id, sku UNIQUE, retail_price, wholesale_price, quantity)`
- `stock_movements(id, variant_id, delta, reason, created_at)`
- `invoices(id, date, customer_name, customer_phone, customer_email, tax_rate, subtotal, tax, total)`
- `invoice_items(id, invoice_id, variant_id, quantity, unit_price, line_total, price_type)`

## Printing

After generating an invoice, open the saved PDF/HTML/TXT from the `exports/` folder and print via your OS’s print dialog.

## Extending

- Add more attribute types by introducing new tables (e.g., `attributes`, `attribute_values`, and a `product_variant_attributes` join table).
- Add user roles/auth, barcode scanning, CSV import/export, and richer reports as needed.
