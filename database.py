
import sqlite3

DB_NAME = "retailpro.db"


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_connection():
    conn = sqlite3.connect(
        DB_NAME,
        check_same_thread=False
    )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# ==========================================
# CREATE DATABASE TABLES
# ==========================================

def create_tables():

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.executescript("""

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_name TEXT UNIQUE NOT NULL
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_name TEXT NOT NULL,
            category_id INTEGER,
            purchase_price REAL DEFAULT 0,
            selling_price REAL DEFAULT 0,
            stock INTEGER DEFAULT 0,
            min_stock INTEGER DEFAULT 5,
            FOREIGN KEY (category_id)
                REFERENCES categories(id)
        );

        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            address TEXT
        );

        CREATE TABLE IF NOT EXISTS suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            address TEXT
        );

        CREATE TABLE IF NOT EXISTS purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER,
            total_amount REAL DEFAULT 0,
            purchase_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (supplier_id)
                REFERENCES suppliers(id)
        );

        CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            total_amount REAL DEFAULT 0,
            sale_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id)
                REFERENCES customers(id)
        );

        CREATE TABLE IF NOT EXISTS sale_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER,
            product_id INTEGER,
            quantity INTEGER,
            price REAL,
            subtotal REAL,
            FOREIGN KEY (sale_id)
                REFERENCES sales(id),
            FOREIGN KEY (product_id)
                REFERENCES products(id)
        );

        CREATE TABLE IF NOT EXISTS purchase_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            purchase_id INTEGER,
            product_id INTEGER,
            quantity INTEGER,
            price REAL,
            subtotal REAL,
            FOREIGN KEY (purchase_id)
                REFERENCES purchases(id),
            FOREIGN KEY (product_id)
                REFERENCES products(id)
        );

        CREATE TABLE IF NOT EXISTS expense_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_name TEXT UNIQUE NOT NULL
        );

        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            expense_name TEXT NOT NULL,
            amount REAL NOT NULL,
            expense_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            category_id INTEGER,
            notes TEXT DEFAULT '',
            FOREIGN KEY (category_id)
                REFERENCES expense_categories(id)
        );

        CREATE TABLE IF NOT EXISTS expense_budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER,
            month TEXT NOT NULL,
            budget_amount REAL NOT NULL,
            UNIQUE (category_id, month),
            FOREIGN KEY (category_id)
                REFERENCES expense_categories(id)
        );

        CREATE INDEX IF NOT EXISTS idx_products_category
        ON products(category_id);

        CREATE INDEX IF NOT EXISTS idx_sales_date
        ON sales(sale_date);

        CREATE INDEX IF NOT EXISTS idx_purchases_date
        ON purchases(purchase_date);

        CREATE INDEX IF NOT EXISTS idx_expenses_date
        ON expenses(expense_date);

        """)

        # Default expense categories
        default_categories = [
            "Rent",
            "Salary",
            "Electricity",
            "Transport",
            "Maintenance",
            "Food",
            "Other"
        ]

        for category in default_categories:
            cursor.execute(
                """
                INSERT OR IGNORE INTO expense_categories
                (category_name)
                VALUES (?)
                """,
                (category,)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================
# STANDALONE DATABASE INITIALIZATION
# ==========================================

if __name__ == "__main__":

    create_tables()

    print(
        "RetailPro SQLite Database Initialized Successfully!"
    )
