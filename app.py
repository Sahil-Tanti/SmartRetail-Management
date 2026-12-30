import streamlit as st
import pandas as pd
import plotly.express as px
import sqlite3
import io
from datetime import date, timedelta
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from database import get_connection, create_tables
from login import authentication_screen


# =========================================================
# PAGE CONFIGURATION AND DATABASE INITIALIZATION
# =========================================================

st.set_page_config(
    page_title="RetailPro | Smart Retail Management",
    page_icon="🛒",
    layout="wide"
)

create_tables()


def initialize_inventory():
    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                movement_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                previous_stock INTEGER NOT NULL,
                new_stock INTEGER NOT NULL,
                reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(product_id) REFERENCES products(id)
            )
        """)
        conn.commit()
    finally:
        conn.close()


initialize_inventory()


# =========================================================
# THEME
# =========================================================

st.markdown("""
<style>
.stApp {background:#F5F1E8!important;color:#29251F!important;}
[data-testid="stSidebar"] {background:#EAE2D2!important;}
h1,h2,h3,h4,p,label,span {color:#29251F;}
.stTextInput input,.stNumberInput input,.stDateInput input,
.stTextArea textarea {
    background:#FFFFFF!important;color:#29251F!important;
    border:1px solid #C6A45B!important;
}
.stTextInput input::placeholder,.stTextArea textarea::placeholder {
    color:#77716A!important;opacity:1!important;
}
div[data-baseweb="select"]>div {
    background:#FFFFFF!important;color:#29251F!important;
    border-color:#C6A45B!important;
}
div[data-baseweb="select"] input {color:#29251F!important;}
div[data-baseweb="popover"],div[data-baseweb="menu"],
ul[data-testid="stSelectboxVirtualDropdown"] {
    background:#FFFFFF!important;color:#29251F!important;
}
div[role="option"] {background:#FFFFFF!important;color:#29251F!important;}
.stSelectbox label,.stMultiSelect label,.stTextInput label,
.stNumberInput label,.stDateInput label,.stTextArea label,
.stCheckbox label {color:#29251F!important;font-weight:600!important;}
.stButton>button,.stFormSubmitButton>button,
.stDownloadButton>button {
    background:#C6A45B!important;color:#FFFFFF!important;
    border:1px solid #A8873E!important;border-radius:8px!important;
    font-weight:600!important;
}
.stButton>button:hover,.stFormSubmitButton>button:hover,
.stDownloadButton>button:hover {
    background:#A8873E!important;color:#FFFFFF!important;
}
[data-testid="stMetric"] {
    background:#FFFFFF!important;padding:15px!important;
    border:1px solid #E3D7BD!important;border-radius:10px!important;
}
[data-testid="stDataFrame"] {background:#FFFFFF!important;}
.stAlert {border-radius:8px;}
hr {border-color:#D9CBAE!important;}
</style>
""", unsafe_allow_html=True)


# =========================================================
# COMMON DATABASE AND UI HELPERS
# =========================================================

def get_data(query, params=()):
    conn = get_connection()
    try:
        return pd.read_sql_query(query, conn, params=params)
    finally:
        conn.close()


def execute_query(query, params=()):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(query, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def money(value):
    return f"₹{float(value or 0):,.2f}"


def page_header(title, subtitle=""):
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    st.divider()


def current_user():
    user = st.session_state.get("user", {})
    return dict(user) if hasattr(user, "keys") else {}


def is_admin():
    return str(current_user().get("role", "user")).lower() == "admin"


def require_admin():
    if not is_admin():
        st.error("This section is available to Admin only.")
        st.stop()


def get_products():
    return get_data("""
        SELECT p.id,p.product_name,p.category_id,
               COALESCE(c.category_name,'Uncategorized') AS category,
               p.purchase_price,p.selling_price,p.stock,p.min_stock
        FROM products p
        LEFT JOIN categories c ON c.id=p.category_id
        ORDER BY p.product_name
    """)


def get_customers():
    return get_data("SELECT * FROM customers ORDER BY customer_name")


def get_suppliers():
    return get_data("SELECT * FROM suppliers ORDER BY supplier_name")


def get_categories():
    return get_data("SELECT * FROM categories ORDER BY category_name")


def get_expense_categories():
    return get_data("""
        SELECT id,category_name FROM expense_categories
        ORDER BY category_name
    """)


def make_options(df, name_column, id_column="id"):
    return {
        f"{row[name_column]} (ID: {int(row[id_column])})": int(row[id_column])
        for _, row in df.iterrows()
    }


def style_chart(fig):
    fig.update_layout(
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font_color="#29251F", margin=dict(l=20,r=20,t=50,b=20)
    )
    return fig


def log_stock_movement(cur, product_id, movement_type, quantity,
                       previous_stock, new_stock, reason):
    cur.execute("""
        INSERT INTO stock_movements
        (product_id,movement_type,quantity,previous_stock,new_stock,reason)
        VALUES (?,?,?,?,?,?)
    """, (product_id,movement_type,quantity,previous_stock,new_stock,reason))


def update_stock(product_id, movement_type, quantity, reason):
    if int(quantity) <= 0:
        raise ValueError("Quantity must be greater than zero.")
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT stock FROM products WHERE id=?", (product_id,))
        product = cur.fetchone()
        if product is None:
            raise ValueError("Product not found.")
        previous = int(product["stock"])
        if movement_type == "STOCK IN":
            new = previous + int(quantity)
        elif movement_type == "STOCK OUT":
            new = previous - int(quantity)
            if new < 0:
                raise ValueError("Insufficient stock available.")
        else:
            raise ValueError("Invalid stock movement type.")
        cur.execute("UPDATE products SET stock=? WHERE id=?", (new,product_id))
        log_stock_movement(cur,product_id,movement_type,int(quantity),
                           previous,new,reason)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def make_invoice_pdf(sale_id):
    sale = get_data("""
        SELECT s.*,COALESCE(c.customer_name,'Walk-in Customer') AS customer
        FROM sales s LEFT JOIN customers c ON c.id=s.customer_id
        WHERE s.id=?
    """, (sale_id,))
    items = get_data("""
        SELECT p.product_name,si.quantity,si.price,si.subtotal
        FROM sale_items si JOIN products p ON p.id=si.product_id
        WHERE si.sale_id=?
    """, (sale_id,))
    if sale.empty:
        return None
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer,pagesize=A4)
    _, height = A4
    y = height - 55
    row = sale.iloc[0]
    pdf.setFont("Helvetica-Bold",22)
    pdf.drawString(45,y,"RETAILPRO")
    y -= 35
    pdf.setFont("Helvetica-Bold",15)
    pdf.drawString(45,y,f"INVOICE #{sale_id}")
    y -= 25
    pdf.setFont("Helvetica",10)
    pdf.drawString(45,y,f"Date: {row['sale_date']}")
    y -= 18
    pdf.drawString(45,y,f"Customer: {row['customer']}")
    y -= 30
    pdf.setFont("Helvetica-Bold",10)
    pdf.drawString(45,y,"Product")
    pdf.drawString(300,y,"Qty")
    pdf.drawString(360,y,"Price")
    pdf.drawString(455,y,"Subtotal")
    y -= 12
    pdf.line(45,y,550,y)
    y -= 20
    pdf.setFont("Helvetica",9)
    for _, item in items.iterrows():
        if y < 80:
            pdf.showPage()
            y = height - 60
            pdf.setFont("Helvetica",9)
        pdf.drawString(45,y,str(item["product_name"])[:38])
        pdf.drawString(300,y,str(item["quantity"]))
        pdf.drawString(360,y,f"{float(item['price']):.2f}")
        pdf.drawString(455,y,f"{float(item['subtotal']):.2f}")
        y -= 20
    y -= 15
    pdf.setFont("Helvetica-Bold",13)
    pdf.drawString(350,y,f"TOTAL: {money(row['total_amount'])}")
    y -= 45
    pdf.setFont("Helvetica",9)
    pdf.drawString(45,y,"Thank you for shopping with RetailPro!")
    pdf.save()
    buffer.seek(0)
    return buffer


def show_table(df, empty_message="No records found."):
    if df.empty:
        st.info(empty_message)
    else:
        st.dataframe(df,use_container_width=True,hide_index=True)


# =========================================================
# LOGIN - IMPORTANT FIX
# Re-check authentication after authentication_screen().
# Do not stop the app if login has just succeeded.
# =========================================================

if not st.session_state.get("authenticated", False):
    authentication_screen()
    if not st.session_state.get("authenticated", False):
        st.stop()

user = current_user()
if not user:
    st.session_state["authenticated"] = False
    st.session_state.pop("user", None)
    st.rerun()


# =========================================================
# SIDEBAR NAVIGATION
# =========================================================

st.sidebar.title("🛒 RetailPro")
st.sidebar.caption("Smart Retail Management")
st.sidebar.divider()

admin_pages = [
    "Dashboard","Product Management","Category Management",
    "Customer Management","Supplier Management","Purchase Management",
    "Sales & Billing","Inventory Management","Expense Management",
    "Reports & Analytics","User Management","Profile & Settings"
]
user_pages = [
    "Dashboard","Product Management","Customer Management",
    "Sales & Billing","Inventory Management","Profile & Settings"
]

pages = admin_pages if is_admin() else user_pages
selected_page = st.sidebar.radio("Navigation",pages,key="retailpro_navigation")

st.sidebar.divider()
st.sidebar.write(f"Welcome, **{user.get('name','User')}**")
st.sidebar.caption(f"Role: {user.get('role','user').upper()}")

if st.sidebar.button("Logout",use_container_width=True):
    st.session_state["authenticated"] = False
    st.session_state.pop("user",None)
    st.session_state.pop("last_sale_id",None)
    st.rerun()


# =========================================================
# DASHBOARD
# =========================================================

if selected_page == "Dashboard":
    page_header("Advanced Dashboard","Business performance and analytics overview")
    today = date.today()
    date_range = st.selectbox("Select Date Range",[
        "Today","Last 7 Days","Last 30 Days","This Month",
        "This Year","All Time","Custom Range"
    ])
    start_date, end_date = None, today
    if date_range == "Today":
        start_date = today
    elif date_range == "Last 7 Days":
        start_date = today - timedelta(days=6)
    elif date_range == "Last 30 Days":
        start_date = today - timedelta(days=29)
    elif date_range == "This Month":
        start_date = today.replace(day=1)
    elif date_range == "This Year":
        start_date = today.replace(month=1,day=1)
    elif date_range == "Custom Range":
        a,b = st.columns(2)
        start_date = a.date_input("Start Date",today-timedelta(days=30))
        end_date = b.date_input("End Date",today)
        if start_date > end_date:
            st.error("Invalid date range.")
            st.stop()

    if date_range == "All Time":
        sales = get_data("SELECT * FROM sales ORDER BY id DESC")
        purchases = get_data("SELECT * FROM purchases ORDER BY id DESC")
        expenses = get_data("SELECT * FROM expenses ORDER BY id DESC")
    else:
        sales = get_data("""
            SELECT * FROM sales WHERE DATE(sale_date) BETWEEN ? AND ?
            ORDER BY id DESC
        """,(start_date.isoformat(),end_date.isoformat()))
        purchases = get_data("""
            SELECT * FROM purchases WHERE DATE(purchase_date) BETWEEN ? AND ?
            ORDER BY id DESC
        """,(start_date.isoformat(),end_date.isoformat()))
        expenses = get_data("""
            SELECT * FROM expenses WHERE DATE(expense_date) BETWEEN ? AND ?
            ORDER BY id DESC
        """,(start_date.isoformat(),end_date.isoformat()))

    products, customers, suppliers = get_products(),get_customers(),get_suppliers()
    revenue = sales["total_amount"].sum() if not sales.empty else 0
    purchase_total = purchases["total_amount"].sum() if not purchases.empty else 0
    expense_total = expenses["amount"].sum() if not expenses.empty else 0
    average_bill = revenue/len(sales) if len(sales) else 0
    stock_cost = (products["stock"]*products["purchase_price"]).sum() if not products.empty else 0
    stock_selling = (products["stock"]*products["selling_price"]).sum() if not products.empty else 0
    low_stock = products[products["stock"]<=products["min_stock"]] if not products.empty else pd.DataFrame()

    st.subheader("Business Overview")
    cols = st.columns(4)
    for col,label,value in zip(cols,["Revenue","Orders","Average Bill","Customers"],
                               [money(revenue),len(sales),money(average_bill),len(customers)]):
        col.metric(label,value)
    cols = st.columns(4)
    for col,label,value in zip(cols,["Products","Stock Units","Low Stock","Suppliers"],
                               [len(products),int(products["stock"].sum()) if not products.empty else 0,
                                len(low_stock),len(suppliers)]):
        col.metric(label,value)

    st.divider()
    st.subheader("Financial Overview")
    cols = st.columns(4)
    for col,label,value in zip(cols,["Purchases","Expenses","Stock Cost Value","Estimated Result"],
                               [money(purchase_total),money(expense_total),money(stock_cost),
                                money(revenue-purchase_total-expense_total)]):
        col.metric(label,value)
    st.caption("Estimated Result is a simple sales-minus-costs estimate, not an accounting profit calculation.")

    st.divider()
    st.subheader("Sales Trend")
    if not sales.empty:
        chart = sales.copy()
        chart["sale_date"] = pd.to_datetime(chart["sale_date"],errors="coerce")
        chart = chart.dropna(subset=["sale_date"])
        chart["Date"] = chart["sale_date"].dt.date
        daily = chart.groupby("Date",as_index=False)["total_amount"].sum()
        st.plotly_chart(style_chart(px.line(daily,x="Date",y="total_amount",markers=True,
                                            title="Daily Revenue")),use_container_width=True)
    else:
        st.info("No sales available for this date range.")

    c1,c2 = st.columns(2)
    with c1:
        if not purchases.empty:
            fig = px.bar(purchases,x="purchase_date",y="total_amount",title="Purchase Trend")
            st.plotly_chart(style_chart(fig),use_container_width=True)
        else:
            st.info("No purchase records.")
    with c2:
        if not expenses.empty:
            fig = px.bar(expenses,x="expense_name",y="amount",title="Expense Breakdown")
            st.plotly_chart(style_chart(fig),use_container_width=True)
        else:
            st.info("No expense records.")

    st.divider()
    st.subheader("Top Selling Products")
    if date_range == "All Time":
        top = get_data("""
            SELECT p.product_name,SUM(si.quantity) AS units_sold,
                   SUM(si.subtotal) AS sales_value
            FROM sale_items si JOIN products p ON p.id=si.product_id
            GROUP BY p.id ORDER BY units_sold DESC LIMIT 10
        """)
    else:
        top = get_data("""
            SELECT p.product_name,SUM(si.quantity) AS units_sold,
                   SUM(si.subtotal) AS sales_value
            FROM sale_items si JOIN products p ON p.id=si.product_id
            JOIN sales s ON s.id=si.sale_id
            WHERE DATE(s.sale_date) BETWEEN ? AND ?
            GROUP BY p.id ORDER BY units_sold DESC LIMIT 10
        """,(start_date.isoformat(),end_date.isoformat()))
    if not top.empty:
        st.plotly_chart(style_chart(px.bar(top,x="product_name",y="units_sold",
                                           title="Top 10 Products")),use_container_width=True)
        st.dataframe(top,use_container_width=True,hide_index=True)
    else:
        st.info("No product sales found.")

    st.subheader("Low Stock Alerts")
    if low_stock.empty:
        st.success("All products have sufficient stock.")
    else:
        st.warning(f"{len(low_stock)} products need attention.")
        st.dataframe(low_stock[["product_name","category","stock","min_stock"]],
                     use_container_width=True,hide_index=True)
    st.subheader("Recent Sales")
    recent = get_data("""
        SELECT s.id AS invoice_id,COALESCE(c.customer_name,'Walk-in Customer') AS customer,
               s.total_amount,s.sale_date
        FROM sales s LEFT JOIN customers c ON c.id=s.customer_id
        ORDER BY s.id DESC LIMIT 10
    """)
    st.dataframe(recent,use_container_width=True,hide_index=True)
    c1,c2 = st.columns(2)
    c1.metric("Inventory at Cost",money(stock_cost))
    c2.metric("Inventory at Selling Price",money(stock_selling))


# =========================================================
# PRODUCT MANAGEMENT
# =========================================================

elif selected_page == "Product Management":
    page_header("Product Management")
    tab1,tab2,tab3,tab4 = st.tabs(["Add Product","Product List","Edit / Delete","Bulk Import"])

    with tab1:
        categories = get_categories()
        if categories.empty:
            st.warning("Create a category first.")
        else:
            cmap = dict(zip(categories["category_name"],categories["id"]))
            with st.form("add_product"):
                name = st.text_input("Product Name")
                category = st.selectbox("Category",list(cmap.keys()))
                c1,c2 = st.columns(2)
                purchase = c1.number_input("Purchase Price",min_value=0.0)
                selling = c2.number_input("Selling Price",min_value=0.0)
                c3,c4 = st.columns(2)
                stock = c3.number_input("Opening Stock",min_value=0,step=1)
                minimum = c4.number_input("Minimum Stock",min_value=0,value=5)
                submit = st.form_submit_button("Add Product")
                if submit:
                    if not name.strip():
                        st.error("Product name is required.")
                    else:
                        conn = get_connection()
                        try:
                            cur = conn.cursor()
                            cur.execute("""
                                INSERT INTO products(product_name,category_id,purchase_price,
                                                     selling_price,stock,min_stock)
                                VALUES(?,?,?,?,?,?)
                            """,(name.strip(),cmap[category],purchase,selling,int(stock),int(minimum)))
                            pid = cur.lastrowid
                            if int(stock)>0:
                                log_stock_movement(cur,pid,"STOCK IN",int(stock),0,int(stock),"Opening stock")
                            conn.commit()
                            st.success("Product added.")
                            st.rerun()
                        except sqlite3.IntegrityError:
                            conn.rollback()
                            st.error("Could not add product. Check duplicate values.")
                        finally:
                            conn.close()

    with tab2:
        products = get_products()
        search = st.text_input("Search Product")
        if search:
            products = products[products["product_name"].str.contains(search,case=False,na=False)]
        show_table(products,"No products available.")

    with tab3:
        products = get_products()
        if products.empty:
            st.info("No products available.")
        else:
            pmap = make_options(products,"product_name")
            label = st.selectbox("Select Product",list(pmap.keys()))
            pid = pmap[label]
            row = products[products["id"]==pid].iloc[0]
            categories = get_categories()
            cmap = dict(zip(categories["category_name"],categories["id"]))
            category_names = list(cmap.keys())
            current_category = row["category"]
            if current_category not in category_names:
                st.warning("This product has an unavailable category. Select a valid category.")
                category_names = [current_category]+category_names
            with st.form("edit_product"):
                new_name = st.text_input("Product Name",str(row["product_name"]))
                new_category = st.selectbox("Category",category_names,
                    index=category_names.index(current_category))
                c1,c2 = st.columns(2)
                purchase = c1.number_input("Purchase Price",min_value=0.0,value=float(row["purchase_price"]))
                selling = c2.number_input("Selling Price",min_value=0.0,value=float(row["selling_price"]))
                c3,c4 = st.columns(2)
                stock = c3.number_input("Stock",min_value=0,value=int(row["stock"]))
                minimum = c4.number_input("Minimum Stock",min_value=0,value=int(row["min_stock"]))
                save = st.form_submit_button("Update Product")
                if save:
                    if not new_name.strip():
                        st.error("Product name is required.")
                    elif new_category not in cmap:
                        st.error("Select a valid category.")
                    else:
                        conn = get_connection()
                        try:
                            cur = conn.cursor()
                            cur.execute("SELECT stock FROM products WHERE id=?",(pid,))
                            old = int(cur.fetchone()["stock"])
                            cur.execute("""
                                UPDATE products SET product_name=?,category_id=?,purchase_price=?,
                                    selling_price=?,stock=?,min_stock=? WHERE id=?
                            """,(new_name.strip(),cmap[new_category],purchase,selling,int(stock),int(minimum),pid))
                            if int(stock)!=old:
                                log_stock_movement(cur,pid,"ADJUSTMENT IN" if int(stock)>old else "ADJUSTMENT OUT",
                                    abs(int(stock)-old),old,int(stock),"Product edit stock adjustment")
                            conn.commit()
                            st.success("Product updated.")
                            st.rerun()
                        except Exception as error:
                            conn.rollback()
                            st.error(f"Update failed: {error}")
                        finally:
                            conn.close()
            if st.button("Delete Selected Product",key="delete_product"):
                try:
                    execute_query("DELETE FROM products WHERE id=?",(pid,))
                    st.success("Product deleted.")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("Product is linked to sales or purchases.")


    with tab4:
        st.subheader("Import Products from Excel / CSV")
        st.caption("Upload a .xlsx, .xls, or .csv file. Product categories must already exist in RetailPro.")

        template_columns = [
            "Product Name", "Category", "Purchase Price", "Selling Price", "Stock", "Minimum Stock"
        ]
        categories_for_template = get_categories()
        example_category = (
            str(categories_for_template.iloc[0]["category_name"])
            if not categories_for_template.empty else "Create a category first"
        )
        # Ten ready-to-edit sample rows. Use categories that already exist
        # in this RetailPro database so the template can be imported directly.
        available_categories = (
            categories_for_template["category_name"].astype(str).tolist()
            if not categories_for_template.empty else [example_category]
        )
        sample_products = [
            ("Rice 1 kg", 55, 65, 50, 10),
            ("Wheat Flour 1 kg", 38, 45, 40, 8),
            ("Sugar 1 kg", 42, 48, 35, 7),
            ("Cooking Oil 1 L", 115, 130, 25, 5),
            ("Bath Soap", 28, 35, 60, 12),
            ("Shampoo 180 ml", 95, 110, 20, 5),
            ("Notebook", 35, 45, 40, 10),
            ("Ball Pen", 8, 10, 100, 20),
            ("LED Bulb 9W", 75, 90, 30, 6),
            ("USB Cable", 90, 120, 15, 3),
        ]
        template_df = pd.DataFrame([
            {
                "Product Name": product_name,
                "Category": available_categories[index % len(available_categories)],
                "Purchase Price": purchase_price,
                "Selling Price": selling_price,
                "Stock": stock,
                "Minimum Stock": minimum_stock,
            }
            for index, (product_name, purchase_price, selling_price, stock, minimum_stock)
            in enumerate(sample_products)
        ], columns=template_columns)

        template_csv = template_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "Download CSV Template", data=template_csv,
            file_name="retailpro_product_template.csv", mime="text/csv",
            key="download_product_csv_template"
        )
        template_xlsx_buffer = io.BytesIO()
        with pd.ExcelWriter(template_xlsx_buffer, engine="openpyxl") as writer:
            template_df.to_excel(writer, index=False, sheet_name="Products")
        st.download_button(
            "Download Excel Template", data=template_xlsx_buffer.getvalue(),
            file_name="retailpro_product_template.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_product_xlsx_template"
        )

        uploaded_products_file = st.file_uploader(
            "Choose Product File", type=["csv", "xlsx", "xls"],
            key="bulk_product_upload"
        )

        if uploaded_products_file is not None:
            try:
                file_name_lower = uploaded_products_file.name.lower()
                if file_name_lower.endswith(".csv"):
                    import_df = pd.read_csv(uploaded_products_file)
                else:
                    import_df = pd.read_excel(uploaded_products_file)

                import_df.columns = [str(column).strip() for column in import_df.columns]
                missing_columns = [column for column in template_columns if column not in import_df.columns]

                if missing_columns:
                    st.error("Missing columns: " + ", ".join(missing_columns))
                    st.info("Use the downloadable template and keep the column names unchanged.")
                elif import_df.empty:
                    st.warning("The uploaded file has no product rows.")
                else:
                    existing_products = get_products()
                    existing_names = set()
                    if not existing_products.empty:
                        existing_names = {
                            str(value).strip().casefold()
                            for value in existing_products["product_name"].dropna().tolist()
                        }

                    category_df = get_categories()
                    category_lookup = {
                        str(row["category_name"]).strip().casefold(): int(row["id"])
                        for _, row in category_df.iterrows()
                    }
                    seen_upload_names = set()
                    preview_records = []
                    valid_records = []

                    for row_number, (_, source_row) in enumerate(import_df.iterrows(), start=2):
                        product_name = "" if pd.isna(source_row["Product Name"]) else str(source_row["Product Name"]).strip()
                        category_name = "" if pd.isna(source_row["Category"]) else str(source_row["Category"]).strip()
                        reasons = []

                        if not product_name:
                            reasons.append("Product Name is required")
                        name_key = product_name.casefold()
                        if product_name and name_key in existing_names:
                            reasons.append("Product already exists in RetailPro")
                        if product_name and name_key in seen_upload_names:
                            reasons.append("Duplicate product name in uploaded file")
                        if product_name:
                            seen_upload_names.add(name_key)

                        category_key = category_name.casefold()
                        if not category_name:
                            reasons.append("Category is required")
                        elif category_key not in category_lookup:
                            reasons.append(f"Category '{category_name}' does not exist")

                        numeric_values = {}
                        for column in ["Purchase Price", "Selling Price", "Stock", "Minimum Stock"]:
                            value = pd.to_numeric(source_row[column], errors="coerce")
                            if pd.isna(value):
                                reasons.append(f"{column} must be a number")
                            elif float(value) < 0:
                                reasons.append(f"{column} cannot be negative")
                            elif column in ["Stock", "Minimum Stock"] and not float(value).is_integer():
                                reasons.append(f"{column} must be a whole number")
                            else:
                                numeric_values[column] = float(value)

                        status = "Valid" if not reasons else "Skipped"
                        preview_records.append({
                            "Excel Row": row_number,
                            "Product Name": product_name,
                            "Category": category_name,
                            "Purchase Price": source_row["Purchase Price"],
                            "Selling Price": source_row["Selling Price"],
                            "Stock": source_row["Stock"],
                            "Minimum Stock": source_row["Minimum Stock"],
                            "Status": status,
                            "Reason": "; ".join(reasons) if reasons else "Ready to import"
                        })

                        if not reasons:
                            valid_records.append({
                                "product_name": product_name,
                                "category_id": category_lookup[category_key],
                                "purchase_price": numeric_values["Purchase Price"],
                                "selling_price": numeric_values["Selling Price"],
                                "stock": int(numeric_values["Stock"]),
                                "min_stock": int(numeric_values["Minimum Stock"])
                            })

                    preview_df = pd.DataFrame(preview_records)
                    valid_count = len(valid_records)
                    skipped_count = len(preview_df) - valid_count
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Total Rows", len(preview_df))
                    c2.metric("Ready to Import", valid_count)
                    c3.metric("Skipped Rows", skipped_count)
                    st.markdown("**Import Preview**")
                    st.dataframe(preview_df, use_container_width=True, hide_index=True, height=500)

                    if valid_count:
                        if st.button("Import Valid Products", type="primary", key="run_bulk_product_import"):
                            conn = get_connection()
                            imported_count = 0
                            try:
                                cur = conn.cursor()
                                for product in valid_records:
                                    cur.execute("""
                                        INSERT INTO products(
                                            product_name, category_id, purchase_price,
                                            selling_price, stock, min_stock
                                        ) VALUES(?,?,?,?,?,?)
                                    """, (
                                        product["product_name"], product["category_id"],
                                        product["purchase_price"], product["selling_price"],
                                        product["stock"], product["min_stock"]
                                    ))
                                    product_id = cur.lastrowid
                                    if product["stock"] > 0:
                                        log_stock_movement(
                                            cur, product_id, "STOCK IN", product["stock"],
                                            0, product["stock"], "Bulk product import - opening stock"
                                        )
                                    imported_count += 1
                                conn.commit()
                                st.success(f"Successfully imported {imported_count} products.")
                                if skipped_count:
                                    st.warning(f"{skipped_count} rows were skipped. Check the preview reasons above.")
                                st.rerun()
                            except Exception as error:
                                conn.rollback()
                                st.error(f"Import failed. No products were imported. Error: {error}")
                            finally:
                                conn.close()
                    else:
                        st.warning("There are no valid rows to import. Correct the skipped rows and upload again.")

            except Exception as error:
                st.error(f"Could not read the uploaded file: {error}")
                st.info("Check that the file is a valid CSV or Excel workbook and is not password-protected.")


# =========================================================
# CATEGORY MANAGEMENT
# =========================================================

elif selected_page == "Category Management":
    require_admin()
    page_header("Category Management")
    tab1,tab2 = st.tabs(["Add Category","Manage Categories"])
    with tab1:
        with st.form("category_add"):
            name = st.text_input("Category Name")
            submit = st.form_submit_button("Add Category")
            if submit:
                if not name.strip():
                    st.error("Category name is required.")
                else:
                    try:
                        execute_query("INSERT INTO categories(category_name) VALUES(?)",(name.strip(),))
                        st.success("Category added.")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Category already exists.")
    with tab2:
        categories = get_categories()
        show_table(categories,"No categories available.")
        if not categories.empty:
            cmap = make_options(categories,"category_name")
            label = st.selectbox("Select Category",list(cmap.keys()))
            cid = cmap[label]
            old_name = categories[categories["id"]==cid].iloc[0]["category_name"]
            new_name = st.text_input("New Name",value=old_name)
            c1,c2 = st.columns(2)
            if c1.button("Update Category"):
                if not new_name.strip():
                    st.error("Category name is required.")
                else:
                    try:
                        execute_query("UPDATE categories SET category_name=? WHERE id=?",(new_name.strip(),cid))
                        st.success("Category updated.")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Category name already exists.")
            if c2.button("Delete Category"):
                try:
                    execute_query("DELETE FROM categories WHERE id=?",(cid,))
                    st.success("Category deleted.")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("Category is linked to products.")


# =========================================================
# CUSTOMER MANAGEMENT
# =========================================================

elif selected_page == "Customer Management":
    page_header("Customer Management")
    tab1,tab2,tab3 = st.tabs(["Add Customer","Customer List","Purchase History"])
    with tab1:
        with st.form("customer_add"):
            name = st.text_input("Customer Name")
            phone = st.text_input("Phone")
            email = st.text_input("Email")
            address = st.text_area("Address")
            submit = st.form_submit_button("Add Customer")
            if submit:
                if not name.strip():
                    st.error("Customer name is required.")
                elif phone and not phone.isdigit():
                    st.error("Phone must contain digits only.")
                else:
                    execute_query("""
                        INSERT INTO customers(customer_name,phone,email,address)
                        VALUES(?,?,?,?)
                    """,(name.strip(),phone.strip(),email.strip(),address.strip()))
                    st.success("Customer added.")
                    st.rerun()
    with tab2:
        customers = get_customers()
        search = st.text_input("Search Customer")
        filtered = customers
        if search:
            filtered = customers[customers["customer_name"].str.contains(search,case=False,na=False)]
        show_table(filtered,"No customers available.")
        if not customers.empty:
            cmap = make_options(customers,"customer_name")
            label = st.selectbox("Edit Customer",list(cmap.keys()))
            cid = cmap[label]
            row = customers[customers["id"]==cid].iloc[0]
            with st.form("customer_edit"):
                n = st.text_input("Name",str(row["customer_name"]))
                p = st.text_input("Phone",str(row["phone"] or ""))
                e = st.text_input("Email",str(row["email"] or ""))
                a = st.text_area("Address",str(row["address"] or ""))
                save = st.form_submit_button("Update Customer")
                if save:
                    if not n.strip():
                        st.error("Name is required.")
                    else:
                        execute_query("""
                            UPDATE customers SET customer_name=?,phone=?,email=?,address=? WHERE id=?
                        """,(n.strip(),p.strip(),e.strip(),a.strip(),cid))
                        st.success("Customer updated.")
                        st.rerun()
            if st.button("Delete Customer",key="delete_customer"):
                try:
                    execute_query("DELETE FROM customers WHERE id=?",(cid,))
                    st.success("Customer deleted.")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("Customer has sales records and cannot be deleted.")
    with tab3:
        customers = get_customers()
        if customers.empty:
            st.info("No customers found.")
        else:
            cmap = make_options(customers,"customer_name")
            label = st.selectbox("Choose Customer",list(cmap.keys()),key="customer_history")
            history = get_data("""
                SELECT id AS sale_id,total_amount,sale_date FROM sales
                WHERE customer_id=? ORDER BY id DESC
            """,(cmap[label],))
            show_table(history,"No purchase history found.")


# =========================================================
# SUPPLIER MANAGEMENT
# =========================================================

elif selected_page == "Supplier Management":
    require_admin()
    page_header("Supplier Management")
    tab1,tab2 = st.tabs(["Add Supplier","Supplier List"])
    with tab1:
        with st.form("supplier_add"):
            name = st.text_input("Supplier Name")
            phone = st.text_input("Phone")
            email = st.text_input("Email")
            address = st.text_area("Address")
            submit = st.form_submit_button("Add Supplier")
            if submit:
                if not name.strip():
                    st.error("Supplier name is required.")
                else:
                    execute_query("""
                        INSERT INTO suppliers(supplier_name,phone,email,address)
                        VALUES(?,?,?,?)
                    """,(name.strip(),phone.strip(),email.strip(),address.strip()))
                    st.success("Supplier added.")
                    st.rerun()
    with tab2:
        suppliers = get_suppliers()
        show_table(suppliers,"No suppliers available.")
        if not suppliers.empty:
            smap = make_options(suppliers,"supplier_name")
            label = st.selectbox("Select Supplier",list(smap.keys()))
            sid = smap[label]
            row = suppliers[suppliers["id"]==sid].iloc[0]
            with st.form("supplier_edit"):
                n = st.text_input("Supplier Name",str(row["supplier_name"]))
                p = st.text_input("Phone",str(row["phone"] or ""))
                e = st.text_input("Email",str(row["email"] or ""))
                a = st.text_area("Address",str(row["address"] or ""))
                save = st.form_submit_button("Update Supplier")
                if save:
                    if not n.strip():
                        st.error("Supplier name is required.")
                    else:
                        execute_query("""
                            UPDATE suppliers SET supplier_name=?,phone=?,email=?,address=? WHERE id=?
                        """,(n.strip(),p.strip(),e.strip(),a.strip(),sid))
                        st.success("Supplier updated.")
                        st.rerun()
            if st.button("Delete Supplier",key="delete_supplier"):
                try:
                    execute_query("DELETE FROM suppliers WHERE id=?",(sid,))
                    st.success("Supplier deleted.")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("Supplier has purchase records.")



# =========================================================
# PURCHASE MANAGEMENT
# =========================================================

elif selected_page == "Purchase Management":
    require_admin()
    page_header("Purchase Management")
    tab1, tab2 = st.tabs(["New Purchase", "Purchase History"])

    with tab1:
        suppliers = get_suppliers()
        products = get_products()

        if suppliers.empty or products.empty:
            st.warning("Add suppliers and products first.")
        else:
            smap = make_options(suppliers, "supplier_name")
            pmap = make_options(products, "product_name")

            st.subheader("New Purchase")

            supplier_label = st.selectbox(
                "Supplier",
                list(smap.keys()),
                key="purchase_supplier"
            )

            purchase_date = st.date_input(
                "Purchase Date",
                date.today(),
                key="purchase_date"
            )

            line_count = st.number_input(
                "Number of Items",
                min_value=1,
                max_value=10,
                value=1,
                step=1,
                key="purchase_line_count"
            )

            items = []
            total = 0.0

            for i in range(int(line_count)):
                st.markdown(f"**Item {i + 1}**")

                c1, c2, c3 = st.columns(3)

                label = c1.selectbox(
                    "Product",
                    list(pmap.keys()),
                    key=f"purchase_product_{i}"
                )

                product_id = pmap[label]

                product_row = products[
                    products["id"] == product_id
                ].iloc[0]

                default_price = float(
                    product_row["purchase_price"] or 0
                )

                qty = c2.number_input(
                    "Quantity",
                    min_value=1,
                    value=1,
                    step=1,
                    key=f"purchase_qty_{i}"
                )

                price = c3.number_input(
                    "Unit Price (₹)",
                    min_value=0.0,
                    value=default_price,
                    step=1.0,
                    key=f"purchase_price_{i}_{product_id}"
                )

                subtotal = int(qty) * float(price)
                total += subtotal

                st.caption(
                    f"Item Subtotal: {money(subtotal)}"
                )

                items.append(
                    (product_id, int(qty), float(price))
                )

                st.divider()

            st.subheader(f"Purchase Total: {money(total)}")

            if st.button(
                "Save Purchase",
                type="primary",
                use_container_width=True,
                key="save_purchase"
            ):
                if not items:
                    st.error("Add at least one product.")
                else:
                    conn = get_connection()

                    try:
                        cur = conn.cursor()

                        cur.execute("""
                            INSERT INTO purchases
                            (supplier_id, total_amount, purchase_date)
                            VALUES (?, ?, ?)
                        """, (
                            smap[supplier_label],
                            total,
                            purchase_date.isoformat()
                        ))

                        purchase_id = cur.lastrowid

                        for pid, qty, price in items:
                            cur.execute("""
                                SELECT stock
                                FROM products
                                WHERE id = ?
                            """, (pid,))

                            product = cur.fetchone()

                            if product is None:
                                raise ValueError(
                                    f"Product ID {pid} not found."
                                )

                            previous_stock = int(product["stock"])
                            new_stock = previous_stock + qty

                            cur.execute("""
                                INSERT INTO purchase_items
                                (purchase_id, product_id, quantity,
                                 price, subtotal)
                                VALUES (?, ?, ?, ?, ?)
                            """, (
                                purchase_id,
                                pid,
                                qty,
                                price,
                                qty * price
                            ))

                            cur.execute("""
                                UPDATE products
                                SET stock = ?, purchase_price = ?
                                WHERE id = ?
                            """, (
                                new_stock,
                                price,
                                pid
                            ))

                            log_stock_movement(
                                cur,
                                pid,
                                "STOCK IN",
                                qty,
                                previous_stock,
                                new_stock,
                                f"Purchase #{purchase_id}"
                            )

                        conn.commit()

                        st.success(
                            f"Purchase #{purchase_id} saved. "
                            f"Total: {money(total)}"
                        )

                        st.rerun()

                    except Exception as error:
                        conn.rollback()
                        st.error(f"Purchase failed: {error}")

                    finally:
                        conn.close()

    with tab2:
        history = get_data("""
            SELECT
                pu.id AS purchase_id,
                s.supplier_name,
                pu.total_amount,
                pu.purchase_date
            FROM purchases pu
            LEFT JOIN suppliers s
                ON s.id = pu.supplier_id
            ORDER BY pu.id DESC
        """)

        show_table(history, "No purchase records.")

        if not history.empty:
            purchase_id = st.selectbox(
                "Purchase Details",
                history["purchase_id"].astype(int).tolist(),
                key="purchase_history_details"
            )

            details = get_data("""
                SELECT
                    p.product_name,
                    pi.quantity,
                    pi.price,
                    pi.subtotal
                FROM purchase_items pi
                JOIN products p
                    ON p.id = pi.product_id
                WHERE pi.purchase_id = ?
            """, (purchase_id,))

            show_table(details, "No items found for this purchase.")




# =========================================================
# SALES AND BILLING
# =========================================================

elif selected_page == "Sales & Billing":
    page_header("Sales & Billing")

    tab1, tab2, tab3 = st.tabs([
        "Create Bill", "Sales History", "Invoice Details"
    ])

    with tab1:
        customers = get_customers()
        products = get_products()

        if products.empty:
            st.warning("Add products first.")
        else:
            customer_options = {"Walk-in Customer": None}

            if not customers.empty:
                customer_options.update(
                    make_options(customers, "customer_name")
                )

            pmap = make_options(products, "product_name")

            customer_label = st.selectbox(
                "Customer",
                list(customer_options.keys()),
                key="sale_customer"
            )

            sale_date = st.date_input(
                "Sale Date",
                date.today(),
                key="sale_date"
            )

            line_count = st.number_input(
                "Number of Items",
                min_value=1,
                max_value=10,
                value=1,
                step=1,
                key="sale_line_count"
            )

            items = []
            total = 0.0

            for i in range(int(line_count)):
                st.markdown(f"**Item {i + 1}**")

                c1, c2, c3 = st.columns(3)

                label = c1.selectbox(
                    "Product",
                    list(pmap.keys()),
                    key=f"sale_product_{i}"
                )

                pid = pmap[label]

                product_row = products[
                    products["id"] == pid
                ].iloc[0]

                default_price = float(
                    product_row["selling_price"] or 0
                )

                qty = c2.number_input(
                    "Quantity",
                    min_value=1,
                    value=1,
                    step=1,
                    key=f"sale_qty_{i}"
                )

                price = c3.number_input(
                    "Selling Price (₹)",
                    min_value=0.0,
                    value=default_price,
                    step=1.0,
                    key=f"sale_price_{i}_{pid}"
                )

                subtotal = int(qty) * float(price)
                total += subtotal

                st.caption(
                    f"Item Subtotal: {money(subtotal)}"
                )

                items.append((pid, int(qty), float(price)))

                st.divider()

            st.subheader(f"Grand Total: {money(total)}")

            if st.button(
                "Save Bill",
                type="primary",
                use_container_width=True,
                key="save_sales_bill"
            ):
                requested = {}

                for pid, qty, _ in items:
                    requested[pid] = requested.get(pid, 0) + qty

                conn = get_connection()

                try:
                    cur = conn.cursor()

                    for pid, qty in requested.items():
                        cur.execute("""
                            SELECT product_name, stock
                            FROM products
                            WHERE id = ?
                        """, (pid,))

                        product = cur.fetchone()

                        if product is None or int(product["stock"]) < qty:
                            pname = (
                                product["product_name"]
                                if product else str(pid)
                            )
                            raise ValueError(
                                f"Insufficient stock for {pname}."
                            )

                    cur.execute("""
                        INSERT INTO sales
                        (customer_id, total_amount, sale_date)
                        VALUES (?, ?, ?)
                    """, (
                        customer_options[customer_label],
                        total,
                        sale_date.isoformat()
                    ))

                    sale_id = cur.lastrowid

                    for pid, qty, price in items:
                        cur.execute("""
                            INSERT INTO sale_items
                            (sale_id, product_id, quantity, price, subtotal)
                            VALUES (?, ?, ?, ?, ?)
                        """, (
                            sale_id, pid, qty, price, qty * price
                        ))

                    for pid, qty in requested.items():
                        cur.execute("""
                            SELECT stock FROM products WHERE id = ?
                        """, (pid,))

                        previous = int(cur.fetchone()["stock"])
                        new_stock = previous - qty

                        cur.execute("""
                            UPDATE products
                            SET stock = stock - ?
                            WHERE id = ? AND stock >= ?
                        """, (qty, pid, qty))

                        if cur.rowcount != 1:
                            raise ValueError(
                                "Stock changed. Please try again."
                            )

                        log_stock_movement(
                            cur,
                            pid,
                            "STOCK OUT",
                            qty,
                            previous,
                            new_stock,
                            f"Sale #{sale_id}"
                        )

                    conn.commit()

                    st.session_state["last_sale_id"] = sale_id

                    st.success(
                        f"Bill #{sale_id} saved. Total: {money(total)}"
                    )

                    st.rerun()

                except Exception as error:
                    conn.rollback()
                    st.error(f"Bill failed: {error}")

                finally:
                    conn.close()

            last_id = st.session_state.get("last_sale_id")

            if last_id:
                pdf_data = make_invoice_pdf(last_id)

                if pdf_data:
                    st.download_button(
                        "Download Last Invoice PDF",
                        data=pdf_data,
                        file_name=f"RetailPro_Invoice_{last_id}.pdf",
                        mime="application/pdf"
                    )

    with tab2:
        history = get_data("""
            SELECT
                s.id AS invoice_id,
                COALESCE(c.customer_name, 'Walk-in Customer') AS customer,
                s.total_amount,
                s.sale_date
            FROM sales s
            LEFT JOIN customers c ON c.id = s.customer_id
            ORDER BY s.id DESC
        """)

        show_table(history, "No sales records.")

    with tab3:
        sales = get_data("SELECT id FROM sales ORDER BY id DESC")

        if sales.empty:
            st.info("No invoices available.")
        else:
            sale_id = st.selectbox(
                "Select Invoice",
                sales["id"].astype(int).tolist(),
                key="invoice_details_select"
            )

            details = get_data("""
                SELECT
                    p.product_name,
                    si.quantity,
                    si.price,
                    si.subtotal
                FROM sale_items si
                JOIN products p ON p.id = si.product_id
                WHERE si.sale_id = ?
            """, (sale_id,))

            show_table(details, "No invoice items.")

            sale = get_data(
                "SELECT * FROM sales WHERE id = ?",
                (sale_id,)
            )

            if not sale.empty:
                st.subheader(
                    f"Grand Total: {money(sale.iloc[0]['total_amount'])}"
                )

            pdf_data = make_invoice_pdf(sale_id)

            if pdf_data:
                st.download_button(
                    "Download Invoice PDF",
                    data=pdf_data,
                    file_name=f"RetailPro_Invoice_{sale_id}.pdf",
                    mime="application/pdf",
                    key=f"invoice_{sale_id}"
                )


# =========================================================
# INVENTORY MANAGEMENT
# =========================================================

elif selected_page == "Inventory Management":
    page_header("Advanced Inventory Management","Stock control, movement history and inventory valuation")
    products = get_products()
    if products.empty:
        st.warning("No products available. Add products first.")
    else:
        total_units = int(products["stock"].sum())
        stock_cost = (products["stock"]*products["purchase_price"]).sum()
        stock_selling = (products["stock"]*products["selling_price"]).sum()
        low_stock = products[(products["stock"]>0)&(products["stock"]<=products["min_stock"])]
        out_of_stock = products[products["stock"]<=0]
        cols = st.columns(4)
        for col,label,value in zip(cols,["Total Stock Units","Inventory Cost Value","Low Stock Products","Out of Stock"],
                                   [total_units,money(stock_cost),len(low_stock),len(out_of_stock)]):
            col.metric(label,value)
        st.divider()
        c1,c2 = st.columns(2)
        with c1:
            st.markdown("**Low Stock Products**")
            show_table(low_stock[["product_name","stock","min_stock"]],"No low-stock products.")
        with c2:
            st.markdown("**Out of Stock Products**")
            show_table(out_of_stock[["product_name","stock","min_stock"]],"No out-of-stock products.")

        st.divider()
        tab1,tab2,tab3,tab4 = st.tabs(["Stock In","Stock Out","Stock Adjustment","Movement History"])
        product_map = make_options(products,"product_name")

        with tab1:
            with st.form("stock_in_form"):
                label = st.selectbox("Select Product",list(product_map.keys()),key="stock_in_product")
                qty = st.number_input("Quantity to Add",min_value=1,value=1,step=1)
                reason = st.text_input("Reason",placeholder="Example: New stock received")
                submit = st.form_submit_button("Add Stock")
                if submit:
                    if not reason.strip():
                        st.error("Please enter a reason.")
                    else:
                        try:
                            update_stock(product_map[label],"STOCK IN",int(qty),reason.strip())
                            st.success("Stock added successfully.")
                            st.rerun()
                        except Exception as error:
                            st.error(str(error))

        with tab2:
            with st.form("stock_out_form"):
                label = st.selectbox("Select Product",list(product_map.keys()),key="stock_out_product")
                qty = st.number_input("Quantity to Remove",min_value=1,value=1,step=1)
                reason = st.text_input("Reason",placeholder="Example: Damaged or internal use")
                submit = st.form_submit_button("Remove Stock")
                if submit:
                    if not reason.strip():
                        st.error("Please enter a reason.")
                    else:
                        try:
                            update_stock(product_map[label],"STOCK OUT",int(qty),reason.strip())
                            st.success("Stock removed successfully.")
                            st.rerun()
                        except Exception as error:
                            st.error(str(error))

        with tab3:
            if not is_admin():
                st.info("Manual stock adjustment is Admin only.")
            else:
                with st.form("stock_adjustment_form"):
                    label = st.selectbox("Select Product",list(product_map.keys()),key="adjust_product")
                    pid = product_map[label]
                    current = int(products[products["id"]==pid].iloc[0]["stock"])
                    st.info(f"Current system stock: {current}")
                    new_stock = st.number_input("Actual Stock Quantity",min_value=0,value=current,step=1)
                    reason = st.text_input("Adjustment Reason",placeholder="Example: Physical stock count")
                    submit = st.form_submit_button("Save Adjustment")
                    if submit:
                        if not reason.strip():
                            st.error("Adjustment reason is required.")
                        elif int(new_stock)==current:
                            st.info("No stock change required.")
                        else:
                            conn = get_connection()
                            try:
                                cur = conn.cursor()
                                cur.execute("UPDATE products SET stock=? WHERE id=? AND stock=?",
                                            (int(new_stock),pid,current))
                                if cur.rowcount != 1:
                                    raise ValueError("Stock changed. Refresh and try again.")
                                log_stock_movement(cur,pid,
                                    "ADJUSTMENT IN" if int(new_stock)>current else "ADJUSTMENT OUT",
                                    abs(int(new_stock)-current),current,int(new_stock),reason.strip())
                                conn.commit()
                                st.success("Stock adjustment saved.")
                                st.rerun()
                            except Exception as error:
                                conn.rollback()
                                st.error(str(error))
                            finally:
                                conn.close()

        with tab4:
            movement_history = get_data("""
                SELECT sm.id,sm.product_id,p.product_name,sm.movement_type,sm.quantity,
                       sm.previous_stock,sm.new_stock,sm.reason,sm.created_at
                FROM stock_movements sm JOIN products p ON p.id=sm.product_id
                ORDER BY sm.id DESC
            """)
            if movement_history.empty:
                st.info("No stock movements recorded yet.")
            else:
                options = {"All Products":None,**product_map}
                selected_filter = st.selectbox("Filter Product",list(options.keys()))
                if selected_filter != "All Products":
                    selected_pid = options[selected_filter]
                    movement_history = movement_history[
                        movement_history["product_id"]==selected_pid
                    ]
                st.dataframe(movement_history.drop(columns=["product_id"]),
                             use_container_width=True,hide_index=True)
                st.download_button("Download Movement History CSV",
                    data=movement_history.to_csv(index=False).encode("utf-8"),
                    file_name="retailpro_stock_movement.csv",mime="text/csv")

        st.divider()
        st.subheader("Complete Inventory")
        inventory = get_products()
        inventory["cost_value"] = inventory["stock"]*inventory["purchase_price"]
        inventory["selling_value"] = inventory["stock"]*inventory["selling_price"]
        st.dataframe(inventory[["product_name","category","stock","min_stock",
            "purchase_price","selling_price","cost_value","selling_value"]],
            use_container_width=True,hide_index=True)
        st.download_button("Export Complete Inventory CSV",
            data=inventory.to_csv(index=False).encode("utf-8"),
            file_name="retailpro_inventory.csv",mime="text/csv")
        c1,c2 = st.columns(2)
        c1.metric("Cost Value",money(stock_cost))
        c2.metric("Potential Selling Value",money(stock_selling))


# =========================================================
# EXPENSE MANAGEMENT
# =========================================================

elif selected_page == "Expense Management":
    require_admin()
    page_header("Advanced Expense Management","Track expenses, manage budgets and monitor spending")
    categories = get_expense_categories()
    if categories.empty:
        st.warning("No expense categories found. Check that database.py created expense_categories.")
    else:
        category_map = {r["category_name"]:int(r["id"]) for _,r in categories.iterrows()}
        tab1,tab2,tab3,tab4 = st.tabs(["Add Expense","Expense Records","Monthly Budgets","Analytics"])

        with tab1:
            with st.form("advanced_expense_form"):
                expense_name = st.text_input("Expense Name")
                c1,c2 = st.columns(2)
                amount = c1.number_input("Amount (₹)",min_value=0.01,value=1.0,step=10.0)
                expense_date = c2.date_input("Expense Date",date.today())
                category_name = st.selectbox("Expense Category",list(category_map.keys()))
                notes = st.text_area("Notes / Description",placeholder="Add additional details...")
                submit = st.form_submit_button("Save Expense")
                if submit:
                    if not expense_name.strip():
                        st.error("Expense name is required.")
                    else:
                        execute_query("""
                            INSERT INTO expenses(expense_name,amount,expense_date,category_id,notes)
                            VALUES(?,?,?,?,?)
                        """,(expense_name.strip(),float(amount),expense_date.isoformat(),
                              category_map[category_name],notes.strip()))
                        st.success("Expense saved successfully.")
                        st.rerun()

        with tab2:
            expenses = get_data("""
                SELECT e.id,e.expense_name,e.amount,e.expense_date,e.category_id,
                       COALESCE(ec.category_name,'Uncategorized') AS category,
                       COALESCE(e.notes,'') AS notes
                FROM expenses e LEFT JOIN expense_categories ec ON ec.id=e.category_id
                ORDER BY e.expense_date DESC,e.id DESC
            """)
            if expenses.empty:
                st.info("No expense records found.")
            else:
                search = st.text_input("Search Expense",key="expense_search")
                filtered = expenses
                if search:
                    filtered = expenses[
                        expenses["expense_name"].str.contains(search,case=False,na=False) |
                        expenses["category"].str.contains(search,case=False,na=False)
                    ]
                st.dataframe(filtered.drop(columns=["category_id"]),use_container_width=True,hide_index=True)
                st.metric("Total Recorded Expenses",money(expenses["amount"].sum()))
                st.download_button("Export Expenses CSV",
                    data=expenses.drop(columns=["category_id"]).to_csv(index=False).encode("utf-8"),
                    file_name="retailpro_expenses.csv",mime="text/csv")
                st.divider()
                st.subheader("Edit / Delete Expense")
                exp_options = {f"#{int(r['id'])} - {r['expense_name']} ({money(r['amount'])})":int(r["id"])
                               for _,r in expenses.iterrows()}
                selected = st.selectbox("Select Expense",list(exp_options.keys()))
                expense_id = exp_options[selected]
                row = expenses[expenses["id"]==expense_id].iloc[0]
                try:
                    old_date = date.fromisoformat(str(row["expense_date"])[:10])
                except (ValueError,TypeError):
                    old_date = date.today()
                category_names = list(category_map.keys())
                current_category = row["category"]
                if current_category not in category_names:
                    category_names.append(current_category)
                with st.form("edit_expense_form"):
                    edit_name = st.text_input("Expense Name",str(row["expense_name"]))
                    edit_amount = st.number_input("Amount (₹)",min_value=0.01,
                        value=max(float(row["amount"]),0.01),step=10.0)
                    edit_date = st.date_input("Expense Date",old_date)
                    edit_category = st.selectbox("Category",category_names,
                        index=category_names.index(current_category))
                    edit_notes = st.text_area("Notes",str(row["notes"] or ""))
                    save = st.form_submit_button("Update Expense")
                    if save:
                        if not edit_name.strip():
                            st.error("Expense name is required.")
                        elif edit_category not in category_map:
                            st.error("Select a valid expense category.")
                        else:
                            execute_query("""
                                UPDATE expenses SET expense_name=?,amount=?,expense_date=?,
                                    category_id=?,notes=? WHERE id=?
                            """,(edit_name.strip(),float(edit_amount),edit_date.isoformat(),
                                  category_map[edit_category],edit_notes.strip(),expense_id))
                            st.success("Expense updated.")
                            st.rerun()
                if st.button("Delete Selected Expense",key="delete_selected_expense"):
                    execute_query("DELETE FROM expenses WHERE id=?",(expense_id,))
                    st.success("Expense deleted.")
                    st.rerun()

        with tab3:
            selected_month = st.date_input("Budget Month",date.today().replace(day=1),
                                           key="budget_month").strftime("%Y-%m")
            month_expenses = get_data("""
                SELECT COALESCE(category_id,-1) AS category_id,SUM(amount) AS spent
                FROM expenses WHERE strftime('%Y-%m',expense_date)=? GROUP BY category_id
            """,(selected_month,))
            total_spent = float(month_expenses["spent"].sum()) if not month_expenses.empty else 0
            budgets = get_data("""
                SELECT id,category_id,month,budget_amount FROM expense_budgets WHERE month=?
            """,(selected_month,))
            overall_rows = budgets[budgets["category_id"].isna()]
            overall_budget = float(overall_rows.iloc[0]["budget_amount"]) if not overall_rows.empty else 0.0
            c1,c2 = st.columns(2)
            c1.metric("Total Spent This Month",money(total_spent))
            c2.metric("Overall Budget",money(overall_budget))
            with st.form("overall_budget_form"):
                new_overall = st.number_input("Set Overall Monthly Budget (₹)",
                    min_value=0.0,value=overall_budget,step=100.0)
                save = st.form_submit_button("Save Overall Budget")
                if save:
                    conn = get_connection()
                    try:
                        cur = conn.cursor()
                        cur.execute("SELECT id FROM expense_budgets WHERE category_id IS NULL AND month=? LIMIT 1",
                                    (selected_month,))
                        existing = cur.fetchone()
                        if existing:
                            cur.execute("UPDATE expense_budgets SET budget_amount=? WHERE id=?",
                                        (float(new_overall),existing["id"]))
                        else:
                            cur.execute("INSERT INTO expense_budgets(category_id,month,budget_amount) VALUES(NULL,?,?)",
                                        (selected_month,float(new_overall)))
                        conn.commit()
                        st.success("Overall budget saved.")
                        st.rerun()
                    except Exception as error:
                        conn.rollback()
                        st.error(f"Could not save budget: {error}")
                    finally:
                        conn.close()
            if overall_budget > 0:
                st.progress(min(total_spent/overall_budget,1.0))
                if total_spent > overall_budget:
                    st.error(f"Overall budget exceeded by {money(total_spent-overall_budget)}.")
                else:
                    st.success(f"Remaining overall budget: {money(overall_budget-total_spent)}")
            st.divider()
            st.subheader("Category-wise Budgets")
            budget_category = st.selectbox("Select Category for Budget",list(category_map.keys()))
            cid = category_map[budget_category]
            match = budgets[budgets["category_id"].notna() & (budgets["category_id"]==cid)]
            old_budget = float(match.iloc[0]["budget_amount"]) if not match.empty else 0.0
            with st.form("category_budget_form"):
                new_budget = st.number_input("Category Budget (₹)",min_value=0.0,value=old_budget,step=100.0)
                save = st.form_submit_button("Save Category Budget")
                if save:
                    conn = get_connection()
                    try:
                        cur = conn.cursor()
                        cur.execute("SELECT id FROM expense_budgets WHERE category_id=? AND month=?",(cid,selected_month))
                        existing = cur.fetchone()
                        if existing:
                            cur.execute("UPDATE expense_budgets SET budget_amount=? WHERE id=?",(float(new_budget),existing["id"]))
                        else:
                            cur.execute("INSERT INTO expense_budgets(category_id,month,budget_amount) VALUES(?,?,?)",
                                        (cid,selected_month,float(new_budget)))
                        conn.commit()
                        st.success("Category budget saved.")
                        st.rerun()
                    except Exception as error:
                        conn.rollback()
                        st.error(f"Could not save budget: {error}")
                    finally:
                        conn.close()
            st.divider()
            st.subheader("Budget Monitoring")
            spending = get_data("""
                SELECT ec.id AS category_id,ec.category_name,COALESCE(SUM(e.amount),0) AS spent
                FROM expense_categories ec LEFT JOIN expenses e
                  ON e.category_id=ec.id AND strftime('%Y-%m',e.expense_date)=?
                GROUP BY ec.id,ec.category_name ORDER BY ec.category_name
            """,(selected_month,))
            rows = []
            for _,r in spending.iterrows():
                cid = int(r["category_id"])
                spent = float(r["spent"])
                match = budgets[budgets["category_id"].notna() & (budgets["category_id"]==cid)]
                limit = float(match.iloc[0]["budget_amount"]) if not match.empty else 0.0
                remaining = limit-spent
                rows.append({"Category":r["category_name"],"Budget":limit,"Spent":spent,
                             "Remaining":remaining,
                             "Status":"Over Budget" if limit>0 and spent>limit else
                                      "Within Budget" if limit>0 else "Not Set"})
            budget_df = pd.DataFrame(rows)
            st.dataframe(budget_df,use_container_width=True,hide_index=True)
            for _,r in budget_df.iterrows():
                if r["Status"]=="Over Budget":
                    st.error(f"{r['Category']}: exceeded by {money(abs(r['Remaining']))}")

        with tab4:
            analytics_month = st.date_input("Analytics Month",date.today().replace(day=1),
                                            key="analytics_month").strftime("%Y-%m")
            monthly = get_data("""
                SELECT e.id,e.expense_name,e.amount,e.expense_date,
                       COALESCE(ec.category_name,'Uncategorized') AS category
                FROM expenses e LEFT JOIN expense_categories ec ON ec.id=e.category_id
                WHERE strftime('%Y-%m',e.expense_date)=? ORDER BY e.expense_date
            """,(analytics_month,))
            if monthly.empty:
                st.info("No expenses found for this month.")
            else:
                st.metric(f"Total Expenses - {analytics_month}",money(monthly["amount"].sum()))
                summary = monthly.groupby("category",as_index=False)["amount"].sum().sort_values("amount",ascending=False)
                c1,c2 = st.columns(2)
                with c1:
                    st.plotly_chart(style_chart(px.pie(summary,names="category",values="amount",
                                                       title="Expense Distribution by Category")),
                                    use_container_width=True)
                with c2:
                    st.plotly_chart(style_chart(px.bar(summary,x="category",y="amount",
                                                       title="Category-wise Expense")),
                                    use_container_width=True)
                daily = monthly.copy()
                daily["expense_date"] = pd.to_datetime(daily["expense_date"],errors="coerce")
                daily = daily.dropna(subset=["expense_date"])
                daily["Day"] = daily["expense_date"].dt.date
                daily = daily.groupby("Day",as_index=False)["amount"].sum()
                st.plotly_chart(style_chart(px.line(daily,x="Day",y="amount",markers=True,
                                                    title="Daily Expense Trend")),
                                use_container_width=True)
                st.download_button("Download Monthly Expense Report",
                    data=monthly.to_csv(index=False).encode("utf-8"),
                    file_name=f"retailpro_expenses_{analytics_month}.csv",mime="text/csv")


# =========================================================
# REPORTS AND ANALYTICS
# =========================================================

elif selected_page == "Reports & Analytics":
    require_admin()
    page_header("Reports & Analytics")
    sales = get_data("SELECT * FROM sales")
    purchases = get_data("SELECT * FROM purchases")
    expenses = get_data("SELECT * FROM expenses")
    revenue = sales["total_amount"].sum() if not sales.empty else 0
    purchase_total = purchases["total_amount"].sum() if not purchases.empty else 0
    expense_total = expenses["amount"].sum() if not expenses.empty else 0
    cols = st.columns(4)
    for col,label,value in zip(cols,["Sales","Purchases","Expenses","Estimated Result"],
                               [money(revenue),money(purchase_total),money(expense_total),
                                money(revenue-purchase_total-expense_total)]):
        col.metric(label,value)
    st.caption("Estimated Result is not a formal accounting profit calculation.")
    if not sales.empty:
        chart = sales.copy()
        chart["sale_date"] = pd.to_datetime(chart["sale_date"],errors="coerce")
        chart = chart.dropna(subset=["sale_date"])
        if not chart.empty:
            chart["Month"] = chart["sale_date"].dt.to_period("M").astype(str)
            monthly = chart.groupby("Month",as_index=False)["total_amount"].sum()
            st.plotly_chart(style_chart(px.bar(monthly,x="Month",y="total_amount",
                                               title="Monthly Sales")),use_container_width=True)
    best = get_data("""
        SELECT p.product_name,SUM(si.quantity) AS units_sold,SUM(si.subtotal) AS sales_value
        FROM sale_items si JOIN products p ON p.id=si.product_id
        GROUP BY p.id ORDER BY units_sold DESC LIMIT 10
    """)
    st.subheader("Best Selling Products")
    show_table(best,"No product sales found.")
    for df,label,filename in [
        (sales,"Sales","retailpro_sales.csv"),
        (purchases,"Purchases","retailpro_purchases.csv"),
        (expenses,"Expenses","retailpro_expenses.csv")
    ]:
        if not df.empty:
            st.download_button(f"Download {label} CSV",
                data=df.to_csv(index=False).encode("utf-8"),
                file_name=filename,mime="text/csv",key=f"export_{label}")


# =========================================================
# USER MANAGEMENT
# =========================================================

elif selected_page == "User Management":
    require_admin()
    page_header("User Management")
    users = get_data("SELECT id,name,email,role,created_at FROM users ORDER BY id DESC")
    show_table(users,"No user accounts found.")
    if not users.empty:
        options = {f"{r['name']} ({r['email']})":int(r["id"]) for _,r in users.iterrows()}
        selected = st.selectbox("Select Account",list(options.keys()))
        uid = options[selected]
        row = users[users["id"]==uid].iloc[0]
        role = st.selectbox("Account Role",["user","admin"],
                            index=0 if str(row["role"]).lower()=="user" else 1)
        if st.button("Update Role"):
            if uid == current_user().get("id") and role != "admin":
                st.error("You cannot remove your own Admin role.")
            else:
                execute_query("UPDATE users SET role=? WHERE id=?",(role,uid))
                st.success("Role updated.")
                st.rerun()


# =========================================================
# PROFILE AND SETTINGS
# =========================================================

elif selected_page == "Profile & Settings":
    page_header("Profile & Settings")
    user = current_user()
    c1,c2 = st.columns(2)
    c1.metric("Account Name",user.get("name","User"))
    c2.metric("Account Role",str(user.get("role","user")).upper())
    st.write(f"**Email:** {user.get('email','-')}")
    st.write(f"**User ID:** {user.get('id','-')}")
    st.divider()
    st.subheader("Application Information")
    st.write("Application: RetailPro")
    st.write("Version: 1.2")
    st.write("Database: SQLite")
    st.write("Theme: Cream, White & Gold")
    st.info("Password recovery and OTP account features are available through the Login module.")
