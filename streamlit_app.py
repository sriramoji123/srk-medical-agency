from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# Streamlit Community Cloud secrets are exposed through st.secrets, not os.environ.
try:
    for _key in ("GROQ_API_KEY", "GROQ_MODEL", "DATABASE_PATH", "ADMIN_PASSWORD"):
        if _key in st.secrets:
            os.environ.setdefault(_key, str(st.secrets[_key]))
except Exception:
    pass

from srk_core.db import init_db, connect
from srk_core.chat_service import create_chat_session, process_chat_message, _get_session
from srk_core.services import list_orders, get_order
from srk_core.importers import import_inventory, import_retailers

st.set_page_config(page_title="SRK Medical Agency", page_icon="💊", layout="wide")
init_db()


def fmt_qty(value):
    try:
        number = float(value)
        return str(int(number)) if number.is_integer() else str(number)
    except (TypeError, ValueError):
        return str(value)


def inventory_rows():
    conn = connect()
    try:
        rows = conn.execute("""
            SELECT p.product_id, p.product_name, p.strength, p.dosage_form, p.stock_unit,
                   COALESCE(SUM(CASE WHEN b.expiry_date IS NULL OR b.expiry_date >= date('now')
                       THEN max(0, b.available_qty-b.blocked_qty) ELSE 0 END), 0) AS available_qty,
                   COUNT(b.batch_id) AS batch_count
            FROM products p LEFT JOIN batches b ON b.product_id=p.product_id
            WHERE p.active=1
            GROUP BY p.product_id
            ORDER BY p.product_name
        """).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def retailer_rows():
    conn = connect()
    try:
        rows = conn.execute("""
            SELECT retailer_id, retailer_name, contact_person, mobile_number,
                   village_town, district, active
            FROM retailers ORDER BY retailer_name
        """).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def render_chat():
    st.title("💊 SRK Medical Agency")
    st.caption("Retailer ordering assistant · Stock is checked as you add medicines")

    if not st.session_state.get("chat_session_id"):
        st.subheader("Retailer verification")
        st.write("Enter your registered medical shop name to start an order.")
        with st.form("retailer_login", clear_on_submit=False):
            shop_name = st.text_input("Medical shop name", placeholder="Sri Lakshmi Medicals")
            town = st.text_input("Town / village", placeholder="Optional, if needed to identify your shop")
            submitted = st.form_submit_button("Start ordering", type="primary")
        if submitted:
            if not shop_name.strip():
                st.error("Please enter your registered medical shop name.")
            else:
                try:
                    result = create_chat_session(shop_name.strip(), town.strip() or None)
                    if result.get("matched"):
                        st.session_state.chat_session_id = result["session_id"]
                        st.session_state.retailer_name = result["retailer"]["retailer_name"]
                        st.session_state.chat_messages = [{"role": "assistant", "content": result["reply"]}]
                        st.rerun()
                    elif result.get("ambiguous"):
                        options = result.get("matches", [])
                        st.warning("More than one shop has that name. Please provide the town or village.")
                        for option in options:
                            st.write(f"• {option['retailer_name']} — {option.get('village_town') or 'Town not recorded'}")
                    else:
                        suggestions = result.get("suggestions", [])
                        st.error("I couldn't verify this shop in the approved retailer list.")
                        if suggestions:
                            st.info("Possible registered names: " + ", ".join(suggestions))
                except Exception as exc:
                    st.error(f"Unable to start the conversation: {exc}")
        return

    st.success(f"Welcome {st.session_state.get('retailer_name', 'retailer')}.")
    col1, col2 = st.columns([5, 1])
    with col2:
        if st.button("New session", help="Start a separate conversation"):
            for key in ("chat_session_id", "retailer_name", "chat_messages"):
                st.session_state.pop(key, None)
            st.rerun()

    messages = st.session_state.setdefault("chat_messages", [])
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    session = _get_session(st.session_state.chat_session_id)
    if session:
        cart = session["state"].get("cart", [])
        pending = session["state"].get("pending")
        if cart or pending:
            with st.expander("Current draft order", expanded=True):
                if cart:
                    st.dataframe([
                        {"Medicine": item["product_name"], "Quantity": fmt_qty(item["quantity"]), "Unit": item["stock_unit"]}
                        for item in cart
                    ], use_container_width=True, hide_index=True)
                else:
                    st.caption("No medicines have been added yet.")
                if pending:
                    st.warning(
                        f"Pending decision: {pending['product_name']} — "
                        f"{fmt_qty(pending['available_qty'])} {pending['stock_unit']} available."
                    )

    prompt = st.chat_input("Type a medicine name and quantity, or just the medicine name")
    if prompt:
        messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Checking the catalogue and stock..."):
                try:
                    result = process_chat_message(st.session_state.chat_session_id, prompt)
                    reply = result.get("reply", "I couldn't process that message. Please try again.")
                    st.markdown(reply)
                    if result.get("conversation_status") == "ORDER_PLACED" and result.get("order"):
                        st.success(f"Order {result['order']['order_id']} placed successfully.")
                        st.dataframe([
                            {"Medicine": item["product_name"], "Quantity": fmt_qty(item["quantity"]), "Unit": item["stock_unit"]}
                            for item in result["order"].get("items", [])
                        ], use_container_width=True, hide_index=True)
                except Exception as exc:
                    reply = f"I couldn't process that message: {exc}"
                    st.error(reply)
            messages.append({"role": "assistant", "content": reply})
        st.rerun()


