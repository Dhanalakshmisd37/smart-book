# Smart Bookstore Inventory Management System — New Features Edition

This edition builds on the existing Streamlit + MongoDB bookstore project.
All existing pages are retained. Four additional modules are included:

1. **Customer Management** — register, view, update, and delete customers.
2. **Supplier Management** — maintain a supplier directory.
3. **Purchase Orders** — create pending supplier orders; receiving an order automatically increases the linked book stock and marks the order as received.
4. **Book Reviews & Ratings** — save reader ratings/comments and calculate average ratings.

## Run the project

1. Extract this ZIP file.
2. Open the `Bookstore_Management_System` folder in VS Code.
3. Open Terminal in that folder.
4. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

5. Run:

   ```bash
   python -m streamlit run app.py
   ```

6. Paste your MongoDB Atlas connection string in the sidebar and use database name `bookstore_db`.

## Database collections

Existing collections remain: `books` and `sales`.

New collections created automatically when used: `customers`, `suppliers`, `purchase_orders`, and `reviews`.

## Important notes

- Your existing MongoDB books and sales records are not intentionally deleted or reset.
- The app does not contain your MongoDB password. Enter the connection string in the app sidebar.
- Receiving a purchase order adds its quantity to the linked book stock only once, because the order status changes from Pending to Received.
- Use a backup of your MongoDB database before making major production changes.
