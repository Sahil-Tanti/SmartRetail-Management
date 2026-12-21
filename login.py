
import streamlit as st
import hashlib
import secrets
import smtplib
import hmac
import re
import time

from email.message import EmailMessage
from database import get_connection


# ==========================================
# CREAM + WHITE + GOLD THEME
# ==========================================

st.markdown("""
<style>
.stApp {
    background: #F5F1E8 !important;
    color: #29251F !important;
}

h1, h2, h3, h4, p, label,
.stMarkdown, .stCaption,
[data-testid="stWidgetLabel"] {
    color: #29251F !important;
}

div[data-baseweb="input"] > div,
div[data-baseweb="textarea"] > div {
    background: #FFFFFF !important;
    border: 1px solid #C6A45B !important;
    border-radius: 8px !important;
}

div[data-baseweb="input"] input,
div[data-baseweb="textarea"] textarea {
    background: #FFFFFF !important;
    color: #29251F !important;
    -webkit-text-fill-color: #29251F !important;
    caret-color: #29251F !important;
}

div[data-baseweb="input"] input::placeholder {
    color: #77716A !important;
    -webkit-text-fill-color: #77716A !important;
    opacity: 1 !important;
}

button[data-testid="stInputPasswordVisibilityButton"] {
    background: #FFFFFF !important;
    color: #29251F !important;
}

div[data-baseweb="select"] > div {
    background: #FFFFFF !important;
    color: #29251F !important;
}

div[data-baseweb="select"] * {
    color: #29251F !important;
}

.stFormSubmitButton > button {
    background: #C6A45B !important;
    color: #FFFFFF !important;
    -webkit-text-fill-color: #FFFFFF !important;
    border: 1px solid #A88742 !important;
    border-radius: 9px !important;
    font-weight: 700 !important;
    min-height: 44px !important;
    width: 100% !important;
}

.stFormSubmitButton > button * {
    color: #FFFFFF !important;
    -webkit-text-fill-color: #FFFFFF !important;
}

.stButton > button {
    background: #FFFFFF !important;
    color: #29251F !important;
    -webkit-text-fill-color: #29251F !important;
    border: 1px solid #C6A45B !important;
    border-radius: 9px !important;
    font-weight: 600 !important;
    min-height: 42px !important;
}

.stButton > button * {
    color: #29251F !important;
    -webkit-text-fill-color: #29251F !important;
}

.stButton > button:hover {
    background: #F0E4C8 !important;
}

.stFormSubmitButton > button:hover {
    background: #A88742 !important;
}

.stTabs [data-baseweb="tab"] {
    color: #29251F !important;
    font-weight: 600 !important;
}

.stTabs [aria-selected="true"] {
    color: #8A6828 !important;
}

div[data-testid="stForm"] {
    background: #FFFFFF !important;
    padding: 22px !important;
    border: 1px solid #E5D9BF !important;
    border-radius: 12px !important;
}

div[data-testid="stAlert"] {
    border-radius: 8px !important;
}

div[data-testid="stAlert"] p {
    font-weight: 600 !important;
}

div[data-testid="stAlert"][kind="success"] {
    background: #E5F4E8 !important;
    border: 1px solid #4B9B5B !important;
}

div[data-testid="stAlert"][kind="success"] * {
    color: #17652B !important;
}

div[data-testid="stAlert"][kind="error"] {
    background: #FCE8E8 !important;
    border: 1px solid #D9534F !important;
}

div[data-testid="stAlert"][kind="error"] * {
    color: #A32121 !important;
}

div[data-testid="stAlert"][kind="info"] {
    background: #E6F1FC !important;
    border: 1px solid #5794CE !important;
}

div[data-testid="stAlert"][kind="info"] * {
    color: #174F83 !important;
}

div[data-testid="stAlert"][kind="warning"] {
    background: #FFF2D8 !important;
    border: 1px solid #D9A441 !important;
}

div[data-testid="stAlert"][kind="warning"] * {
    color: #80530A !important;
}

hr {
    border-color: #D8C9A8 !important;
}
</style>
""", unsafe_allow_html=True)