def render_admin():
    st.title("SRK Medical Agency — Admin")
    expected = os.getenv("ADMIN_PASSWORD", "")
    if not expected:
        st.error("ADMIN_PASSWORD is not configured. Set it in your local .env or Streamlit secrets.")
        return
    if not st.session_state.get("admin_authenticated"):
        with st.form("admin_login"):
            password = st.text_input("Admin password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary")
        if submitted:
            if password and password == expected:
                st.session_state.admin_authenticated = True
                st.rerun()
            st.error("Incorrect admin password.")
        return

    if st.button("Sign out"):
        st.session_state.admin_authenticated = False
        st.rerun()

    tab_orders, tab_inventory, tab_retailers, tab_import = st.tabs(
        ["Orders", "Inventory", "Retailers", "Excel imports"]
    )
    with tab_orders:
        st.subheader("Recent orders")
        orders = list_orders(500)
        if orders:
            st.dataframe([
                {"Order ID": o["order_id"], "Date": o["created_at"], "Retailer": o["retailer_name"],
                 "Items": o.get("items_summary") or "—", "Status": o["status"]}
                for o in orders
            ], use_container_width=True, hide_index=True)
            order_ids = [o["order_id"] for o in orders]
            selected = st.selectbox("View order details", order_ids)
            detail = get_order(selected)
            if detail:
                st.write(f"**Retailer:** {detail['order']['retailer_name']}")
                st.write(f"**Order status:** {detail['order']['status']}")
                st.dataframe([
                    {"Medicine": item["product_name"], "Requested": fmt_qty(item["requested_qty"]),
                     "Placed": fmt_qty(item["placed_qty"]), "Unit": item["stock_unit"]}
                    for item in detail["items"]
                ], use_container_width=True, hide_index=True)
        else:
            st.info("No orders have been placed yet.")

    with tab_inventory:
        st.subheader("Current inventory")
        products = inventory_rows()
        if products:
            st.dataframe(products, use_container_width=True, hide_index=True)
        else:
            st.info("No products found. Import your inventory workbook first.")

    with tab_retailers:
        st.subheader("Approved retailers")
        retailers = retailer_rows()
        if retailers:
            st.dataframe(retailers, use_container_width=True, hide_index=True)
        else:
            st.info("No retailers found. Import your retailer master workbook first.")

    with tab_import:
        st.subheader("Import inventory workbook")
        st.warning("Only import reconciled stock data. Importing an old workbook can overwrite current quantities.")
        inv_file = st.file_uploader("Inventory Excel (.xlsx)", type=["xlsx"], key="inventory_upload")
        if st.button("Import inventory", disabled=inv_file is None):
            try:
                result = import_inventory(inv_file.getvalue())
                st.success(f"Imported {result['imported_products']} products.")
                st.warning(result.get("warning", ""))
            except Exception as exc:
                st.error(f"Inventory import failed: {exc}")
        st.divider()
        st.subheader("Import retailer master")
        retailer_file = st.file_uploader("Retailer Excel (.xlsx)", type=["xlsx"], key="retailer_upload")
        if st.button("Import retailers", disabled=retailer_file is None):
            try:
                result = import_retailers(retailer_file.getvalue())
                st.success(f"Imported {result['imported_retailers']} retailers.")
                st.warning(result.get("warning", ""))
            except Exception as exc:
                st.error(f"Retailer import failed: {exc}")


def main():
    with st.sidebar:
        st.title("💊 SRK")
        page = st.radio("Navigation", ["Retailer Chat", "Admin"], label_visibility="collapsed")
        st.caption("Medical Agency Ordering")
    if page == "Retailer Chat":
        render_chat()
    else:
        render_admin()


if __name__ == "__main__":
    main()
