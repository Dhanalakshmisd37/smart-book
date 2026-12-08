import streamlit as st
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError, PyMongoError
from datetime import datetime, timedelta
import csv
import io
import re
from bson.objectid import ObjectId

st.set_page_config(page_title="Smart Bookstore Inventory", page_icon="📚", layout="wide")

st.title("📚 Smart Bookstore Inventory Management System")
st.caption("Manage books, track stock, search inventory, and record sales using MongoDB.")

# ---------- MongoDB connection ----------
st.sidebar.header("🔌 MongoDB Connection")
st.sidebar.write("Paste your MongoDB Atlas connection string below.")
mongo_uri = st.sidebar.text_input(
    "MongoDB connection string",
    type="password",
    placeholder="mongodb+srv://username:password@cluster...."
)
database_name = st.sidebar.text_input("Database name", value="bookstore_db")

@st.cache_resource(show_spinner=False)
def get_client(uri):
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    return client

if not mongo_uri:
    st.info("👈 Paste your MongoDB connection string in the left sidebar to start.")
    st.markdown(
        """
        **Where do I get the connection string?**
        1. Open MongoDB Atlas.
        2. Open your cluster and click **Connect**.
        3. Choose **Drivers**.
        4. Copy the connection string and replace `<password>` with your database user's password.
        5. Paste it in the sidebar. Do not share it with anyone.
        """
    )
    st.stop()

try:
    client = get_client(mongo_uri)
    db = client[database_name]
    books = db["books"]
    sales = db["sales"]
    customers = db["customers"]
    suppliers = db["suppliers"]
    purchase_orders = db["purchase_orders"]
    reviews = db["reviews"]
    st.sidebar.success("MongoDB connected")
except (ConnectionFailure, ServerSelectionTimeoutError, PyMongoError) as error:
    st.error("Could not connect to MongoDB. Check your connection string, password, network access, and Atlas database user.")
    with st.expander("Technical error details"):
        st.code(str(error))
    st.stop()

# ---------- Helpers ----------
def money(value):
    return f"₹{float(value):,.2f}"

def get_all_books():
    return list(books.find().sort("title", 1))

def safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

# ---------- Navigation ----------
page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "Add Book", "View / Search Books", "Update / Delete Book", "Record Sale", "Sales History", "Restock Management", "Reports & Export", "Customer Management", "Supplier Management", "Purchase Orders", "Book Reviews"]
)

all_books = get_all_books()
total_titles = len(all_books)
total_stock = sum(safe_int(book.get("quantity")) for book in all_books)
inventory_value = sum(
    safe_int(book.get("quantity")) * float(book.get("price", 0) or 0)
    for book in all_books
)
low_stock_count = sum(1 for book in all_books if safe_int(book.get("quantity")) <= 5)