# ==========================================
# PASSWORD SECURITY
# ==========================================

def hash_password(password):
    salt = secrets.token_hex(16)

    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt.encode(),
        200000
    ).hex()

    return salt + ":" + hashed


def verify_password(password, stored):
    try:
        salt, original_hash = stored.split(":")

        new_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            salt.encode(),
            200000
        ).hex()

        return hmac.compare_digest(
            new_hash,
            original_hash
        )

    except (ValueError, AttributeError):
        return False


# ==========================================
# EMAIL VALIDATION
# ==========================================

def valid_email(email):
    return bool(re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ))


# ==========================================
# ADMIN CHECK
# ==========================================

def admin_exists():
    conn = get_connection()

    try:
        result = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin'"
        ).fetchone()

        return result[0] > 0

    finally:
        conn.close()


def get_admin_setup_key():
    try:
        return st.secrets.get(
            "security", {}
        ).get("admin_setup_key", "")

    except Exception:
        return ""


# ==========================================
# EMAIL OTP
# ==========================================

def send_email_otp(receiver, otp, purpose):

    try:
        sender = st.secrets["email"]["sender"]
        app_password = st.secrets["email"]["password"]

        message = EmailMessage()
        message["Subject"] = f"RetailPro - {purpose} OTP"
        message["From"] = sender
        message["To"] = receiver

        message.set_content(f"""
Hello,

Your RetailPro {purpose} OTP is:

{otp}

This OTP is valid for 5 minutes.

Do not share this OTP with anyone.

RetailPro Team
""")

        with smtplib.SMTP(
            "smtp.gmail.com",
            587,
            timeout=20
        ) as server:

            server.starttls()
            server.login(sender, app_password)
            server.send_message(message)

        return True

    except Exception as error:
        print("Email sending failed:", error)
        return False


def create_otp(email, purpose):

    otp = str(secrets.randbelow(900000) + 100000)

    if not send_email_otp(email, otp, purpose):
        return False

    salt = secrets.token_hex(16)

    otp_hash = hashlib.sha256(
        (salt + otp).encode()
    ).hexdigest()

    if "otp_store" not in st.session_state:
        st.session_state.otp_store = {}

    st.session_state.otp_store[purpose] = {
        "email": email,
        "salt": salt,
        "hash": otp_hash,
        "expires": time.time() + 300,
        "attempts": 0
    }

    return True


def verify_otp(entered_otp, purpose, email):

    otp_store = st.session_state.get("otp_store", {})
    data = otp_store.get(purpose)

    if not data:
        st.error("OTP not found. Please request a new OTP.")
        return False

    if data["email"] != email:
        st.error("This OTP belongs to another email.")
        return False

    if time.time() > data["expires"]:
        st.warning("OTP expired. Please resend OTP.")
        return False

    if data["attempts"] >= 5:
        st.error("Too many attempts. Please resend OTP.")
        return False

    entered_hash = hashlib.sha256(
        (data["salt"] + entered_otp).encode()
    ).hexdigest()

    if hmac.compare_digest(entered_hash, data["hash"]):
        st.session_state.otp_store.pop(purpose, None)
        return True

    data["attempts"] += 1
    st.error("Incorrect OTP.")
    return False


def otp_available(purpose, email):

    data = st.session_state.get(
        "otp_store", {}
    ).get(purpose)

    return bool(
        data
        and data["email"] == email
        and time.time() <= data["expires"]
        and data["attempts"] < 5
    )


# ==========================================
# DATABASE
# ==========================================

def get_user(email):

    conn = get_connection()

    try:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()

    finally:
        conn.close()


# ==========================================
# NORMAL USER REGISTRATION
# ==========================================

