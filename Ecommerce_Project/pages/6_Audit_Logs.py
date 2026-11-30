
import streamlit as st
import pandas as pd
from db import create_connection

from auth import require_admin

require_admin()

st.set_page_config(
    page_title="Audit Logs",
    page_icon="📜",
    layout="wide"
)

st.title("📜 Audit Logs Management")
st.caption("Track database activities and changes")
st.divider()

conn = create_connection()

if conn:
    try:
        query = """
            SELECT
                a.audit_id,
                u.full_name AS actor_name,
                a.entity_type,
                a.entity_id,
                a.action_type,
                a.old_value,
                a.new_value,
                a.changed_at
            FROM audit_logs a
            LEFT JOIN users u
                ON a.actor_user_id = u.user_id
            ORDER BY a.changed_at DESC
        """

        df = pd.read_sql(query, conn)

        col1, col2 = st.columns(2)

        col1.metric("Total Audit Records", len(df))

        col2.metric(
            "Unique Entities",
            df["entity_type"].nunique()
        )

        st.divider()

        st.subheader("🔍 Filter Audit Records")

        col1, col2 = st.columns(2)

        with col1:
            entities = ["ALL"] + sorted(
                df["entity_type"].dropna().unique().tolist()
            )

            selected_entity = st.selectbox(
                "Select Entity",
                entities
            )

        with col2:
            actions = ["ALL"] + sorted(
                df["action_type"].dropna().unique().tolist()
            )

            selected_action = st.selectbox(
                "Select Action",
                actions
            )

        filtered_df = df.copy()

        if selected_entity != "ALL":
            filtered_df = filtered_df[
                filtered_df["entity_type"] == selected_entity
            ]

        if selected_action != "ALL":
            filtered_df = filtered_df[
                filtered_df["action_type"] == selected_action
            ]

        st.divider()
        st.subheader("📋 Audit History")

        st.dataframe(
            filtered_df,
            use_container_width=True,
            hide_index=True
        )

        st.caption(
            f"Showing {len(filtered_df)} of {len(df)} records"
        )

        if not filtered_df.empty:
            st.divider()
            st.subheader("🔎 View Record Details")

            audit_id = st.selectbox(
                "Select Audit ID",
                filtered_df["audit_id"].tolist()
            )

            record = filtered_df[
                filtered_df["audit_id"] == audit_id
            ].iloc[0]

            st.write("**Old Value:**")
            st.json(record["old_value"])

            st.write("**New Value:**")
            st.json(record["new_value"])

    except Exception as e:
        st.error(f"Error loading audit logs: {e}")

    finally:
        conn.close()

else:
    st.error("MySQL connection failed.")
