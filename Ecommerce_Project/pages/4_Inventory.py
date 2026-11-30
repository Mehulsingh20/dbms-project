
import streamlit as st
import pandas as pd
from db import create_connection

from auth import require_admin

require_admin()

st.set_page_config(
    page_title="Inventory Management",
    page_icon="📦",
    layout="wide"
)

st.title("📦 Inventory Management")
st.caption("Monitor and manage product stock")
st.divider()

conn = create_connection()

if conn:
    try:
        query = """
            SELECT
                p.product_id,
                p.product_name,
                p.sku,
                i.quantity,
                i.reorder_level
            FROM products p
            JOIN inventory i
                ON p.product_id = i.product_id
            ORDER BY p.product_name
        """

        df = pd.read_sql(query, conn)

        col1, col2, col3 = st.columns(3)

        col1.metric("Total Products", len(df))
        col2.metric("Total Stock", int(df["quantity"].sum()))
        col3.metric(
            "Low Stock Products",
            int((df["quantity"] <= df["reorder_level"]).sum())
        )

        st.divider()
        st.subheader("📋 Current Inventory")

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

        st.divider()
        st.subheader("🔄 Update Stock")

        product_options = {
            f"{row.product_name} (ID: {row.product_id})":
            int(row.product_id)
            for row in df.itertuples()
        }

        with st.form("stock_form"):
            selected_product = st.selectbox(
                "Select Product",
                list(product_options.keys())
            )

            movement_type = st.selectbox(
                "Stock Operation",
                ["STOCK_IN", "STOCK_OUT"]
            )

            quantity = st.number_input(
                "Quantity",
                min_value=1,
                step=1
            )

            remarks = st.text_input(
                "Remarks",
                placeholder="Reason for stock change"
            )

            submitted = st.form_submit_button(
                "Update Inventory",
                use_container_width=True
            )

            if submitted:
                product_id = product_options[selected_product]
                cur = conn.cursor()

                try:
                    # Lock product inventory row
                    cur.execute(
                        """
                        SELECT quantity
                        FROM inventory
                        WHERE product_id = %s
                        FOR UPDATE
                        """,
                        (product_id,)
                    )

                    result = cur.fetchone()

                    if result is None:
                        raise Exception("Inventory record not found.")

                    current_stock = result[0]

                    if movement_type == "STOCK_OUT":
                        if quantity > current_stock:
                            raise Exception(
                                f"Insufficient stock! Available: {current_stock}"
                            )

                        cur.execute(
                            """
                            UPDATE inventory
                            SET quantity = quantity - %s
                            WHERE product_id = %s
                            """,
                            (quantity, product_id)
                        )

                    else:
                        cur.execute(
                            """
                            UPDATE inventory
                            SET quantity = quantity + %s
                            WHERE product_id = %s
                            """,
                            (quantity, product_id)
                        )

                    cur.execute(
                        """
                        INSERT INTO inventory_movements
                        (product_id, order_id, movement_type,
                         quantity, remarks)
                        VALUES (%s, NULL, %s, %s, %s)
                        """,
                        (
                            product_id,
                            movement_type,
                            quantity,
                            remarks
                        )
                    )

                    conn.commit()

                    st.success(
                        f"Inventory updated! {movement_type}: {quantity} units."
                    )
                    st.rerun()

                except Exception as e:
                    conn.rollback()
                    st.error(f"Stock update failed: {e}")

                finally:
                    cur.close()

        st.divider()
        st.subheader("📜 Recent Stock Movements")

        movement_query = """
            SELECT
                im.movement_id,
                p.product_name,
                im.movement_type,
                im.quantity,
                im.movement_date,
                im.remarks
            FROM inventory_movements im
            JOIN products p
                ON im.product_id = p.product_id
            ORDER BY im.movement_date DESC
            LIMIT 50
        """

        movement_df = pd.read_sql(movement_query, conn)

        st.dataframe(
            movement_df,
            use_container_width=True,
            hide_index=True
        )

    except Exception as e:
        st.error(f"Error loading inventory: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