def registration_page():

    st.subheader("Create New Account")
    st.caption("Register and verify your email.")

    with st.form("registration_form"):

        name = st.text_input("Full Name")
        email = st.text_input("Email Address")

        password = st.text_input(
            "Password",
            type="password"
        )

        confirm = st.text_input(
            "Confirm Password",
            type="password"
        )

        submit = st.form_submit_button(
            "Send Registration OTP",
            type="primary",
            use_container_width=True
        )

    if submit:

        name = name.strip()
        email = email.strip().lower()

        if not all([name, email, password, confirm]):
            st.error("Please fill all fields.")

        elif not valid_email(email):
            st.error("Enter a valid email address.")

        elif len(password) < 8:
            st.error("Password must contain at least 8 characters.")

        elif password != confirm:
            st.error("Passwords do not match.")

        elif get_user(email):
            st.error("This email is already registered.")

        else:

            pending = {
                "name": name,
                "email": email,
                "password": hash_password(password)
            }

            if create_otp(email, "Registration"):

                st.session_state.pending_registration = pending
                st.success("Registration OTP sent!")
                st.rerun()

            else:
                st.error("OTP sending failed. Check email settings.")

    pending = st.session_state.get("pending_registration")

    if pending:

        st.divider()
        st.subheader("Registration Verification")
        st.info(f"OTP sent to: {pending['email']}")

        with st.form("registration_otp_form"):

            otp = st.text_input(
                "Registration OTP",
                max_chars=6
            )

            verify = st.form_submit_button(
                "Verify Registration OTP",
                type="primary",
                use_container_width=True
            )

        if verify:

            if not otp.isdigit() or len(otp) != 6:
                st.error("Enter a valid 6-digit OTP.")

            elif verify_otp(
                otp,
                "Registration",
                pending["email"]
            ):

                conn = get_connection()

                try:
                    conn.execute("""
                        INSERT INTO users
                        (name, email, password, role)
                        VALUES (?, ?, ?, 'user')
                    """, (
                        pending["name"],
                        pending["email"],
                        pending["password"]
                    ))

                    conn.commit()

                    st.session_state.pop(
                        "pending_registration", None
                    )

                    st.success("User account created successfully!")
                    st.rerun()

                except Exception as error:
                    print("Registration error:", error)
                    st.error("Account creation failed.")

                finally:
                    conn.close()

        if st.button(
            "Resend Registration OTP",
            key="resend_registration"
        ):

            if create_otp(pending["email"], "Registration"):
                st.success("New OTP sent!")
                st.rerun()
            else:
                st.error("OTP sending failed.")


# ==========================================
# FIRST ADMIN SETUP
# ==========================================

