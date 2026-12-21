<p align="center">
  <img src="RetailPro SmartRetail Management Banner.png" width="100%" alt="RetailPro Banner">
</p>

# 🛍️ SmartRetail Management System (RetailPro)

A smart and user-friendly Retail Management System built using **Python, Streamlit, and SQLite**.

RetailPro helps manage retail business operations through a centralized dashboard with inventory, sales, purchases, expenses, customer management, and business analytics.

## 🚀 Features

- **Dashboard:** Overview of important business activities and statistics.
- **Product Management:** Manage products, prices, and stock.
- **Category Management:** Organize products into categories.
- **Customer Management:** Maintain customer information.
- **Supplier Management:** Manage supplier records.
- **Purchase Management:** Record purchases and update inventory.
- **Sales & Billing:** Manage sales transactions and generate invoices.
- **Inventory Management:** Monitor stock levels and low-stock products.
- **Expense Management:** Track expenses and manage budgets.
- **Reports & Analytics:** Analyze business performance through charts and reports.
- **Bulk Import:** Import product data using CSV and Excel files.
- **User Management:** Manage application users and access.
- **Authentication:** Login and password recovery features.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Core programming language |
| Streamlit | Web application interface |
| SQLite | Database management |
| Pandas | Data processing |
| Plotly | Interactive charts |
| ReportLab | PDF invoice generation |
| OpenPyXL | Excel file handling |

## 📁 Project Structure

```text
SmartRetail-Management/
│
├── app.py
├── database.py
├── login.py
├── requirements.txt
├── .gitignore
│
├── .streamlit/
│   └── secrets.toml
│
└── retailpro.db
```

*Note: The database and secrets file are created/maintained locally and are not included in the public repository.*

## ⚙️ Installation & Setup

### 1. Clone the Repository

```bash
git clone https://github.com/Sahil-Tanti/SmartRetail-Management.git
```

### 2. Open the Project Folder

```bash
cd SmartRetail-Management
```

### 3. Create a Virtual Environment

```bash
python -m venv .venv
```

### 4. Activate the Environment

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

### 5. Install Dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure Secrets

Create a local `.streamlit/secrets.toml` file and configure the required settings using the structure from your own secure configuration.

**Never upload passwords, email credentials, OTP secrets, or private keys to GitHub.**

### 7. Run the Application

```bash
python -m streamlit run app.py
```

The application will open in your browser.

## 🔐 Security

- Sensitive configuration files are excluded using `.gitignore`.
- Local database files are excluded from the public repository.
- Virtual environments and private invoice files are not tracked.

## 👨‍💻 Developer

**Sahil Tanti**

GitHub: [@Sahil-Tanti](https://github.com/Sahil-Tanti)

Project: [SmartRetail-Management](https://github.com/Sahil-Tanti/SmartRetail-Management)

---

⭐ If you find this project interesting, consider giving it a star!

**Built with Python & Streamlit.**