if page == "Dashboard":
    st.subheader("Dashboard")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Book titles", total_titles)
    c2.metric("Total copies", total_stock)
    c3.metric("Inventory value", money(inventory_value))
    c4.metric("Low-stock titles", low_stock_count)

    st.divider()
    st.subheader("Books with low stock (5 copies or fewer)")
    low_books = [b for b in all_books if safe_int(b.get("quantity")) <= 5]
    if low_books:
        st.dataframe(
            [{
                "Title": b.get("title", ""),
                "Author": b.get("author", ""),
                "ISBN": b.get("isbn", ""),
                "Quantity": safe_int(b.get("quantity")),
                "Price": money(b.get("price", 0))
            } for b in low_books],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.success("No low-stock books right now.")

    st.subheader("Recently added books")
    recent = list(books.find().sort("_id", -1).limit(5))
    if recent:
        st.dataframe(
            [{
                "Title": b.get("title", ""),
                "Author": b.get("author", ""),
                "Category": b.get("category", ""),
                "Quantity": safe_int(b.get("quantity")),
                "Price": money(b.get("price", 0))
            } for b in recent],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No books have been added yet. Open Add Book to add your first book.")

elif page == "Add Book":
    st.subheader("➕ Add a New Book")
    with st.form("add_book_form", clear_on_submit=True):
        title = st.text_input("Book title *")
        author = st.text_input("Author *")
        isbn = st.text_input("ISBN (unique) *")
        category = st.text_input("Category")
        price = st.number_input("Selling price (₹) *", min_value=0.0, step=10.0, format="%.2f")
        quantity = st.number_input("Quantity *", min_value=0, step=1)
        submitted = st.form_submit_button("Add Book", type="primary")

    if submitted:
        if not title.strip() or not author.strip() or not isbn.strip():
            st.error("Please enter the book title, author, and ISBN.")
        else:
            try:
                if books.find_one({"isbn": isbn.strip()}):
                    st.error("A book with this ISBN already exists. Use Update / Delete Book to edit it.")
                else:
                    books.insert_one({
                        "title": title.strip(),
                        "author": author.strip(),
                        "isbn": isbn.strip(),
                        "category": category.strip(),
                        "price": float(price),
                        "quantity": int(quantity),
                        "created_at": datetime.utcnow()
                    })
                    st.success(f"'{title.strip()}' was added successfully.")
                    st.rerun()
            except PyMongoError as error:
                st.error(f"Could not add the book: {error}")

elif page == "View / Search Books":
    st.subheader("📖 View and Search Books")
    search_text = st.text_input("Search by title, author, ISBN, or category")
    filter_col1, filter_col2, filter_col3 = st.columns(3)
    categories = sorted([c for c in books.distinct("category") if c])
    selected_category = filter_col1.selectbox("Filter by category", ["All"] + categories)
    stock_filter = filter_col2.selectbox("Stock status", ["All", "In stock", "Low stock (5 or fewer)", "Out of stock"])
    max_price = max([float(b.get("price", 0) or 0) for b in all_books], default=0.0)
    price_limit = filter_col3.number_input("Maximum price (₹)", min_value=0.0, value=float(max_price), step=50.0)

    query = {}
    if search_text.strip():
        term = re.escape(search_text.strip())
        query["$or"] = [
            {"title": {"$regex": term, "$options": "i"}},
            {"author": {"$regex": term, "$options": "i"}},
            {"isbn": {"$regex": term, "$options": "i"}},
            {"category": {"$regex": term, "$options": "i"}}
        ]
    if selected_category != "All":
        query["category"] = selected_category
    if stock_filter == "In stock":
        query["quantity"] = {"$gt": 0}
    elif stock_filter == "Low stock (5 or fewer)":
        query["quantity"] = {"$gt": 0, "$lte": 5}
    elif stock_filter == "Out of stock":
        query["quantity"] = 0
    query["price"] = {"$lte": float(price_limit)}
    shown_books = list(books.find(query).sort("title", 1))

    st.write(f"Found **{len(shown_books)}** book(s).")
    if shown_books:
        st.dataframe(
            [{
                "Title": b.get("title", ""),
                "Author": b.get("author", ""),
                "ISBN": b.get("isbn", ""),
                "Category": b.get("category", ""),
                "Price": money(b.get("price", 0)),
                "Quantity": safe_int(b.get("quantity"))
            } for b in shown_books],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No matching books found.")

elif page == "Update / Delete Book":
    st.subheader("✏️ Update or Delete a Book")
    selectable = list(books.find().sort("title", 1))
    if not selectable:
        st.info("No books available. Add a book first.")
    else:
        labels = {
            str(b["_id"]): f'{b.get("title", "Untitled")} — {b.get("author", "")} (ISBN: {b.get("isbn", "")})'
            for b in selectable
        }
        selected_id = st.selectbox("Choose a book", list(labels.keys()), format_func=lambda x: labels[x])
        selected = books.find_one({"_id": ObjectId(selected_id)})

        if selected:
            with st.form("update_book_form"):
                new_title = st.text_input("Book title", value=selected.get("title", ""))
                new_author = st.text_input("Author", value=selected.get("author", ""))
                new_isbn = st.text_input("ISBN", value=selected.get("isbn", ""))
                new_category = st.text_input("Category", value=selected.get("category", ""))
                new_price = st.number_input(
                    "Selling price (₹)", min_value=0.0,
                    value=float(selected.get("price", 0) or 0), step=10.0
                )
                new_quantity = st.number_input(
                    "Quantity", min_value=0,
                    value=safe_int(selected.get("quantity")), step=1
                )
                update_clicked = st.form_submit_button("Save Changes", type="primary")

            if update_clicked:
                if not new_title.strip() or not new_author.strip() or not new_isbn.strip():
                    st.error("Title, author, and ISBN cannot be empty.")
                else:
                    duplicate = books.find_one({"isbn": new_isbn.strip(), "_id": {"$ne": selected["_id"]}})
                    if duplicate:
                        st.error("Another book already uses this ISBN.")
                    else:
                        books.update_one(
                            {"_id": selected["_id"]},
                            {"$set": {
                                "title": new_title.strip(),
                                "author": new_author.strip(),
                                "isbn": new_isbn.strip(),
                                "category": new_category.strip(),
                                "price": float(new_price),
                                "quantity": int(new_quantity),
                                "updated_at": datetime.utcnow()
                            }}
                        )
                        st.success("Book details updated.")
                        st.rerun()

            st.divider()
            st.warning("Deleting a book cannot be undone.")
            confirm_delete = st.checkbox("I understand. Delete this book.")
            if st.button("Delete Selected Book", type="secondary", disabled=not confirm_delete):
                books.delete_one({"_id": selected["_id"]})
                st.success("Book deleted.")
                st.rerun()

elif page == "Record Sale":
    st.subheader("🛒 Record a Book Sale")
    available = list(books.find({"quantity": {"$gt": 0}}).sort("title", 1))
    if not available:
        st.info("There are no books currently in stock.")
    else:
        labels = {
            str(b["_id"]): f'{b.get("title", "")} — {money(b.get("price", 0))} (Stock: {b.get("quantity", 0)})'
            for b in available
        }
        selected_id = st.selectbox("Select book", list(labels.keys()), format_func=lambda x: labels[x])
        selected = books.find_one({"_id": ObjectId(selected_id)})
        if selected:
            max_qty = safe_int(selected.get("quantity"))
            sale_qty = st.number_input("Number of copies sold", min_value=1, max_value=max_qty, value=1, step=1)
            if st.button("Confirm Sale", type="primary"):
                result = books.update_one(
                    {"_id": selected["_id"], "quantity": {"$gte": int(sale_qty)}},
                    {"$inc": {"quantity": -int(sale_qty)}}
                )
                if result.modified_count == 1:
                    total = float(selected.get("price", 0)) * int(sale_qty)
                    sales.insert_one({
                        "book_id": selected["_id"],
                        "title": selected.get("title", ""),
                        "quantity": int(sale_qty),
                        "unit_price": float(selected.get("price", 0)),
                        "total": total,
                        "sold_at": datetime.utcnow()
                    })
                    st.success(f"Sale recorded. Total amount: {money(total)}")
                    st.rerun()
                else:
                    st.error("Stock changed before the sale could be saved. Refresh and try again.")

elif page == "Sales History":
    st.subheader("🧾 Sales History")
    sale_records = list(sales.find().sort("sold_at", -1).limit(200))
    if sale_records:
        st.metric("Total sales amount (latest 200 records)", money(sum(float(s.get("total", 0)) for s in sale_records)))
        st.dataframe(
            [{
                "Book": s.get("title", ""),
                "Quantity sold": safe_int(s.get("quantity")),
                "Unit price": money(s.get("unit_price", 0)),
                "Total": money(s.get("total", 0)),
                "Date and time (UTC)": s.get("sold_at").strftime("%Y-%m-%d %H:%M:%S") if s.get("sold_at") else ""
            } for s in sale_records],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No sales have been recorded yet.")

elif page == "Restock Management":
    st.subheader("📦 Restock Management")
    st.write("Add newly received copies to an existing book without changing its other details.")
    restock_books = list(books.find().sort("title", 1))
    if not restock_books:
        st.info("No books available. Add a book first.")
    else:
        restock_labels = {
            str(b["_id"]): f'{b.get("title", "")} — Current stock: {safe_int(b.get("quantity"))}'
            for b in restock_books
        }
        restock_id = st.selectbox("Choose a book to restock", list(restock_labels.keys()),
                                  format_func=lambda x: restock_labels[x])
        restock_book = books.find_one({"_id": ObjectId(restock_id)})
        if restock_book:
            st.metric("Current stock", safe_int(restock_book.get("quantity")))
            received_qty = st.number_input("Number of copies received", min_value=1, step=1, value=1)
            if st.button("Update Stock", type="primary"):
                books.update_one(
                    {"_id": restock_book["_id"]},
                    {"$inc": {"quantity": int(received_qty)},
                     "$set": {"updated_at": datetime.utcnow()}}
                )
                st.success(f"Added {int(received_qty)} copies of '{restock_book.get('title', '')}'.")
                st.rerun()

    st.divider()
    st.subheader("⚠️ Stock Alert Settings")
    alert_limit = st.number_input("Show books at or below this quantity", min_value=0, value=5, step=1)
    alert_books = list(books.find({"quantity": {"$lte": int(alert_limit)}}).sort("quantity", 1))
    if alert_books:
        st.warning(f"{len(alert_books)} book(s) need attention.")
        st.dataframe([{
            "Title": b.get("title", ""),
            "Author": b.get("author", ""),
            "ISBN": b.get("isbn", ""),
            "Current stock": safe_int(b.get("quantity"))
        } for b in alert_books], use_container_width=True, hide_index=True)
    else:
        st.success("All books have sufficient stock.")

elif page == "Reports & Export":
    st.subheader("📊 Reports, Analytics & Export")
    report_col1, report_col2, report_col3 = st.columns(3)
    report_col1.metric("Total book titles", len(all_books))
    report_col2.metric("Total copies", total_stock)
    report_col3.metric("Inventory value", money(inventory_value))

    all_sales = list(sales.find().sort("sold_at", 1))
    total_revenue = sum(float(s.get("total", 0) or 0) for s in all_sales)
    total_units_sold = sum(safe_int(s.get("quantity")) for s in all_sales)
    sales_col1, sales_col2, sales_col3 = st.columns(3)
    sales_col1.metric("Total revenue", money(total_revenue))
    sales_col2.metric("Total sales records", len(all_sales))
    sales_col3.metric("Total copies sold", total_units_sold)

    if all_sales:
        daily_totals = {}
        for sale in all_sales:
            sold_at = sale.get("sold_at")
            if sold_at:
                day = sold_at.strftime("%Y-%m-%d")
                daily_totals[day] = daily_totals.get(day, 0) + float(sale.get("total", 0) or 0)
        if daily_totals:
            st.subheader("Daily revenue")
            st.line_chart({"Revenue (₹)": dict(sorted(daily_totals.items()))})
        best_sellers = {}
        for sale in all_sales:
            title = sale.get("title", "Unknown")
            best_sellers[title] = best_sellers.get(title, 0) + safe_int(sale.get("quantity"))
        st.subheader("Best-selling books")
        top_sellers = dict(sorted(best_sellers.items(), key=lambda item: item[1], reverse=True)[:10])
        st.bar_chart({"Copies sold": top_sellers})
    else:
        st.info("Sales charts will appear after you record your first sale.")

    st.divider()
    st.subheader("⬇️ Export Data")
    inventory_buffer = io.StringIO()
    inventory_writer = csv.writer(inventory_buffer)
    inventory_writer.writerow(["Title", "Author", "ISBN", "Category", "Price", "Quantity"])
    for book in all_books:
        inventory_writer.writerow([
            book.get("title", ""), book.get("author", ""), book.get("isbn", ""),
            book.get("category", ""), book.get("price", 0), safe_int(book.get("quantity"))
        ])
    st.download_button("Download Inventory CSV", inventory_buffer.getvalue(),
                       file_name="bookstore_inventory.csv", mime="text/csv")

    sales_buffer = io.StringIO()
    sales_writer = csv.writer(sales_buffer)
    sales_writer.writerow(["Book", "Quantity", "Unit Price", "Total", "Sold At"])
    for sale in reversed(all_sales):
        sold_at = sale.get("sold_at")
        sales_writer.writerow([
            sale.get("title", ""), safe_int(sale.get("quantity")),
            sale.get("unit_price", 0), sale.get("total", 0),
            sold_at.strftime("%Y-%m-%d %H:%M:%S") if sold_at else ""
        ])
    st.download_button("Download Sales CSV", sales_buffer.getvalue(),
                       file_name="bookstore_sales.csv", mime="text/csv")

    st.divider()
    st.subheader("⬆️ Import Books from CSV")
    st.caption("CSV columns required: title, author, isbn. Optional: category, price, quantity.")
    uploaded_csv = st.file_uploader("Choose a CSV file", type=["csv"])
    if uploaded_csv is not None:
        try:
            decoded = uploaded_csv.getvalue().decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(decoded))
            required_columns = {"title", "author", "isbn"}
            columns = {name.strip().lower() for name in (reader.fieldnames or [])}
            if not required_columns.issubset(columns):
                st.error("CSV must contain title, author, and isbn columns.")
            else:
                rows = list(reader)
                st.write(f"Found **{len(rows)}** row(s) in the CSV file.")
                if st.button("Import Valid Books", type="primary"):
                    added, skipped = 0, 0
                    for row in rows:
                        normalized = {str(k).strip().lower(): (v or "").strip()
                                      for k, v in row.items() if k}
                        title = normalized.get("title", "")
                        author = normalized.get("author", "")
                        isbn = normalized.get("isbn", "")
                        if not title or not author or not isbn or books.find_one({"isbn": isbn}):
                            skipped += 1
                            continue
                        try:
                            price_value = float(normalized.get("price") or 0)
                            quantity_value = int(normalized.get("quantity") or 0)
                            if price_value < 0 or quantity_value < 0:
                                skipped += 1
                                continue
                        except ValueError:
                            skipped += 1
                            continue
                        books.insert_one({
                            "title": title, "author": author, "isbn": isbn,
                            "category": normalized.get("category", ""),
                            "price": price_value, "quantity": quantity_value,
                            "created_at": datetime.utcnow()
                        })
                        added += 1
                    st.success(f"Import complete: {added} book(s) added, {skipped} row(s) skipped.")
                    st.rerun()
        except (UnicodeDecodeError, csv.Error) as error:
            st.error(f"Could not read the CSV file: {error}")


elif page == "Customer Management":
    st.subheader("👥 Customer Management")
    st.caption("Register customers and maintain their contact details separately from the inventory.")
    with st.form("new_customer_form", clear_on_submit=True):
        st.markdown("**Register a customer**")
        c1, c2 = st.columns(2)
        customer_name = c1.text_input("Customer name *")
        customer_phone = c2.text_input("Phone number *")
        customer_email = st.text_input("Email address")
        customer_address = st.text_area("Address")
        add_customer = st.form_submit_button("Save Customer", type="primary")
    if add_customer:
        if not customer_name.strip() or not customer_phone.strip():
            st.error("Customer name and phone number are required.")
        elif customers.find_one({"phone": customer_phone.strip()}):
            st.error("A customer with this phone number already exists.")
        else:
            customers.insert_one({
                "name": customer_name.strip(),
                "phone": customer_phone.strip(),
                "email": customer_email.strip(),
                "address": customer_address.strip(),
                "created_at": datetime.utcnow()
            })
            st.success("Customer registered successfully.")
            st.rerun()

    st.divider()
    st.markdown("**Registered customers**")
    customer_rows = list(customers.find().sort("name", 1))
    if customer_rows:
        st.dataframe([{
            "Name": c.get("name", ""),
            "Phone": c.get("phone", ""),
            "Email": c.get("email", ""),
            "Address": c.get("address", "")
        } for c in customer_rows], use_container_width=True, hide_index=True)

        customer_options = {str(c["_id"]): f'{c.get("name", "")} — {c.get("phone", "")}' for c in customer_rows}
        chosen_customer = st.selectbox("Select a customer to update or delete", list(customer_options.keys()),
                                       format_func=lambda x: customer_options[x], key="customer_manage_select")
        customer_doc = customers.find_one({"_id": ObjectId(chosen_customer)})
        if customer_doc:
            with st.form("edit_customer_form"):
                edit_name = st.text_input("Name", value=customer_doc.get("name", ""))
                edit_phone = st.text_input("Phone", value=customer_doc.get("phone", ""))
                edit_email = st.text_input("Email", value=customer_doc.get("email", ""))
                edit_address = st.text_area("Address", value=customer_doc.get("address", ""))
                save_customer = st.form_submit_button("Update Customer")
            if save_customer:
                duplicate = customers.find_one({"phone": edit_phone.strip(), "_id": {"$ne": customer_doc["_id"]}})
                if not edit_name.strip() or not edit_phone.strip():
                    st.error("Name and phone number are required.")
                elif duplicate:
                    st.error("That phone number belongs to another customer.")
                else:
                    customers.update_one({"_id": customer_doc["_id"]}, {"$set": {
                        "name": edit_name.strip(), "phone": edit_phone.strip(),
                        "email": edit_email.strip(), "address": edit_address.strip(),
                        "updated_at": datetime.utcnow()
                    }})
                    st.success("Customer updated.")
                    st.rerun()
            if st.button("Delete Selected Customer", key="delete_customer"):
                customers.delete_one({"_id": customer_doc["_id"]})
                st.success("Customer deleted.")
                st.rerun()
    else:
        st.info("No customers registered yet.")

elif page == "Supplier Management":
    st.subheader("🏢 Supplier Management")
    st.caption("Store supplier contact details for future purchase orders.")
    with st.form("new_supplier_form", clear_on_submit=True):
        s1, s2 = st.columns(2)
        supplier_name = s1.text_input("Supplier / Company name *")
        supplier_phone = s2.text_input("Contact number")
        supplier_email = st.text_input("Email")
        supplier_address = st.text_area("Supplier address")
        save_supplier = st.form_submit_button("Add Supplier", type="primary")
    if save_supplier:
        if not supplier_name.strip():
            st.error("Supplier name is required.")
        elif suppliers.find_one({"name": {"$regex": "^" + re.escape(supplier_name.strip()) + "$", "$options": "i"}}):
            st.error("This supplier is already registered.")
        else:
            suppliers.insert_one({
                "name": supplier_name.strip(), "phone": supplier_phone.strip(),
                "email": supplier_email.strip(), "address": supplier_address.strip(),
                "created_at": datetime.utcnow()
            })
            st.success("Supplier added.")
            st.rerun()

    supplier_rows = list(suppliers.find().sort("name", 1))
    st.divider()
    st.markdown("**Supplier directory**")
    if supplier_rows:
        st.dataframe([{
            "Supplier": s.get("name", ""), "Phone": s.get("phone", ""),
            "Email": s.get("email", ""), "Address": s.get("address", "")
        } for s in supplier_rows], use_container_width=True, hide_index=True)
        supplier_map = {str(s["_id"]): s.get("name", "") for s in supplier_rows}
        supplier_id = st.selectbox("Select supplier to remove", list(supplier_map.keys()),
                                   format_func=lambda x: supplier_map[x], key="supplier_delete_select")
        if st.button("Delete Selected Supplier"):
            suppliers.delete_one({"_id": ObjectId(supplier_id)})
            st.success("Supplier deleted.")
            st.rerun()
    else:
        st.info("No suppliers added yet.")

elif page == "Purchase Orders":
    st.subheader("📦 Purchase Orders")
    st.caption("Create supplier orders, then receive them to automatically increase book stock.")
    supplier_rows = list(suppliers.find().sort("name", 1))
    book_rows = list(books.find().sort("title", 1))
    if not supplier_rows:
        st.warning("Add a supplier in Supplier Management before creating an order.")
    elif not book_rows:
        st.warning("Add at least one book before creating a purchase order.")
    else:
        supplier_map = {str(s["_id"]): s.get("name", "") for s in supplier_rows}
        book_map = {str(b["_id"]): b.get("title", "") for b in book_rows}
        with st.form("purchase_order_form", clear_on_submit=True):
            po_supplier_id = st.selectbox("Supplier", list(supplier_map.keys()),
                                          format_func=lambda x: supplier_map[x])
            po_book_id = st.selectbox("Book", list(book_map.keys()),
                                      format_func=lambda x: book_map[x])
            po_quantity = st.number_input("Quantity ordered", min_value=1, value=1, step=1)
            po_cost = st.number_input("Cost per copy (₹)", min_value=0.0, value=0.0, step=10.0)
            po_notes = st.text_input("Notes (optional)")
            create_po = st.form_submit_button("Create Purchase Order", type="primary")
        if create_po:
            selected_book = books.find_one({"_id": ObjectId(po_book_id)})
            selected_supplier = suppliers.find_one({"_id": ObjectId(po_supplier_id)})
            purchase_orders.insert_one({
                "supplier_id": selected_supplier["_id"],
                "supplier_name": selected_supplier.get("name", ""),
                "book_id": selected_book["_id"],
                "book_title": selected_book.get("title", ""),
                "quantity": int(po_quantity),
                "unit_cost": float(po_cost),
                "total_cost": int(po_quantity) * float(po_cost),
                "notes": po_notes.strip(),
                "status": "Pending",
                "created_at": datetime.utcnow(),
                "received_at": None
            })
            st.success("Purchase order created with Pending status.")
            st.rerun()

    st.divider()
    st.markdown("**Purchase order history**")
    po_rows = list(purchase_orders.find().sort("created_at", -1))
    if po_rows:
        st.dataframe([{
            "Order ID": str(p["_id"])[-8:],
            "Supplier": p.get("supplier_name", ""),
            "Book": p.get("book_title", ""),
            "Quantity": safe_int(p.get("quantity")),
            "Total cost": money(p.get("total_cost", 0)),
            "Status": p.get("status", "Pending"),
            "Created": p.get("created_at").strftime("%Y-%m-%d") if p.get("created_at") else ""
        } for p in po_rows], use_container_width=True, hide_index=True)
        pending_orders = [p for p in po_rows if p.get("status") == "Pending"]
        if pending_orders:
            po_labels = {str(p["_id"]): f'{p.get("book_title", "")} — {p.get("supplier_name", "")} — {p.get("quantity", 0)} copies' for p in pending_orders}
            receive_id = st.selectbox("Select a pending order to receive", list(po_labels.keys()),
                                      format_func=lambda x: po_labels[x])
            if st.button("Mark Order as Received & Add Stock", type="primary"):
                order = purchase_orders.find_one({"_id": ObjectId(receive_id), "status": "Pending"})
                if order:
                    update_result = books.update_one(
                        {"_id": order["book_id"]},
                        {"$inc": {"quantity": safe_int(order.get("quantity"))},
                         "$set": {"updated_at": datetime.utcnow()}}
                    )
                    if update_result.modified_count == 1:
                        purchase_orders.update_one({"_id": order["_id"]}, {"$set": {
                            "status": "Received", "received_at": datetime.utcnow()
                        }})
                        st.success("Order received. Book stock has been increased.")
                        st.rerun()
                    else:
                        st.error("The linked book no longer exists. Stock was not changed.")
        else:
            st.info("There are no pending purchase orders.")
    else:
        st.info("No purchase orders created yet.")

elif page == "Book Reviews":
    st.subheader("⭐ Book Reviews & Ratings")
    st.caption("Collect reader feedback and view average ratings for books in your inventory.")
    review_books = list(books.find().sort("title", 1))
    if review_books:
        review_map = {str(b["_id"]): f'{b.get("title", "")} — {b.get("author", "")}' for b in review_books}
        with st.form("book_review_form", clear_on_submit=True):
            review_book_id = st.selectbox("Book", list(review_map.keys()), format_func=lambda x: review_map[x])
            reviewer_name = st.text_input("Reader name")
            rating = st.select_slider("Rating", options=[1, 2, 3, 4, 5], value=5)
            review_text = st.text_area("Review")
            submit_review = st.form_submit_button("Submit Review", type="primary")
        if submit_review:
            selected_review_book = books.find_one({"_id": ObjectId(review_book_id)})
            reviews.insert_one({
                "book_id": selected_review_book["_id"],
                "book_title": selected_review_book.get("title", ""),
                "reviewer": reviewer_name.strip() or "Anonymous",
                "rating": int(rating),
                "review": review_text.strip(),
                "created_at": datetime.utcnow()
            })
            st.success("Review saved.")
            st.rerun()

        review_rows = list(reviews.find().sort("created_at", -1))
        if review_rows:
            st.divider()
            st.markdown("**Ratings summary**")
            summary = {}
            for r in review_rows:
                item = summary.setdefault(r.get("book_title", "Unknown"), {"ratings": [], "count": 0})
                item["ratings"].append(safe_int(r.get("rating")))
                item["count"] += 1
            st.dataframe([{
                "Book": title, "Average rating": round(sum(v["ratings"]) / len(v["ratings"]), 2),
                "Number of reviews": v["count"]
            } for title, v in sorted(summary.items())], use_container_width=True, hide_index=True)
            st.markdown("**Recent reader reviews**")
            for r in review_rows[:30]:
                with st.container(border=True):
                    st.write(f'**{r.get("book_title", "Book")}** · {"⭐" * safe_int(r.get("rating"))}')
                    st.caption(f'By {r.get("reviewer", "Anonymous")} · {r.get("created_at").strftime("%Y-%m-%d") if r.get("created_at") else ""}')
                    st.write(r.get("review", "") or "No written comment.")
        else:
            st.info("No reviews yet. Submit the first review above.")
    else:
        st.info("Add books before collecting reviews.")

st.sidebar.divider()
st.sidebar.caption("Smart Bookstore Inventory Management System | Python + Streamlit + MongoDB")