def admin_setup_page():

    st.subheader("First Admin Account Setup")

    if admin_exists():

        st.success("Admin account already exists.")
        st.info("First Admin Setup is now closed.")
        return

    st.warning(
        "This setup is available only until the first Admin account is created."
    )

    setup_key = get_admin_setup_key()

    if not setup_key:
        st.error(
            "Admin setup key is missing. Add it under [security] "
            "in your existing secrets.toml file."
        )
        return

    with st.form("admin_setup_form"):

        entered_key = st.text_input(
            "Admin Setup Key",
            type="password"
        )

        name = st.text_input("Admin Full Name")
        email = st.text_input("Admin Email Address")

        password = st.text_input(
            "Admin Password",
            type="password"
        )

        confirm = st.text_input(
            "Confirm Admin Password",
            type="password"
        )

        submit = st.form_submit_button(
            "Create First Admin & Send OTP",
            type="primary",
            use_container_width=True
        )

    if submit:

        name = name.strip()
        email = email.strip().lower()

        if not all([
            entered_key, name, email, password, confirm
        ]):
            st.error("Please fill all fields.")

        elif not hmac.compare_digest(
            entered_key,
            str(setup_key)
        ):
            st.error("Incorrect Admin Setup Key.")

        elif not valid_email(email):
            st.error("Enter a valid email address.")

        elif len(password) < 8:
            st.error("Password must contain at least 8 characters.")

        elif password != confirm:
            st.error("Passwords do not match.")

        elif get_user(email):
            st.error("This email is already registered.")

        elif admin_exists():
            st.error("An Admin account already exists.")

        else:

            pending = {
                "name": name,
                "email": email,
                "password": hash_password(password)
            }

            if create_otp(email, "Admin Setup"):

                st.session_state.pending_admin_setup = pending
                st.success("Admin verification OTP sent!")
                st.rerun()

            else:
                st.error("OTP sending failed. Check email settings.")

    pending = st.session_state.get("pending_admin_setup")

    if pending and not admin_exists():

        st.divider()
        st.subheader("Admin Email Verification")
        st.info(f"OTP sent to: {pending['email']}")

        with st.form("admin_setup_otp_form"):

            otp = st.text_input(
                "Admin OTP (6 digits)",
                max_chars=6
            )

            verify = st.form_submit_button(
                "Verify OTP & Create Admin",
                type="primary",
                use_container_width=True
            )

        if verify:

            if not otp.isdigit() or len(otp) != 6:
                st.error("Enter a valid 6-digit OTP.")

            elif verify_otp(
                otp,
                "Admin Setup",
                pending["email"]
            ):

                conn = get_connection()

                try:
                    # Recheck inside a write transaction.
                    conn.execute("BEGIN IMMEDIATE")

                    existing_admin = conn.execute(
                        "SELECT id FROM users WHERE role = 'admin' LIMIT 1"
                    ).fetchone()

                    if existing_admin:
                        conn.rollback()
                        st.error("An Admin account already exists.")

                    else:
                        conn.execute("""
                            INSERT INTO users
                            (name, email, password, role)
                            VALUES (?, ?, ?, 'admin')
                        """, (
                            pending["name"],
                            pending["email"],
                            pending["password"]
                        ))

                        conn.commit()

                        st.session_state.pop(
                            "pending_admin_setup", None
                        )

                        st.success(
                            "First Admin account created successfully!"
                        )
                        st.rerun()

                except Exception as error:
                    conn.rollback()
                    print("Admin creation error:", error)
                    st.error("Admin account creation failed.")

                finally:
                    conn.close()

        if st.button(
            "Resend Admin OTP",
            key="resend_admin_otp"
        ):

            if create_otp(pending["email"], "Admin Setup"):
                st.success("New Admin OTP sent!")
                st.rerun()
            else:
                st.error("OTP sending failed.")


# ==========================================
# LOGIN
# ==========================================

def login_page():

    st.subheader("Welcome Back")
    st.caption("Login securely using email OTP.")

    with st.form("login_form"):

        email = st.text_input("Email Address")

        password = st.text_input(
            "Password",
            type="password"
        )

        submit = st.form_submit_button(
            "Login & Send OTP",
            type="primary",
            use_container_width=True
        )

    if submit:

        email = email.strip().lower()
        user = get_user(email)

        if user and verify_password(password, user["password"]):

            if create_otp(email, "Login"):

                st.session_state.pending_login = email
                st.success("Login OTP sent successfully!")
                st.rerun()

            else:
                st.error("OTP sending failed. Check email settings.")

        else:
            st.error("Invalid email or password.")

    pending = st.session_state.get("pending_login")

    if pending:

        st.divider()
        st.subheader("Login OTP Verification")
        st.info(f"OTP sent to: {pending}")

        with st.form("login_otp_form"):

            otp = st.text_input(
                "Login OTP (6 digits)",
                max_chars=6
            )

            verify = st.form_submit_button(
                "Verify OTP & Login",
                type="primary",
                use_container_width=True
            )

        if verify:

            if not otp.isdigit() or len(otp) != 6:
                st.error("Enter a valid 6-digit OTP.")

            elif verify_otp(otp, "Login", pending):

                user = get_user(pending)

                if user:

                    st.session_state.authenticated = True

                    st.session_state.user = {
                        "id": user["id"],
                        "name": user["name"],
                        "email": user["email"],
                        "role": user["role"]
                    }

                    st.session_state.pop("pending_login", None)

                    st.success("Login successful!")
                    st.rerun()

                else:
                    st.error("Account not found.")

        if st.button(
            "Resend Login OTP",
            key="resend_login"
        ):

            if create_otp(pending, "Login"):
                st.success("New Login OTP sent!")
                st.rerun()
            else:
                st.error("OTP sending failed.")


