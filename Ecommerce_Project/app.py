
import streamlit as st
import pandas as pd
from db import create_connection
from auth import authenticate_user, register_user

st.set_page_config(
    page_title="E-Commerce Management System",
    page_icon="🛒",
    layout="wide"
)

if "user" not in st.session_state:
    st.session_state.user = None

# LOGIN SCREEN
if st.session_state.user is None:

    st.title("🛒 E-Commerce Management System")

    login_tab, register_tab = st.tabs(["Login", "Register"])

    with login_tab:
        st.subheader("Login")

        email = st.text_input("Email")
        password = st.text_input("Password", type="password")

        if st.button("Login"):
            user = authenticate_user(email, password)

            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("Invalid email or password.")

    with register_tab:
        st.subheader("Create Account")

        name = st.text_input("Full Name")
        new_email = st.text_input("Email", key="new_email")
        phone = st.text_input("Phone Number")
        new_password = st.text_input(
            "Password", type="password", key="new_password"
        )

        if st.button("Register"):
            if name and new_email and phone and new_password:
                if len(new_password) < 8:
                    st.error("Password must be at least 8 characters.")
                else:
                    success, message = register_user(
                        name, new_email, phone, new_password
                    )

                    if success:
                        st.success("Registration successful! Please login.")
                    else:
                        st.error(message)
            else:
                st.warning("Please fill all fields.")

# DASHBOARD
else:
    user = st.session_state.user

    st.title("🛒 E-Commerce Management System")
    st.success("Welcome, " + user["name"])

    if st.button("Logout"):
        st.session_state.user = None
        st.rerun()

    if user["role"] == "ADMIN":

        st.subheader("Admin Dashboard")

        conn = create_connection()

        if conn:
            try:
                cursor = conn.cursor()

                cursor.execute("SELECT COUNT(*) FROM users")
                total_users = cursor.fetchone()[0]

                cursor.execute("SELECT COUNT(*) FROM products")
                total_products = cursor.fetchone()[0]

                cursor.execute("SELECT COUNT(*) FROM orders")
                total_orders = cursor.fetchone()[0]

                cursor.execute(
                    "SELECT COALESCE(SUM(quantity), 0) FROM inventory"
                )
                total_stock = cursor.fetchone()[0]

                cursor.close()

                col1, col2, col3, col4 = st.columns(4)

                col1.metric("Total Users", total_users)
                col2.metric("Total Products", total_products)
                col3.metric("Total Orders", total_orders)
                col4.metric("Total Stock", total_stock)

                st.divider()
                st.subheader("Product Inventory")

                query = """
                    SELECT p.product_id, p.product_name,
                           c.category_name, p.price, i.quantity
                    FROM products p
                    JOIN categories c
                        ON p.category_id = c.category_id
                    JOIN inventory i
                        ON p.product_id = i.product_id
                    ORDER BY p.product_id
                """

                df = pd.read_sql(query, conn)
                st.dataframe(df, use_container_width=True)

            except Exception as e:
                st.error(str(e))

            finally:
                conn.close()

    else:
        st.subheader("Customer Dashboard")
        st.write("Welcome to your customer account!")
