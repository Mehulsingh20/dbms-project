
import streamlit as st
import pandas as pd
from db import create_connection

st.set_page_config(
    page_title="Products Management",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Products Management")
st.caption("Add, view and update products")
st.divider()

conn = create_connection()

if conn:
    try:
        # Fetch categories
        cursor = conn.cursor()
        cursor.execute(
            "SELECT category_id, category_name FROM categories"
        )
        categories = cursor.fetchall()
        cursor.close()

        if not categories:
            st.warning("No categories found.")
        else:
            category_options = {
                name: category_id
                for category_id, name in categories
            }

            # Add Product
            st.subheader("➕ Add New Product")

            with st.form("add_product_form"):
                name = st.text_input("Product Name")
                sku = st.text_input("SKU")
                description = st.text_area("Description")

                category_name = st.selectbox(
                    "Category",
                    list(category_options.keys())
                )

                col1, col2, col3 = st.columns(3)

                with col1:
                    price = st.number_input(
                        "Price (₹)",
                        min_value=0.01,
                        value=100.0
                    )

                with col2:
                    discount = st.number_input(
                        "Discount (%)",
                        min_value=0.0,
                        max_value=100.0,
                        value=0.0
                    )

                with col3:
                    tax = st.number_input(
                        "Tax (%)",
                        min_value=0.0,
                        value=18.0
                    )

                initial_stock = st.number_input(
                    "Initial Stock",
                    min_value=0,
                    step=1,
                    value=10
                )

                submitted = st.form_submit_button(
                    "Add Product",
                    use_container_width=True
                )

                if submitted:
                    if not name.strip() or not sku.strip():
                        st.error("Product name and SKU are required.")
                    else:
                        try:
                            cur = conn.cursor()

                            cur.execute(
                                """
                                INSERT INTO products
                                (category_id, product_name, sku,
                                 description, price,
                                 discount_percent, tax_percent)
                                VALUES (%s, %s, %s, %s, %s, %s, %s)
                                """,
                                (
                                    category_options[category_name],
                                    name.strip(),
                                    sku.strip(),
                                    description,
                                    price,
                                    discount,
                                    tax
                                )
                            )

                            new_product_id = cur.lastrowid

                            cur.execute(
                                """
                                INSERT INTO inventory
                                (product_id, quantity, reorder_level)
                                VALUES (%s, %s, %s)
                                """,
                                (new_product_id, initial_stock, 5)
                            )

                            conn.commit()
                            cur.close()

                            st.success("Product added successfully!")
                            st.rerun()

                        except Exception as e:
                            conn.rollback()
                            st.error(f"Unable to add product: {e}")

            st.divider()

            # Display Products
            st.subheader("📋 All Products")

            query = """
                SELECT
                    p.product_id,
                    p.product_name,
                    p.sku,
                    c.category_name,
                    p.price,
                    p.discount_percent,
                    p.tax_percent,
                    i.quantity
                FROM products p
                JOIN categories c
                    ON p.category_id = c.category_id
                LEFT JOIN inventory i
                    ON p.product_id = i.product_id
                ORDER BY p.product_id
            """

            df = pd.read_sql(query, conn)
            st.dataframe(df, use_container_width=True)

            st.divider()

            # Update Product
            st.subheader("✏️ Update Product")

            if not df.empty:
                product_options = {
                    f"{row.product_name} (ID: {row.product_id})":
                    int(row.product_id)
                    for row in df.itertuples()
                }

                selected_product = st.selectbox(
                    "Select Product",
                    list(product_options.keys())
                )

                selected_id = product_options[selected_product]

                product_row = df[
                    df["product_id"] == selected_id
                ].iloc[0]

                with st.form("update_product_form"):
                    updated_name = st.text_input(
                        "Product Name",
                        value=str(product_row["product_name"])
                    )

                    updated_price = st.number_input(
                        "Price (₹)",
                        min_value=0.01,
                        value=float(product_row["price"])
                    )

                    updated_discount = st.number_input(
                        "Discount (%)",
                        min_value=0.0,
                        max_value=100.0,
                        value=float(product_row["discount_percent"])
                    )

                    updated_tax = st.number_input(
                        "Tax (%)",
                        min_value=0.0,
                        value=float(product_row["tax_percent"])
                    )

                    update_button = st.form_submit_button(
                        "Update Product",
                        use_container_width=True
                    )

                    if update_button:
                        if not updated_name.strip():
                            st.error("Product name cannot be empty.")
                        else:
                            cur = conn.cursor()

                            cur.execute(
                                """
                                UPDATE products
                                SET product_name = %s,
                                    price = %s,
                                    discount_percent = %s,
                                    tax_percent = %s
                                WHERE product_id = %s
                                """,
                                (
                                    updated_name.strip(),
                                    updated_price,
                                    updated_discount,
                                    updated_tax,
                                    selected_id
                                )
                            )

                            conn.commit()
                            cur.close()

                            st.success("Product updated successfully!")
                            st.rerun()

    except Exception as e:
        st.error(f"Error: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