# ==========================================
# FORGOT PASSWORD
# ==========================================

def forgot_password_page():

    st.subheader("Forgot Password")
    st.caption("Reset your password using email verification.")

    with st.form("forgot_password_form"):

        email = st.text_input("Registered Email Address")

        submit = st.form_submit_button(
            "Send Reset OTP",
            type="primary",
            use_container_width=True
        )

    if submit:

        email = email.strip().lower()

        if not valid_email(email):
            st.error("Enter a valid email address.")

        elif not get_user(email):
            st.error("No account found with this email.")

        else:

            if create_otp(email, "Password Reset"):

                st.session_state.reset_email = email
                st.success("Password Reset OTP sent!")
                st.rerun()

            else:
                st.error("OTP sending failed.")

    reset_email = st.session_state.get("reset_email")

    if reset_email:

        st.divider()
        st.subheader("Password Reset Verification")
        st.info(f"OTP sent to: {reset_email}")

        with st.form("reset_password_form"):

            otp = st.text_input(
                "Reset OTP (6 digits)",
                max_chars=6
            )

            new_password = st.text_input(
                "New Password",
                type="password"
            )

            confirm = st.text_input(
                "Confirm New Password",
                type="password"
            )

            reset = st.form_submit_button(
                "Verify OTP & Reset Password",
                type="primary",
                use_container_width=True
            )

        if reset:

            if not otp.isdigit() or len(otp) != 6:
                st.error("Enter a valid 6-digit OTP.")

            elif len(new_password) < 8:
                st.error("Password must contain at least 8 characters.")

            elif new_password != confirm:
                st.error("Passwords do not match.")

            elif verify_otp(
                otp,
                "Password Reset",
                reset_email
            ):

                conn = get_connection()

                try:
                    conn.execute(
                        "UPDATE users SET password = ? WHERE email = ?",
                        (
                            hash_password(new_password),
                            reset_email
                        )
                    )

                    conn.commit()

                    st.session_state.pop("reset_email", None)

                    st.success("Password changed successfully!")
                    st.rerun()

                except Exception as error:
                    print("Password reset error:", error)
                    st.error("Password reset failed.")

                finally:
                    conn.close()

        if st.button(
            "Resend Password Reset OTP",
            key="resend_reset"
        ):

            if create_otp(reset_email, "Password Reset"):
                st.success("New Password Reset OTP sent!")
                st.rerun()
            else:
                st.error("OTP sending failed.")


# ==========================================
# MAIN AUTHENTICATION SCREEN
# ==========================================

def authentication_screen():

    st.title("🛒 RetailPro")
    st.caption("Smart Retail Management System")

    if st.session_state.get("authenticated"):

        user = st.session_state.user

        st.success(f"Welcome, {user['name']}")
        st.info(f"Account Role: {user['role'].upper()}")

        if st.button("Logout", key="logout_button"):

            for key in list(st.session_state.keys()):
                del st.session_state[key]

            st.rerun()

        return

    if admin_exists():

        login_tab, register_tab, forgot_tab = st.tabs([
            "Login",
            "Create Account",
            "Forgot Password"
        ])

        with login_tab:
            login_page()

        with register_tab:
            registration_page()

        with forgot_tab:
            forgot_password_page()

    else:

        login_tab, register_tab, forgot_tab, admin_tab = st.tabs([
            "Login",
            "Create Account",
            "Forgot Password",
            "First Admin Setup"
        ])

        with login_tab:
            login_page()

        with register_tab:
            registration_page()

        with forgot_tab:
            forgot_password_page()

        with admin_tab:
            admin_setup_page()


# ==========================================
# STANDALONE RUN
# ==========================================

if __name__ == "__main__":

    st.set_page_config(
        page_title="RetailPro | Login",
        page_icon="🛒",
        layout="centered"
    )

    authentication_screen()
