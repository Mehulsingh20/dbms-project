
import streamlit as st
import pandas as pd
from db import create_connection
from auth import require_admin

require_admin()

st.set_page_config(
    page_title="Customers Management",
    page_icon="👥",
    layout="wide"
)

st.title("👥 Customers Management")
st.caption("View and search registered customers")
st.divider()

conn = create_connection()

if conn:
    try:
        query = """
            SELECT
                user_id,
                full_name,
                email,
                phone,
                created_at
            FROM users
            WHERE role = 'CUSTOMER'
            ORDER BY user_id DESC
        """

        df = pd.read_sql(query, conn)

        col1, col2 = st.columns(2)

        with col1:
            st.metric("Total Customers", len(df))

        with col2:
            st.metric(
                "Customers With Phone",
                df["phone"].notna().sum()
            )

        st.divider()
        st.subheader("🔍 Search Customers")

        search = st.text_input(
            "Search by name or email",
            placeholder="Enter customer name or email..."
        )

        if search:
            filtered_df = df[
                df["full_name"].str.contains(
                    search, case=False, na=False
                )
                |
                df["email"].str.contains(
                    search, case=False, na=False
                )
            ]
        else:
            filtered_df = df

        st.subheader("📋 Customer List")

        st.dataframe(
            filtered_df,
            use_container_width=True,
            hide_index=True
        )

        st.caption(
            f"Showing {len(filtered_df)} of {len(df)} customers"
        )

    except Exception as e:
        st.error(f"Error loading customers: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
