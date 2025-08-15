#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Inventory Management System (Tkinter + SQLite)
- Product & attribute setup (Sizes, Colors)
- Create/Update inventory (variants with quantity and prices)
- Search & filter (name, rack, size, color, stock status)
- Invoice generation (retail/wholesale), stock deduction, PDF/HTML/TXT export
- Basic reports (low stock list)
Notes:
- PDF export uses reportlab if installed. If not, the app will save HTML/TXT invoices.
- This is a compact, single-file app for easy reading/deployment.
"""
import os
import sqlite3
from dataclasses import dataclass
from typing import Optional, List, Tuple
from datetime import datetime
from tkinter import (
    Tk, Toplevel, Frame, Label, Entry, Button, StringVar, IntVar, DoubleVar, END, LEFT, RIGHT, BOTH, X, Y, BOTTOM,
    messagebox, ttk, filedialog, BooleanVar
)

DB_PATH = os.path.join(os.path.dirname(__file__), "inventory.db")
EXPORT_DIR = os.path.join(os.path.dirname(__file__), "exports")
os.makedirs(EXPORT_DIR, exist_ok=True)

# --------------------------- Database Layer ---------------------------
class DB:
    def __init__(self, path: str):
        self.path = path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as con:
            cur = con.cursor()
            cur.executescript(
                """
                PRAGMA foreign_keys = ON;

                CREATE TABLE IF NOT EXISTS products(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    rack_number TEXT
                );

                CREATE TABLE IF NOT EXISTS sizes(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS colors(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS product_variants(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                    size_id INTEGER REFERENCES sizes(id),
                    color_id INTEGER REFERENCES colors(id),
                    sku TEXT UNIQUE,
                    retail_price REAL DEFAULT 0,
                    wholesale_price REAL DEFAULT 0,
                    quantity INTEGER DEFAULT 0,
                    UNIQUE(product_id, size_id, color_id)
                );

                CREATE TABLE IF NOT EXISTS stock_movements(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    variant_id INTEGER NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
                    delta INTEGER NOT NULL,
                    reason TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS invoices(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    customer_name TEXT,
                    customer_phone TEXT,
                    customer_email TEXT,
                    tax_rate REAL DEFAULT 0,
                    subtotal REAL NOT NULL,
                    tax REAL NOT NULL,
                    total REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS invoice_items(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
                    variant_id INTEGER NOT NULL REFERENCES product_variants(id),
                    quantity INTEGER NOT NULL,
                    unit_price REAL NOT NULL,
                    line_total REAL NOT NULL,
                    price_type TEXT CHECK (price_type IN ('retail','wholesale')) NOT NULL
                );
                """
            )

    # ----- Attribute helpers -----
    def add_size(self, name: str) -> int:
        with self._connect() as con:
            cur = con.cursor()
            cur.execute("INSERT OR IGNORE INTO sizes(name) VALUES(?)", (name.strip(),))
            con.commit()
            cur.execute("SELECT id FROM sizes WHERE name=?", (name.strip(),))
            return cur.fetchone()["id"]

    def add_color(self, name: str) -> int:
        with self._connect() as con:
            cur = con.cursor()
            cur.execute("INSERT OR IGNORE INTO colors(name) VALUES(?)", (name.strip(),))
            con.commit()
            cur.execute("SELECT id FROM colors WHERE name=?", (name.strip(),))
            return cur.fetchone()["id"]

    def list_sizes(self) -> List[sqlite3.Row]:
        with self._connect() as con:
            return con.execute("SELECT id, name FROM sizes ORDER BY name").fetchall()

    def list_colors(self) -> List[sqlite3.Row]:
        with self._connect() as con:
            return con.execute("SELECT id, name FROM colors ORDER BY name").fetchall()

    # ----- Products & Variants -----
    def add_product(self, name: str, rack_number: Optional[str]) -> int:
        with self._connect() as con:
            cur = con.cursor()
            cur.execute("INSERT INTO products(name, rack_number) VALUES(?,?)", (name.strip(), rack_number))
            con.commit()
            return cur.lastrowid

    def edit_product(self, product_id: int, name: str, rack_number: Optional[str]):
        with self._connect() as con:
            con.execute("UPDATE products SET name=?, rack_number=? WHERE id=?",
                        (name.strip(), rack_number, product_id))

    def delete_product(self, product_id: int):
        with self._connect() as con:
            con.execute("DELETE FROM products WHERE id=?", (product_id,))

    def add_variant(self, product_id: int, size_id: Optional[int], color_id: Optional[int],
                    retail_price: float, wholesale_price: float, initial_qty: int, sku: Optional[str]=None) -> int:
        with self._connect() as con:
            cur = con.cursor()
            cur.execute("""
                INSERT INTO product_variants(product_id, size_id, color_id, retail_price, wholesale_price, quantity, sku)
                VALUES (?,?,?,?,?,?,?)
            """, (product_id, size_id, color_id, retail_price, wholesale_price, initial_qty, sku))
            vid = cur.lastrowid
            if initial_qty:
                cur.execute("""
                    INSERT INTO stock_movements(variant_id, delta, reason, created_at)
                    VALUES (?,?,?,?)
                """, (vid, initial_qty, "Initial stock", datetime.utcnow().isoformat()))
            con.commit()
            return vid

    def restock(self, variant_id: int, delta: int, reason: str="Restock"):
        if delta == 0: return
        with self._connect() as con:
            cur = con.cursor()
            cur.execute("UPDATE product_variants SET quantity = quantity + ? WHERE id=?", (delta, variant_id))
            cur.execute("""INSERT INTO stock_movements(variant_id, delta, reason, created_at)
                           VALUES (?,?,?,?)""", (variant_id, delta, reason, datetime.utcnow().isoformat()))
            con.commit()

    def adjust_price(self, variant_id: int, retail: Optional[float], wholesale: Optional[float]):
        with self._connect() as con:
            row = con.execute("SELECT retail_price, wholesale_price FROM product_variants WHERE id=?", (variant_id,)).fetchone()
            retail = row["retail_price"] if retail is None else retail
            wholesale = row["wholesale_price"] if wholesale is None else wholesale
            con.execute("UPDATE product_variants SET retail_price=?, wholesale_price=? WHERE id=?",
                        (retail, wholesale, variant_id))

    def reduce_stock(self, variant_id: int, qty: int, reason: str="Sale"):
        if qty == 0: return
        with self._connect() as con:
            cur = con.cursor()
            # check
            onhand = cur.execute("SELECT quantity FROM product_variants WHERE id=?", (variant_id,)).fetchone()["quantity"]
            if onhand < qty:
                raise ValueError("Not enough stock")
            cur.execute("UPDATE product_variants SET quantity = quantity - ? WHERE id=?", (qty, variant_id))
            cur.execute("""INSERT INTO stock_movements(variant_id, delta, reason, created_at)
                           VALUES (?,?,?,?)""", (variant_id, -qty, reason, datetime.utcnow().isoformat()))
            con.commit()

    def list_products(self, name_like: str="", rack: str="", size_id: Optional[int]=None, color_id: Optional[int]=None,
                      stock_filter: Optional[str]=None) -> List[sqlite3.Row]:
        # stock_filter in {'low','out'} else None
        q = """
            SELECT p.id as product_id, p.name as product_name, p.rack_number,
                   v.id as variant_id, v.quantity, v.retail_price, v.wholesale_price,
                   s.name as size, c.name as color
            FROM products p
            LEFT JOIN product_variants v ON v.product_id = p.id
            LEFT JOIN sizes s ON v.size_id = s.id
            LEFT JOIN colors c ON v.color_id = c.id
            WHERE 1=1
        """
        args = []
        if name_like:
            q += " AND p.name LIKE ?"
            args.append(f"%{name_like}%")
        if rack:
            q += " AND (p.rack_number LIKE ?)"
            args.append(f"%{rack}%")
        if size_id:
            q += " AND v.size_id = ?"
            args.append(size_id)
        if color_id:
            q += " AND v.color_id = ?"
            args.append(color_id)
        if stock_filter == "low":
            q += " AND v.quantity BETWEEN 1 AND 5"
        elif stock_filter == "out":
            q += " AND (v.quantity IS NULL OR v.quantity <= 0)"
        q += " ORDER BY p.name, s.name, c.name"
        with self._connect() as con:
            return con.execute(q, args).fetchall()

    def get_variant(self, variant_id: int):
        with self._connect() as con:
            return con.execute("""
                SELECT v.*, p.name as product_name, s.name as size, c.name as color
                FROM product_variants v
                JOIN products p ON v.product_id=p.id
                LEFT JOIN sizes s ON v.size_id=s.id
                LEFT JOIN colors c ON v.color_id=c.id
                WHERE v.id=?
            """, (variant_id,)).fetchone()

    # ----- Invoicing -----
    def create_invoice(self, customer_name: str, customer_phone: str, customer_email: str,
                       tax_rate: float, items: List[Tuple[int,int,str,float]]) -> int:
        """
        items: list of (variant_id, quantity, price_type['retail'|'wholesale'], unit_price)
        Deducts stock, records invoice + items.
        """
        with self._connect() as con:
            cur = con.cursor()
            # verify stock
            for variant_id, qty, _, _ in items:
                onhand = cur.execute("SELECT quantity FROM product_variants WHERE id=?", (variant_id,)).fetchone()["quantity"]
                if onhand < qty:
                    raise ValueError(f"Not enough stock for variant {variant_id} (have {onhand}, need {qty})")
            # compute totals
            subtotal = sum(qty * unit for (_, qty, _, unit) in items)
            tax = round(subtotal * (tax_rate/100.0), 2)
            total = round(subtotal + tax, 2)
            # insert invoice
            cur.execute("""
                INSERT INTO invoices(date, customer_name, customer_phone, customer_email, tax_rate, subtotal, tax, total)
                VALUES (?,?,?,?,?,?,?,?)
            """, (datetime.utcnow().isoformat(), customer_name, customer_phone, customer_email, tax_rate, subtotal, tax, total))
            inv_id = cur.lastrowid
            # items + stock deduction
            for variant_id, qty, price_type, unit in items:
                cur.execute("""
                    INSERT INTO invoice_items(invoice_id, variant_id, quantity, unit_price, line_total, price_type)
                    VALUES (?,?,?,?,?,?)
                """, (inv_id, variant_id, qty, unit, qty*unit, price_type))
                # reduce stock
                cur.execute("UPDATE product_variants SET quantity = quantity - ? WHERE id=?", (qty, variant_id))
                cur.execute("""INSERT INTO stock_movements(variant_id, delta, reason, created_at)
                               VALUES (?,?,?,?)""", (variant_id, -qty, f"Sale (Invoice {inv_id})", datetime.utcnow().isoformat()))
            con.commit()
            return inv_id

    def invoice_details(self, invoice_id: int):
        with self._connect() as con:
            inv = con.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
            items = con.execute("""
                SELECT ii.*, p.name as product_name, s.name as size, c.name as color, v.sku
                FROM invoice_items ii
                JOIN product_variants v ON ii.variant_id = v.id
                JOIN products p ON v.product_id = p.id
                LEFT JOIN sizes s ON v.size_id = s.id
                LEFT JOIN colors c ON v.color_id = c.id
                WHERE ii.invoice_id=?
            """, (invoice_id,)).fetchall()
            return inv, items

# --------------------------- Utilities ---------------------------
def try_pdf_invoice(path: str, inv, items) -> bool:
    """
    Try to generate PDF using reportlab if available.
    Returns True on success, False otherwise.
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.units import mm
    except Exception:
        return False

    c = canvas.Canvas(path, pagesize=A4)
    width, height = A4
    y = height - 30*mm
    c.setFont("Helvetica-Bold", 16)
    c.drawString(25*mm, y, "Invoice")
    y -= 10*mm

    c.setFont("Helvetica", 10)
    c.drawString(25*mm, y, f"Invoice ID: {inv['id']}")
    y -= 5*mm
    c.drawString(25*mm, y, f"Date (UTC): {inv['date']}")
    y -= 5*mm
    c.drawString(25*mm, y, f"Customer: {inv['customer_name'] or ''} | Phone: {inv['customer_phone'] or ''} | Email: {inv['customer_email'] or ''}")
    y -= 10*mm

    # Table header
    c.setFont("Helvetica-Bold", 10)
    c.drawString(25*mm, y, "Product")
    c.drawString(90*mm, y, "Size")
    c.drawString(110*mm, y, "Color")
    c.drawRightString(140*mm, y, "Qty")
    c.drawRightString(170*mm, y, "Unit")
    c.drawRightString(190*mm, y, "Line")
    y -= 5*mm
    c.line(25*mm, y, 190*mm, y)
    y -= 5*mm

    c.setFont("Helvetica", 10)
    for it in items:
        if y < 30*mm:
            c.showPage()
            y = height - 30*mm
        prod = it['product_name']
        size = it['size'] or '-'
        color = it['color'] or '-'
        qty = it['quantity']
        unit = it['unit_price']
        line = it['line_total']
        c.drawString(25*mm, y, prod)
        c.drawString(90*mm, y, size)
        c.drawString(110*mm, y, color)
        c.drawRightString(140*mm, y, str(qty))
        c.drawRightString(170*mm, y, f"{unit:.2f}")
        c.drawRightString(190*mm, y, f"{line:.2f}")
        y -= 6*mm

    y -= 8*mm
    c.line(120*mm, y, 190*mm, y)
    y -= 6*mm
    c.drawRightString(170*mm, y, "Subtotal:")
    c.drawRightString(190*mm, y, f"{inv['subtotal']:.2f}")
    y -= 6*mm
    c.drawRightString(170*mm, y, f"Tax ({inv['tax_rate']:.2f}%):")
    c.drawRightString(190*mm, y, f"{inv['tax']:.2f}")
    y -= 6*mm
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(170*mm, y, "Total:")
    c.drawRightString(190*mm, y, f"{inv['total']:.2f}")

    c.showPage()
    c.save()
    return True

def write_html_invoice(path: str, inv, items):
    rows = ""
    for it in items:
        rows += f"<tr><td>{it['product_name']}</td><td>{it['size'] or '-'}</td><td>{it['color'] or '-'}</td>" \
                f"<td style='text-align:right'>{it['quantity']}</td>" \
                f"<td style='text-align:right'>{it['unit_price']:.2f}</td>" \
                f"<td style='text-align:right'>{it['line_total']:.2f}</td></tr>"
    html = f"""
    <html>
    <head>
        <meta charset="utf-8">
        <title>Invoice {inv['id']}</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 20px; }}
            table {{ width: 100%; border-collapse: collapse; }}
            th, td {{ border: 1px solid #ddd; padding: 8px; }}
            th {{ background: #f2f2f2; }}
            tfoot td {{ font-weight: bold; }}
        </style>
    </head>
    <body>
        <h2>Invoice</h2>
        <p><b>ID:</b> {inv['id']}<br>
           <b>Date (UTC):</b> {inv['date']}<br>
           <b>Customer:</b> {inv['customer_name'] or ''} |
           <b>Phone:</b> {inv['customer_phone'] or ''} |
           <b>Email:</b> {inv['customer_email'] or ''}</p>
        <table>
            <thead>
                <tr><th>Product</th><th>Size</th><th>Color</th><th>Qty</th><th>Unit</th><th>Line</th></tr>
            </thead>
            <tbody>
                {rows}
            </tbody>
            <tfoot>
                <tr><td colspan="5" style="text-align:right">Subtotal</td><td style="text-align:right">{inv['subtotal']:.2f}</td></tr>
                <tr><td colspan="5" style="text-align:right">Tax ({inv['tax_rate']:.2f}%)</td><td style="text-align:right">{inv['tax']:.2f}</td></tr>
                <tr><td colspan="5" style="text-align:right">Total</td><td style="text-align:right">{inv['total']:.2f}</td></tr>
            </tfoot>
        </table>
    </body>
    </html>
    """
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)

def write_txt_invoice(path: str, inv, items):
    lines = []
    lines.append(f"Invoice ID: {inv['id']}  Date (UTC): {inv['date']}")
    lines.append(f"Customer: {inv['customer_name'] or ''} | Phone: {inv['customer_phone'] or ''} | Email: {inv['customer_email'] or ''}")
    lines.append("-"*72)
    lines.append(f"{'Product':30} {'Size':6} {'Color':8} {'Qty':>5} {'Unit':>10} {'Line':>10}")
    for it in items:
        lines.append(f"{(it['product_name'] or '')[:30]:30} {(it['size'] or '-')[:6]:6} {(it['color'] or '-')[:8]:8} "
                     f"{it['quantity']:>5} {it['unit_price']:>10.2f} {it['line_total']:>10.2f}")
    lines.append("-"*72)
    lines.append(f"{'Subtotal':>60} {inv['subtotal']:>10.2f}")
    lines.append(f"Tax ({inv['tax_rate']:.2f}%)".rjust(60) + f" {inv['tax']:>10.2f}")
    lines.append(f"{'Total':>60} {inv['total']:>10.2f}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

# --------------------------- GUI ---------------------------
class App(Tk):
    def __init__(self):
        super().__init__()
        self.title("Inventory Management System")
        self.geometry("1100x680")
        self.db = DB(DB_PATH)
        self._build_ui()

    def _build_ui(self):
        # Menu
        menubar = ttk.Menu(self)
        self.config(menu=menubar)

        m_add = ttk.Menu(menubar, tearoff=0)
        m_add.add_command(label="Add Product", command=self.open_add_product)
        m_add.add_command(label="Add Sizes", command=lambda: self.open_add_attr('size'))
        m_add.add_command(label="Add Colors", command=lambda: self.open_add_attr('color'))
        menubar.add_cascade(label="Add / Setup", menu=m_add)

        menubar.add_command(label="Update Inventory", command=self.open_update_inventory)
        menubar.add_command(label="Search", command=self.open_search)
        menubar.add_command(label="Invoices", command=self.open_invoice)
        menubar.add_command(label="Reports", command=self.open_reports)

        # Main split: left (search/list) and right (details/actions)
        main = Frame(self)
        main.pack(fill=BOTH, expand=True)

        left = Frame(main, bd=2, relief='groove')
        left.pack(side=LEFT, fill=Y)
        right = Frame(main, bd=2, relief='groove')
        right.pack(side=RIGHT, fill=BOTH, expand=True)

        # Left: search & filter
        Label(left, text="Search / Filter", font=("Arial", 12, "bold")).pack(padx=8, pady=8)
        self.s_name = StringVar(); self.s_rack = StringVar()
        self.s_size = StringVar(); self.s_color = StringVar()
        self.s_stock = StringVar()

        for lbl, var in [("Product Name", self.s_name), ("Rack Number", self.s_rack)]:
            fr = Frame(left); fr.pack(fill=X, padx=8, pady=3)
            Label(fr, text=lbl, width=12, anchor='w').pack(side=LEFT)
            Entry(fr, textvariable=var, width=18).pack(side=LEFT)

        # size / color dropdowns
        fr = Frame(left); fr.pack(fill=X, padx=8, pady=3)
        Label(fr, text="Size", width=12, anchor='w').pack(side=LEFT)
        self.cb_size = ttk.Combobox(fr, textvariable=self.s_size, width=16, values=[s["name"] for s in self.db.list_sizes()])
        self.cb_size.pack(side=LEFT)

        fr = Frame(left); fr.pack(fill=X, padx=8, pady=3)
        Label(fr, text="Color", width=12, anchor='w').pack(side=LEFT)
        self.cb_color = ttk.Combobox(fr, textvariable=self.s_color, width=16, values=[c["name"] for c in self.db.list_colors()])
        self.cb_color.pack(side=LEFT)

        fr = Frame(left); fr.pack(fill=X, padx=8, pady=3)
        Label(fr, text="Stock", width=12, anchor='w').pack(side=LEFT)
        self.cb_stock = ttk.Combobox(fr, textvariable=self.s_stock, width=16, values=["", "Low Stock", "Out of Stock"])
        self.cb_stock.pack(side=LEFT)

        Button(left, text="Search", command=self.refresh_list).pack(padx=8, pady=8, fill=X)

        # Product list
        self.tree = ttk.Treeview(left, columns=("product","rack","size","color","qty","retail","wholesale","vid"), show="headings", height=20)
        for i, (col, w) in enumerate([("Product",160),("Rack",70),("Size",70),("Color",80),("Qty",50),("Retail",70),("Wholesale",80)]):
            self.tree.heading(i, text=col)
            self.tree.column(i, width=w, anchor='w' if i not in (4,5,6) else 'e')
        self.tree["displaycolumns"] = (0,1,2,3,4,5,6)
        self.tree.pack(padx=8, pady=8, fill=BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

        # Right: details & quick actions
        self.detail = StringVar()
        Label(right, text="Details", font=("Arial", 12, "bold")).pack(anchor='w', padx=8, pady=8)
        self.lbl_detail = Label(right, textvariable=self.detail, justify='left')
        self.lbl_detail.pack(anchor='w', padx=8)

        fr = Frame(right); fr.pack(anchor='w', padx=8, pady=8)
        Button(fr, text="Restock (units)", command=self.restock_units).pack(side=LEFT, padx=4)
        Button(fr, text="Restock by Box", command=self.restock_box).pack(side=LEFT, padx=4)
        Button(fr, text="Update Prices", command=self.update_prices).pack(side=LEFT, padx=4)
        Button(fr, text="Add Variant", command=self.open_add_variant).pack(side=LEFT, padx=4)
        Button(fr, text="Delete Product", command=self.delete_selected_product).pack(side=LEFT, padx=4)

        self.status = StringVar(value="Ready")
        Label(self, textvariable=self.status, anchor='w', bd=1, relief='sunken').pack(side=BOTTOM, fill=X)

        self.refresh_list()

    # ------ Event handlers ------
    def on_tree_select(self, event=None):
        sel = self.get_selected_variant()
        if not sel:
            self.detail.set("")
            return
        row = self.db.get_variant(sel)
        self.detail.set(f"Product: {row['product_name']}\nSize: {row['size'] or '-'}  Color: {row['color'] or '-'}\n"
                        f"Qty: {row['quantity']}  Retail: {row['retail_price']:.2f}  Wholesale: {row['wholesale_price']:.2f}\n"
                        f"SKU: {row['sku'] or ''}")

    def get_selected_variant(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            return None
        item = self.tree.item(sel[0])
        return int(item["values"][-1])

    def get_selected_product_id(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel: return None
        item = self.tree.item(sel[0])
        # We included product_id not in columns; fetch via variant
        vid = int(item["values"][-1])
        row = self.db.get_variant(vid)
        return row["product_id"] if row else None

    # ------ Search/Refresh ------
    def refresh_list(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        name = self.s_name.get().strip()
        rack = self.s_rack.get().strip()
        size_name = self.s_size.get().strip()
        color_name = self.s_color.get().strip()
        sf = self.s_stock.get().strip().lower()
        stock_filter = "low" if sf == "low stock" else ("out" if sf == "out of stock" else None)

        size_id = None
        color_id = None
        for s in self.db.list_sizes():
            if s["name"] == size_name:
                size_id = s["id"]; break
        for c in self.db.list_colors():
            if c["name"] == color_name:
                color_id = c["id"]; break
        rows = self.db.list_products(name_like=name, rack=rack, size_id=size_id, color_id=color_id, stock_filter=stock_filter)
        for r in rows:
            self.tree.insert("", END, values=(r["product_name"], r["rack_number"] or "", r["size"] or "", r["color"] or "",
                                              r["quantity"] if r["quantity"] is not None else "", f"{r['retail_price']:.2f}" if r["retail_price"] is not None else "",
                                              f"{r['wholesale_price']:.2f}" if r["wholesale_price"] is not None else "", r["variant_id"]))
        self.status.set(f"Loaded {len(rows)} rows")

    # ------ Windows ------
    def open_add_product(self):
        w = Toplevel(self); w.title("Add Product")
        name = StringVar(); rack = StringVar()
        Frame(w); Label(w, text="Product Name").pack(); Entry(w, textvariable=name).pack(fill=X, padx=8)
        Label(w, text="Rack Number").pack(); Entry(w, textvariable=rack).pack(fill=X, padx=8)
        def go():
            if not name.get().strip():
                messagebox.showerror("Error", "Name required"); return
            pid = self.db.add_product(name.get(), rack.get())
            messagebox.showinfo("Added", f"Product #{pid} added")
            w.destroy(); self.refresh_list()
        Button(w, text="Add", command=go).pack(pady=8)

    def open_add_attr(self, kind: str):
        w = Toplevel(self); w.title(f"Add {kind.capitalize()}")
        val = StringVar()
        Label(w, text=f"{kind.capitalize()} Name").pack()
        Entry(w, textvariable=val).pack(fill=X, padx=8)
        def go():
            if not val.get().strip():
                messagebox.showerror("Error", "Value required"); return
            if kind == 'size': self.db.add_size(val.get())
            else: self.db.add_color(val.get())
            messagebox.showinfo("Added", f"{kind.capitalize()} added")
            # refresh comboboxes
            self.cb_size["values"] = [s["name"] for s in self.db.list_sizes()]
            self.cb_color["values"] = [c["name"] for c in self.db.list_colors()]
            w.destroy()
        Button(w, text="Add", command=go).pack(pady=8)

    def open_add_variant(self):
        pid = self.get_selected_product_id()
        if not pid:
            messagebox.showerror("Error", "Select a product row first"); return
        w = Toplevel(self); w.title("Add Variant")

        sizes = [("None", None)] + [(s["name"], s["id"]) for s in self.db.list_sizes()]
        colors = [("None", None)] + [(c["name"], c["id"]) for c in self.db.list_colors()]

        sz = StringVar(value=sizes[0][0]); cl = StringVar(value=colors[0][0])
        rp = DoubleVar(value=0.0); wp = DoubleVar(value=0.0); qty = IntVar(value=0); sku = StringVar()

        def picker(frame, label, options, var):
            fr = Frame(frame); fr.pack(fill=X, padx=8, pady=3)
            Label(fr, text=label, width=14, anchor='w').pack(side=LEFT)
            cb = ttk.Combobox(fr, textvariable=var, values=[o[0] for o in options], state="readonly"); cb.pack(side=LEFT, fill=X, expand=True)
            return cb

        picker(w, "Size", sizes, sz); picker(w, "Color", colors, cl)
        for lbl, var in [("Retail Price", rp), ("Wholesale Price", wp), ("Initial Qty", qty), ("SKU (optional)", sku)]:
            fr = Frame(w); fr.pack(fill=X, padx=8, pady=3)
            Label(fr, text=lbl, width=14, anchor='w').pack(side=LEFT)
            Entry(fr, textvariable=var).pack(side=LEFT, fill=X, expand=True)

        def go():
            def id_from_choice(var, options):
                name = var.get()
                for n, i in options:
                    if n == name: return i
                return None
            size_id = id_from_choice(sz, sizes)
            color_id = id_from_choice(cl, colors)
            try:
                vid = self.db.add_variant(pid, size_id, color_id, rp.get(), wp.get(), qty.get(), sku.get().strip() or None)
            except sqlite3.IntegrityError:
                messagebox.showerror("Error", "Variant already exists for this Size/Color"); return
            messagebox.showinfo("Added", f"Variant #{vid} added")
            w.destroy(); self.refresh_list()

        Button(w, text="Add Variant", command=go).pack(pady=8)

    def delete_selected_product(self):
        pid = self.get_selected_product_id()
        if not pid:
            messagebox.showerror("Error", "Select a product row first"); return
        if not messagebox.askyesno("Confirm", "Delete the entire product and its variants?"):
            return
        self.db.delete_product(pid)
        self.refresh_list()

    def restock_units(self):
        vid = self.get_selected_variant()
        if not vid:
            messagebox.showerror("Error", "Select a variant row"); return
        w = Toplevel(self); w.title("Restock Units")
        qty = IntVar(value=1)
        fr = Frame(w); fr.pack(padx=8, pady=8)
        Label(fr, text="Units to add").pack(side=LEFT)
        Entry(fr, textvariable=qty, width=10).pack(side=LEFT, padx=6)
        def go():
            self.db.restock(vid, qty.get(), "Restock (units)")
            w.destroy(); self.refresh_list()
        Button(w, text="Apply", command=go).pack(pady=6)

    def restock_box(self):
        vid = self.get_selected_variant()
        if not vid:
            messagebox.showerror("Error", "Select a variant row"); return
        w = Toplevel(self); w.title("Restock by Box")
        per_box = IntVar(value=12); boxes = IntVar(value=1)
        fr1 = Frame(w); fr1.pack(padx=8, pady=4)
        Label(fr1, text="Items per box").pack(side=LEFT); Entry(fr1, textvariable=per_box, width=10).pack(side=LEFT, padx=6)
        fr2 = Frame(w); fr2.pack(padx=8, pady=4)
        Label(fr2, text="Number of boxes").pack(side=LEFT); Entry(fr2, textvariable=boxes, width=10).pack(side=LEFT, padx=6)
        def go():
            delta = per_box.get() * boxes.get()
            self.db.restock(vid, delta, f"Restock (box {per_box.get()} x {boxes.get()})")
            w.destroy(); self.refresh_list()
        Button(w, text="Apply", command=go).pack(pady=6)

    def update_prices(self):
        vid = self.get_selected_variant()
        if not vid:
            messagebox.showerror("Error", "Select a variant row"); return
        row = self.db.get_variant(vid)
        w = Toplevel(self); w.title("Update Prices")
        rp = DoubleVar(value=row["retail_price"]); wp = DoubleVar(value=row["wholesale_price"])
        for lbl, var in [("Retail Price", rp), ("Wholesale Price", wp)]:
            fr = Frame(w); fr.pack(fill=X, padx=8, pady=3)
            Label(fr, text=lbl, width=14, anchor='w').pack(side=LEFT)
            Entry(fr, textvariable=var).pack(side=LEFT, fill=X, expand=True)
        def go():
            self.db.adjust_price(vid, rp.get(), wp.get()); w.destroy(); self.refresh_list()
        Button(w, text="Save", command=go).pack(pady=6)

    def open_update_inventory(self):
        messagebox.showinfo("Hint", "Select a row on the left, then use the buttons on the right to restock or change prices.")

    def open_search(self):
        self.lift()

    # ------ Invoices ------
    def open_invoice(self):
        w = Toplevel(self); w.title("Create Invoice"); w.geometry("900x600")
        # top filters
        top = Frame(w); top.pack(fill=X)
        nf = StringVar(); rf = StringVar(); sf = StringVar(); cf = StringVar()
        for (lbl, var) in [("Name", nf), ("Rack", rf)]:
            fr = Frame(top); fr.pack(side=LEFT, padx=6, pady=6)
            Label(fr, text=lbl).pack(side=LEFT); Entry(fr, textvariable=var, width=18).pack(side=LEFT)
        sizes = [""] + [s["name"] for s in self.db.list_sizes()]
        colors = [""] + [c["name"] for c in self.db.list_colors()]
        fr = Frame(top); fr.pack(side=LEFT, padx=6, pady=6)
        Label(fr, text="Size").pack(side=LEFT); cb_s = ttk.Combobox(fr, textvariable=sf, values=sizes, width=10); cb_s.pack(side=LEFT)
        fr = Frame(top); fr.pack(side=LEFT, padx=6, pady=6)
        Label(fr, text="Color").pack(side=LEFT); cb_c = ttk.Combobox(fr, textvariable=cf, values=colors, width=10); cb_c.pack(side=LEFT)
        def refresh_pool():
            # build filters and load pool
            name = nf.get().strip(); rack = rf.get().strip()
            size_id = next((s["id"] for s in self.db.list_sizes() if s["name"]==sf.get().strip()), None) if sf.get().strip() else None
            color_id = next((c["id"] for c in self.db.list_colors() if c["name"]==cf.get().strip()), None) if cf.get().strip() else None
            rows = self.db.list_products(name_like=name, rack=rack, size_id=size_id, color_id=color_id, stock_filter=None)
            for i in pool.get_children(): pool.delete(i)
            for r in rows:
                pool.insert("", END, values=(r["product_name"], r["size"] or "", r["color"] or "",
                                             r["quantity"] or 0, f"{r['retail_price']:.2f}", f"{r['wholesale_price']:.2f}", r["variant_id"]))
        Button(top, text="Search", command=refresh_pool).pack(side=LEFT, padx=8)

        # pool (inventory) and cart
        mid = Frame(w); mid.pack(fill=BOTH, expand=True)
        left = Frame(mid); left.pack(side=LEFT, fill=BOTH, expand=True, padx=6, pady=6)
        right = Frame(mid); right.pack(side=RIGHT, fill=BOTH, expand=True, padx=6, pady=6)

        Label(left, text="Inventory").pack(anchor='w')
        pool = ttk.Treeview(left, columns=("product","size","color","qty","retail","wholesale","vid"), show="headings", height=12)
        for i, (col, w_) in enumerate([("Product",180),("Size",80),("Color",100),("Qty",60),("Retail",80),("Wholesale",90)]):
            pool.heading(i, text=col); pool.column(i, width=w_, anchor='w' if i not in (3,4,5) else 'e')
        pool["displaycolumns"] = (0,1,2,3,4,5)
        pool.pack(fill=BOTH, expand=True)

        # cart
        Label(right, text="Invoice Items (double-click to edit qty/price type)").pack(anchor='w')
        cart = ttk.Treeview(right, columns=("product","size","color","qty","price_type","unit","line","vid"), show="headings", height=12)
        for i, (col, w_) in enumerate([("Product",180),("Size",80),("Color",100),("Qty",60),("Price Type",90),("Unit",80),("Line",90)]):
            cart.heading(i, text=col); cart.column(i, width=w_, anchor='w' if i not in (3,5,6) else 'e')
        cart["displaycolumns"] = (0,1,2,3,4,5,6)
        cart.pack(fill=BOTH, expand=True)

        def add_to_cart():
            sel = pool.selection()
            if not sel: return
            item = pool.item(sel[0])["values"]
            product, size, color, qty_onhand, retail, wholesale, vid = item[0], item[1], item[2], int(item[3]), float(item[4]), float(item[5]), int(item[6])
            if qty_onhand <= 0:
                messagebox.showerror("No stock", "This item is out of stock."); return
            # default 1 unit at retail
            unit = retail
            cart.insert("", END, values=(product, size, color, 1, "retail", f"{unit:.2f}", f"{1*unit:.2f}", vid))
            update_totals()

        Button(left, text="Add →", command=add_to_cart).pack(pady=4)

        def edit_cart_item(event=None):
            sel = cart.selection()
            if not sel: return
            item = cart.item(sel[0])["values"]
            qty = IntVar(value=int(item[3]))
            ptype = StringVar(value=item[4])
            unit = DoubleVar(value=float(item[5]))
            w2 = Toplevel(w); w2.title("Edit Item")
            for (lbl, var) in [("Quantity", qty), ("Unit Price", unit)]:
                fr = Frame(w2); fr.pack(fill=X, padx=8, pady=4)
                Label(fr, text=lbl, width=12, anchor='w').pack(side=LEFT)
                Entry(fr, textvariable=var).pack(side=LEFT)
            fr = Frame(w2); fr.pack(fill=X, padx=8, pady=4)
            Label(fr, text="Price Type", width=12, anchor='w').pack(side=LEFT)
            cb = ttk.Combobox(fr, textvariable=ptype, values=["retail","wholesale"], state="readonly", width=12); cb.pack(side=LEFT)
            def apply_edit():
                # check stock
                vid = int(item[7])
                onhand = self.db.get_variant(vid)["quantity"]
                if qty.get() > onhand:
                    messagebox.showerror("Stock", f"Only {onhand} available"); return
                line = qty.get() * unit.get()
                cart.item(sel[0], values=(item[0], item[1], item[2], qty.get(), ptype.get(), f"{unit.get():.2f}", f"{line:.2f}", vid))
                update_totals()
                w2.destroy()
            Button(w2, text="Apply", command=apply_edit).pack(pady=6)
        cart.bind("<Double-1>", edit_cart_item)

        # customer/totals
        bottom = Frame(w); bottom.pack(fill=X, padx=6, pady=6)
        cname = StringVar(); cphone = StringVar(); cemail = StringVar(); tax_rate = DoubleVar(value=0.0)
        for (lbl, var, w_) in [("Customer", cname, 22), ("Phone", cphone, 16), ("Email", cemail, 22), ("Tax %", tax_rate, 6)]:
            fr = Frame(bottom); fr.pack(side=LEFT, padx=6)
            Label(fr, text=lbl).pack(side=LEFT); Entry(fr, textvariable=var, width=w_).pack(side=LEFT)

        subtotal_v = DoubleVar(value=0.0); tax_v = DoubleVar(value=0.0); total_v = DoubleVar(value=0.0)
        def update_totals(*_):
            subtotal = 0.0
            for iid in cart.get_children():
                subtotal += float(cart.item(iid)["values"][6])
            subtotal_v.set(round(subtotal, 2))
            tax_v.set(round(subtotal * (tax_rate.get()/100.0), 2))
            total_v.set(round(subtotal_v.get() + tax_v.get(), 2))
        tax_rate.trace_add("write", update_totals)

        frt = Frame(w); frt.pack(fill=X, padx=6, pady=4)
        Label(frt, textvariable=subtotal_v).pack(side=RIGHT)
        Label(frt, text="Subtotal: ").pack(side=RIGHT)
        Label(frt, textvariable=tax_v).pack(side=RIGHT, padx=(20,0))
        Label(frt, text="Tax: ").pack(side=RIGHT)
        Label(frt, textvariable=total_v).pack(side=RIGHT, padx=(20,0))
        Label(frt, text="Total: ").pack(side=RIGHT)

        def finalize_invoice():
            if not cart.get_children():
                messagebox.showerror("Empty", "No items in invoice"); return
            items = []
            for iid in cart.get_children():
                v = cart.item(iid)["values"]
                vid = int(v[7]); qty = int(v[3]); ptype = v[4]; unit = float(v[5])
                items.append((vid, qty, ptype, unit))
            try:
                inv_id = self.db.create_invoice(cname.get().strip(), cphone.get().strip(), cemail.get().strip(),
                                                float(tax_rate.get()), items)
            except ValueError as e:
                messagebox.showerror("Stock", str(e)); return
            inv, its = self.db.invoice_details(inv_id)
            # Export
            base = os.path.join(EXPORT_DIR, f"invoice_{inv_id}")
            pdf_path = base + ".pdf"
            ok_pdf = try_pdf_invoice(pdf_path, inv, its)
            if not ok_pdf:
                html_path = base + ".html"
                txt_path = base + ".txt"
                write_html_invoice(html_path, inv, its)
                write_txt_invoice(txt_path, inv, its)
                messagebox.showinfo("Saved", f"Saved invoice #{inv_id} to:\n{html_path}\n{txt_path}\n(Install 'reportlab' for PDF export)")
            else:
                messagebox.showinfo("Saved", f"Saved PDF invoice to:\n{pdf_path}")
            w.destroy()
            self.refresh_list()

        Button(w, text="Generate Invoice", command=finalize_invoice).pack(pady=8)

        refresh_pool()

    # ------ Reports ------
    def open_reports(self):
        w = Toplevel(self); w.title("Reports – Low Stock")
        rows = self.db.list_products()
        low = [r for r in rows if r["quantity"] is not None and 1 <= r["quantity"] <= 5]
        tree = ttk.Treeview(w, columns=("product","size","color","qty","rack"), show="headings", height=16)
        for i, (col, w_) in enumerate([("Product",220),("Size",80),("Color",100),("Qty",60),("Rack",80)]):
            tree.heading(i, text=col); tree.column(i, width=w_, anchor='w' if i not in (3,) else 'e')
        tree.pack(fill=BOTH, expand=True)
        for r in low:
            tree.insert("", END, values=(r["product_name"], r["size"] or "", r["color"] or "", r["quantity"], r["rack_number"] or ""))

if __name__ == "__main__":
    App().mainloop()
