from __future__ import annotations

import html
import os
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

try:
    for _key in ("GROQ_API_KEY", "GROQ_MODEL", "DATABASE_PATH", "ADMIN_PASSWORD"):
        if _key in st.secrets:
            os.environ.setdefault(_key, str(st.secrets[_key]))
except Exception:
    pass

from srk_core.chat_service import (
    _get_session,
    create_chat_session,
    process_chat_message,
    record_chat_message,
    remove_cart_item,
    set_cart_quantity,
)
from srk_core.db import connect, init_db
from srk_core.importers import import_inventory, import_retailers
from srk_core.services import get_order, list_orders

st.set_page_config(
    page_title="SRK Enterprisers | Retailer Portal",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_db()

AGENCY = "SRK Enterprisers"
TAGLINE = "Wholesale medicines & healthcare supplies"
ADDRESS = "Beside SR Shopping Mall, Velpur Road, Tanuku – 534211, Andhra Pradesh"
PHONE = "9949230495"
EMAIL = "ammannarajaseemakurthi24943@gmail.com"

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Noto+Sans+Telugu:wght@400;500;600;700&display=swap');

:root {
  --forest: #0f3d2e;
  --forest-deep: #08291f;
  --emerald: #059669;
  --emerald-bright: #10b981;
  --mint: #e8f7ef;
  --canvas: #f4f7f5;
  --ink: #10251d;
  --muted: #5f7269;
  --line: #dfe8e3;
}

@keyframes fadeSlideDown {
  from { opacity: 0; transform: translateY(-10px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes fadeUp {
  from { opacity: 0; transform: translateY(10px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes pulseDot {
  0%   { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.55); }
  70%  { box-shadow: 0 0 0 7px rgba(16, 185, 129, 0); }
  100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
}
@keyframes navSlideIn {
  from { opacity: 0; transform: translateX(-8px); }
  to   { opacity: 1; transform: translateX(0); }
}

html, body, [class*="css"], [data-testid="stMarkdownContainer"] {
  font-family: 'Inter', 'Noto Sans Telugu', sans-serif;
}
.stApp { background: var(--canvas); color: var(--ink); }
.block-container {
  padding-top: 0.85rem;
  padding-bottom: 5.5rem;
  max-width: 1440px;
  animation: fadeUp 0.35s ease-out both;
}
#MainMenu, footer, [data-testid="stStatusWidget"] { visibility: hidden; }
[data-testid="stHeader"] { background: transparent; }

/* ── Professional B2B Sidebar ───────────────────────────────── */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0c3528 0%, #09291f 100%) !important;
  border-right: 1px solid rgba(167, 243, 208, 0.14) !important;
  box-shadow: 6px 0 28px rgba(4, 20, 15, 0.28) !important;
}
[data-testid="stSidebar"] > div:first-child {
  padding: 1.15rem 0.85rem 1.25rem !important;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
[data-testid="stSidebar"] * {
  font-family: 'Inter', 'Noto Sans Telugu', sans-serif;
}

.srk-side-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 8px 16px;
  margin-bottom: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.12);
  animation: navSlideIn 0.3s ease-out both;
}
.srk-side-logo {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: linear-gradient(135deg, #d1fae5 0%, #6ee7b7 100%);
  color: #064e3b;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
  font-weight: 900;
  flex: 0 0 42px;
  box-shadow: 0 6px 18px rgba(16, 185, 129, 0.25);
  transition: transform 0.25s cubic-bezier(0.22, 1, 0.36, 1);
}
.srk-side-brand:hover .srk-side-logo {
  transform: translateY(-2px) scale(1.04);
}
.srk-side-title {
  color: #ffffff;
  font-size: 15.5px;
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1.15;
}
.srk-side-loc {
  color: #86efac;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  margin-top: 3px;
}

.srk-side-section {
  color: rgba(209, 250, 229, 0.58);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.13em;
  text-transform: uppercase;
  padding: 14px 10px 6px;
}

[data-testid="stSidebar"] .stButton > button {
  width: 100%;
  justify-content: flex-start !important;
  text-align: left !important;
  background: transparent !important;
  color: #d1fae5 !important;
  border: 1px solid transparent !important;
  border-radius: 10px !important;
  padding: 0.62rem 0.78rem !important;
  min-height: 40px !important;
  font-size: 13.5px !important;
  font-weight: 600 !important;
  letter-spacing: -0.01em;
  transition:
    background 0.18s ease,
    color 0.18s ease,
    border-color 0.18s ease,
    transform 0.18s cubic-bezier(0.22, 1, 0.36, 1) !important;
}
[data-testid="stSidebar"] .stButton > button:hover {
  background: rgba(255, 255, 255, 0.08) !important;
  border-color: rgba(167, 243, 208, 0.18) !important;
  color: #ffffff !important;
  transform: translateX(3px);
}
[data-testid="stSidebar"] .stButton > button:active {
  transform: translateX(1px) scale(0.985);
}
[data-testid="stSidebar"] .stButton > button[kind="primary"] {
  background: linear-gradient(90deg, rgba(16, 185, 129, 0.26) 0%, rgba(5, 150, 105, 0.14) 100%) !important;
  border: 1px solid rgba(52, 211, 153, 0.45) !important;
  color: #ffffff !important;
  font-weight: 700 !important;
  box-shadow: inset 3px 0 0 #34d399, 0 4px 14px rgba(0, 0, 0, 0.18) !important;
}
[data-testid="stSidebar"] .st-key-side_sign_out button {
  margin-top: 8px;
  background: rgba(255, 255, 255, 0.04) !important;
  border: 1px solid rgba(255, 255, 255, 0.14) !important;
  color: #e2e8f0 !important;
  justify-content: center !important;
  text-align: center !important;
}
[data-testid="stSidebar"] .st-key-side_sign_out button:hover {
  background: rgba(239, 68, 68, 0.18) !important;
  border-color: rgba(248, 113, 113, 0.45) !important;
  color: #fecaca !important;
  transform: none !important;
}

.srk-side-card {
  margin-top: 16px;
  padding: 13px 14px;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.055);
  border: 1px solid rgba(167, 243, 208, 0.14);
  color: rgba(236, 253, 245, 0.86);
  font-size: 11.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.srk-side-card-row {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-bottom: 9px;
}
.srk-side-card-row:last-child { margin-bottom: 0; }
.srk-side-card-label {
  font-size: 9.5px;
  font-weight: 800;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: #6ee7b7;
}
.srk-side-card-val {
  color: #ffffff;
  font-weight: 500;
}

/* ── Frosted Top Navbar / Page Header ────────────────────────── */
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 12px 18px;
  margin-bottom: 14px;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.88);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--line);
  box-shadow: 0 6px 20px rgba(15, 61, 46, 0.05);
  animation: fadeSlideDown 0.35s ease-out both;
}
.page-header h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 800;
  color: #0f3d2e;
  letter-spacing: -0.4px;
}
.page-header p {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--muted);
}
.header-pills {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.header-pill {
  background: #ffffff;
  border: 1px solid #d9e7df;
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 11px;
  font-weight: 700;
  color: #2f5243;
}
.header-pill.verified {
  background: #e8f8ef;
  color: #08764d;
  border-color: #bfe8d2;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.header-pill.verified::before {
  content: "";
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #10b981;
  animation: pulseDot 2s infinite;
}

/* Cards & KPIs */
.hero {
  background: linear-gradient(110deg, #e9f8f0 0%, #f5fbf8 100%);
  border: 1px solid #d9ede2;
  border-radius: 18px;
  padding: 22px 24px;
}
.hero h1 { margin: 0 0 8px; font-size: 25px; font-weight: 800; color: #0f3d2e; }
.hero p { margin: 0 0 12px; font-size: 13px; color: #546d62; }
.kpi {
  background: #fff;
  border: 1px solid #e2e9e5;
  border-radius: 14px;
  padding: 15px 16px;
  border-top: 3px solid var(--emerald);
}
.kpi-label { font-size: 10px; font-weight: 800; letter-spacing: .6px; color: #6c7d74; text-transform: uppercase; }
.kpi-value { font-size: 24px; font-weight: 800; color: #10251d; margin-top: 4px; }
.kpi-note { font-size: 11px; color: #7a8b82; margin-top: 2px; }
.info-card {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 16px;
}
.status-pill {
  display: inline-block;
  background: #e9f8ef;
  color: #08764d;
  border-radius: 999px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 800;
}

/* Chat bubbles with safe wrapping */
.chat-row { display: flex; gap: 8px; margin: 10px 0; align-items: flex-start; }
.chat-row.user { justify-content: flex-end; }
.chat-avatar {
  width: 28px; height: 28px; border-radius: 999px; flex: 0 0 28px;
  background: #111827; color: #facc15; font-size: 13px; font-weight: 700;
  display: flex; align-items: center; justify-content: center;
}
.chat-msg-wrap { max-width: 78%; min-width: 0; }
.chat-bubble {
  padding: 10px 14px; border-radius: 14px; font-size: 13px; line-height: 1.55;
  background: #eef4f0; color: #162921;
  white-space: normal; word-break: normal; overflow-wrap: anywhere;
}
.chat-row.user .chat-bubble {
  background: #0866e9; color: #fff; border-bottom-right-radius: 4px;
}
.chat-meta { font-size: 10px; color: #7d8b84; margin-top: 3px; padding: 0 4px; }
.chat-row.user .chat-meta { text-align: right; }

/* Keep chat input cleanly visible above the bottom edge */
[data-testid="stChatInput"] {
  border-radius: 14px !important;
  border: 1px solid #cbd9d1 !important;
  background: #ffffff !important;
  box-shadow: 0 6px 20px rgba(15, 61, 46, 0.08) !important;
}
[data-testid="stChatInput"]:focus-within {
  border-color: var(--emerald) !important;
  box-shadow: 0 0 0 3px rgba(5, 150, 105, 0.14) !important;
}

.cart-summary {
  background: #eff8f3;
  border: 1px solid #d4eadf;
  border-radius: 12px;
  padding: 10px 12px;
  color: #144732;
  margin-top: 8px;
}
.footer { text-align: center; color: #7d8b84; font-size: 11px; padding: 14px 0 6px; }
</style>
""",
    unsafe_allow_html=True,
)


def fmt_qty(value):
    try:
        number = float(value)
        return str(int(number)) if number.is_integer() else f"{number:g}"
    except (TypeError, ValueError):
        return str(value)


def inventory_rows():
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT p.product_id, p.product_name, p.strength, p.dosage_form, p.pack_size, p.stock_unit,
                   COALESCE(SUM(CASE WHEN b.expiry_date IS NULL OR b.expiry_date >= date('now')
                       THEN max(0, b.available_qty-b.blocked_qty) ELSE 0 END), 0) AS available_qty,
                   COUNT(b.batch_id) AS batch_count
            FROM products p LEFT JOIN batches b ON b.product_id=p.product_id
            WHERE p.active=1 GROUP BY p.product_id ORDER BY p.product_name
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def retailer_rows():
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT retailer_id, retailer_name, contact_person, mobile_number,
                      village_town, district, active FROM retailers ORDER BY retailer_name"""
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def dashboard_counts():
    conn = connect()
    try:
        return {
            "orders": conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            "today": conn.execute("SELECT COUNT(*) FROM orders WHERE date(created_at)=date('now','localtime')").fetchone()[0],
            "retailers": conn.execute("SELECT COUNT(*) FROM retailers WHERE active=1").fetchone()[0],
            "products": conn.execute("SELECT COUNT(*) FROM products WHERE active=1").fetchone()[0],
            "low": conn.execute(
                """SELECT COUNT(*) FROM (SELECT p.product_id,
                    COALESCE(SUM(CASE WHEN b.expiry_date IS NULL OR b.expiry_date >= date('now')
                    THEN max(0,b.available_qty-b.blocked_qty) ELSE 0 END),0) qty
                    FROM products p LEFT JOIN batches b ON b.product_id=p.product_id
                    WHERE p.active=1 GROUP BY p.product_id HAVING qty<=10)"""
            ).fetchone()[0],
        }
    finally:
        conn.close()


def retailer_orders(retailer_id, limit=100):
    conn = connect()
    try:
        rows = conn.execute(
            """SELECT o.order_id,o.created_at,o.status,
                (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id=o.order_id) AS item_count,
                (SELECT group_concat(summary, '; ') FROM
                    (SELECT p.product_name || ' (' || oi.placed_qty || ' ' || oi.stock_unit || ')' AS summary
                     FROM order_items oi JOIN products p ON p.product_id=oi.product_id
                     WHERE oi.order_id=o.order_id ORDER BY p.product_name)) AS items_summary
                FROM orders o WHERE o.retailer_id=? ORDER BY o.created_at DESC LIMIT ?""",
            (retailer_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def retailer_order_count(retailer_id):
    conn = connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM orders WHERE retailer_id=?", (retailer_id,)).fetchone()[0]
    finally:
        conn.close()


def reset_retailer_session():
    for key in ("chat_session_id", "retailer_name", "retailer_view"):
        st.session_state.pop(key, None)
    try:
        if "chat_session_id" in st.query_params:
            del st.query_params["chat_session_id"]
    except Exception:
        pass


def submit_chat_action(session_id, user_message):
    record_chat_message(session_id, "user", user_message)
    result = process_chat_message(session_id, user_message)
    record_chat_message(session_id, "assistant", result.get("reply", "Your draft has been updated."))
    return result


def focus_and_scroll_chat(msg_count: int):
    """Focus the chat input and scroll the transcript (including new images) to the bottom."""
    components.html(
        f"""
        <div id="srk-scroll-trigger-{msg_count}" style="display:none;"></div>
        <script>
        (function() {{
          const doc = window.parent.document;

          const scrollAllChatBoxes = () => {{
            const anchor = doc.getElementById("srk-chat-bottom");
            if (anchor) {{
              anchor.scrollIntoView({{ block: "end", behavior: "auto" }});
            }}

            const candidates = doc.querySelectorAll(
              '[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stVerticalBlockBorderWrapper"] > div, [data-testid="stVerticalBlock"]'
            );
            candidates.forEach((el) => {{
              const style = window.parent.getComputedStyle(el);
              const canScrollY = style.overflowY === "auto" || style.overflowY === "scroll";
              if (canScrollY && el.scrollHeight > el.clientHeight + 4) {{
                el.scrollTop = el.scrollHeight;
              }}
            }});

            const ta = doc.querySelector('[data-testid="stChatInput"] textarea');
            if (ta && doc.activeElement !== ta) {{
              ta.focus({{ preventScroll: true }});
            }}
          }};

          const runBurst = () => {{
            requestAnimationFrame(() => {{
              scrollAllChatBoxes();
              setTimeout(scrollAllChatBoxes, 80);
              setTimeout(scrollAllChatBoxes, 260);
              setTimeout(scrollAllChatBoxes, 600);
            }});
          }};

          runBurst();

          // Re-scroll if images inside the chat finish loading after initial paint
          const chatImgs = doc.querySelectorAll('[data-testid="stVerticalBlockBorderWrapper"] img');
          chatImgs.forEach((img) => {{
            if (!img.complete) {{
              img.addEventListener("load", scrollAllChatBoxes, {{ once: true }});
            }}
          }});

          // Observe DOM mutations inside the chat column for a short window
          const host = anchor ? anchor.closest('[data-testid="stVerticalBlockBorderWrapper"]') : null;
          if (host && window.parent.MutationObserver) {{
            const obs = new window.parent.MutationObserver(() => scrollAllChatBoxes());
            obs.observe(host, {{ childList: true, subtree: true }});
            setTimeout(() => obs.disconnect(), 1500);
          }}
        }})();
        </script>
        """,
        height=1,
    )


def render_retailer_login():
    left, right = st.columns([1, 1.05], gap="large")
    with left:
        st.markdown(
            f"""
            <div class="hero" style="min-height:420px;display:flex;flex-direction:column;justify-content:space-between;">
              <div>
                <div class="srk-side-brand" style="border-bottom-color:#cde4d8;">
                  <div class="srk-side-logo">✚</div>
                  <div>
                    <div class="srk-side-title" style="color:#0f3d2e;">{AGENCY}</div>
                    <div class="srk-side-loc" style="color:#08764d;">WHOLESALE HEALTHCARE</div>
                  </div>
                </div>
                <h1>Reliable Wholesale Medicines</h1>
                <p>Direct ordering portal for approved retail medical stores in English and Telugu.</p>
                <p><b>1.</b> Verify shop &nbsp;·&nbsp; <b>2.</b> List medicines &nbsp;·&nbsp; <b>3.</b> Review cart &nbsp;·&nbsp; <b>4.</b> Confirm order</p>
              </div>
              <div style="font-size:12px;color:#3f5e50;">Licensed B2B wholesale distributor · Tanuku, AP</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with right:
        with st.container(border=True):
            st.subheader("Retailer verification")
            st.caption("Only approved and registered medical shops can place orders.")
            with st.form("retailer_login", clear_on_submit=False):
                shop_name = st.text_input("Registered medical shop name *", placeholder="e.g., Padmavathi Medicals")
                town = st.text_input("Town / village *", placeholder="e.g., Tanuku")
                submitted = st.form_submit_button("Verify shop & continue", type="primary", use_container_width=True)
            if submitted:
                if not shop_name.strip() or not town.strip():
                    st.error("Enter both your registered shop name and town/village.")
                else:
                    result = create_chat_session(shop_name.strip(), town.strip())
                    if result.get("matched"):
                        st.session_state.chat_session_id = result["session_id"]
                        st.session_state.retailer_name = result["retailer"]["retailer_name"]
                        st.session_state.retailer_view = "New order"
                        try:
                            st.query_params["chat_session_id"] = result["session_id"]
                        except Exception:
                            pass
                        st.rerun()
                    elif result.get("ambiguous"):
                        st.warning("Multiple shops match that name. Confirm your town/village:")
                        for opt in result.get("matches", []):
                            st.write(f"• {opt['retailer_name']} — {opt.get('village_town') or 'Town not recorded'}")
                    else:
                        st.error("Shop not found in the approved retailer list.")
                        if result.get("suggestions"):
                            st.info("Did you mean: " + ", ".join(result["suggestions"]))
            st.caption(f"Support: {PHONE} · {EMAIL} · {ADDRESS}")


def render_cart_panel(session_id: str, session: dict):
    st.markdown("### Your shopping cart")
    st.caption("Adjust quantities or remove items. Stock is deducted only after confirmation.")
    state = session["state"]
    cart = state.get("cart", [])
    pending = state.get("pending")
    phase = state.get("phase", "COLLECTING")

    with st.container(border=True):
        if not cart:
            st.info("Your cart is empty. Tell the assistant what medicines you need.")
        else:
            for item in cart:
                pid = item["product_id"]
                unit = item.get("stock_unit") or "units"
                qty = float(item["quantity"])
                c_name, c_minus, c_qty, c_plus, c_del = st.columns([4.0, 1.0, 1.0, 1.0, 1.0], vertical_alignment="center")
                with c_name:
                    st.markdown(
                        f"**{html.escape(str(item['product_name']))}**  \n"
                        f"<span style='color:#64756d;font-size:12px;'>{html.escape(str(unit))}</span>",
                        unsafe_allow_html=True,
                    )
                with c_minus:
                    if st.button("−", key=f"dec_{pid}", use_container_width=True, help="Decrease by 1"):
                        try:
                            new_qty = qty - 1
                            set_cart_quantity(session_id, pid, new_qty)
                            msg = (
                                f"Cart updated: removed {item['product_name']} from draft."
                                if new_qty <= 0
                                else f"Cart updated: {item['product_name']} is now {fmt_qty(new_qty)} {unit}."
                            )
                            record_chat_message(session_id, "assistant", msg)
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))
                with c_qty:
                    st.markdown(f"<div style='text-align:center;font-weight:700;'>{fmt_qty(qty)}</div>", unsafe_allow_html=True)
                with c_plus:
                    if st.button("+", key=f"inc_{pid}", use_container_width=True, help="Increase by 1"):
                        try:
                            new_qty = qty + 1
                            set_cart_quantity(session_id, pid, new_qty)
                            record_chat_message(session_id, "assistant", f"Cart updated: {item['product_name']} is now {fmt_qty(new_qty)} {unit}.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))
                with c_del:
                    if st.button("✕", key=f"del_{pid}", use_container_width=True, help="Remove item"):
                        remove_cart_item(session_id, pid)
                        record_chat_message(session_id, "assistant", f"Cart updated: removed {item['product_name']} from draft.")
                        st.rerun()

            total_units = sum(float(x["quantity"]) for x in cart)
            noun = "medicine" if len(cart) == 1 else "medicines"
            st.markdown(
                f"<div class='cart-summary'><b>Draft summary:</b> {len(cart)} {noun} · <b>{fmt_qty(total_units)}</b> total units</div>",
                unsafe_allow_html=True,
            )

            if phase == "AWAITING_CONFIRMATION":
                st.warning("Confirming places the order and deducts stock.")
                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Confirm order", type="primary", use_container_width=True):
                        res = submit_chat_action(session_id, "yes, place order")
                        if res.get("conversation_status") == "ORDER_PLACED":
                            st.toast(f"Order {res['order']['order_id']} placed", icon="✅")
                        st.rerun()
                with b2:
                    if st.button("Keep editing", use_container_width=True):
                        submit_chat_action(session_id, "no")
                        st.rerun()
            else:
                can_review = not pending and not state.get("pending_quantity")
                if st.button("Review & Place Order", type="primary", use_container_width=True, disabled=not can_review):
                    submit_chat_action(session_id, "no more")
                    st.rerun()
                if not can_review:
                    st.caption("Finish the pending quantity or partial-stock reply first.")

        if pending:
            st.warning(
                f"Pending stock reply: {pending.get('product_name')} — "
                f"{fmt_qty(pending.get('available_qty', 0))} {pending.get('stock_unit', 'units')} available."
            )


def render_chat_panel(session_id: str):
    st.markdown("### Chat with SRK assistant")
    st.caption("Ordering assistant for English or Telugu — type directly below.")
    latest = _get_session(session_id)
    messages = latest["state"].get("messages", []) if latest else []

    with st.container(height=360, border=True):
        st.markdown(
            """
            <div style="display:flex;align-items:center;justify-content:space-between;padding-bottom:8px;margin-bottom:10px;border-bottom:1px solid #e6ece8;">
              <b>✦ SRK AI Support</b>
              <span class="status-pill">● Online</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        for idx, msg in enumerate(messages):
            role = msg.get("role", "assistant")
            safe = html.escape(str(msg.get("content", ""))).replace("\n", "<br>")
            meta = "Just now" if idx == len(messages) - 1 else ""
            if role == "user":
                st.markdown(
                    f"""
                    <div class="chat-row user">
                      <div class="chat-msg-wrap">
                        <div class="chat-bubble">{safe}</div>
                        <div class="chat-meta">{meta}</div>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"""
                    <div class="chat-row">
                      <div class="chat-avatar">✦</div>
                      <div class="chat-msg-wrap">
                        <div class="chat-bubble">{safe}</div>
                        <div class="chat-meta">SRK assistant{(' · ' + meta) if meta else ''}</div>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    prompt = st.chat_input("Type a medicine name or quantity…")
    if prompt:
        with st.spinner("Checking stock…"):
            try:
                res = submit_chat_action(session_id, prompt)
                if res.get("conversation_status") == "ORDER_PLACED" and res.get("order"):
                    st.toast(f"Order {res['order']['order_id']} placed", icon="✅")
            except Exception as exc:
                record_chat_message(session_id, "assistant", f"Could not process that: {exc}")
        st.rerun()

    focus_and_scroll_chat(len(messages))


def render_retailer():
    if not st.session_state.get("chat_session_id"):
        try:
            resume_id = st.query_params.get("chat_session_id")
        except Exception:
            resume_id = None
        if resume_id and _get_session(resume_id):
            resumed = _get_session(resume_id)
            st.session_state.chat_session_id = resume_id
            conn = connect()
            try:
                row = conn.execute("SELECT retailer_name FROM retailers WHERE retailer_id=?", (resumed["retailer_id"],)).fetchone()
                st.session_state.retailer_name = row[0] if row else "Retailer"
            finally:
                conn.close()
        elif resume_id:
            try:
                del st.query_params["chat_session_id"]
            except Exception:
                pass

    if not st.session_state.get("chat_session_id"):
        render_retailer_login()
        return

    session_id = st.session_state.chat_session_id
    session = _get_session(session_id)
    if not session:
        st.error("Session expired. Please sign in again.")
        if st.button("Sign in again"):
            reset_retailer_session()
            st.rerun()
        return

    retailer_id = session["retailer_id"]
    retailer_name = st.session_state.get("retailer_name", "Retailer")
    view = st.session_state.get("retailer_view", "New order")

    st.markdown(
        f"""
        <div class="page-header">
          <div><h2>{html.escape(retailer_name)}</h2><p>{TAGLINE}</p></div>
          <div class="header-pills">
            <span class="header-pill">English | తెలుగు</span>
            <span class="header-pill verified">Verified Retailer</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if view == "Home":
        orders = retailer_orders(retailer_id, 5)
        cart = session["state"].get("cart", [])
        c1, c2, c3 = st.columns(3)
        c1.markdown(f'<div class="kpi"><div class="kpi-label">Draft items</div><div class="kpi-value">{len(cart)}</div><div class="kpi-note">Unsubmitted</div></div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="kpi"><div class="kpi-label">Orders placed</div><div class="kpi-value">{retailer_order_count(retailer_id)}</div><div class="kpi-note">Confirmed</div></div>', unsafe_allow_html=True)
        last_status = orders[0]["status"] if orders else "NONE"
        c3.markdown(f'<div class="kpi"><div class="kpi-label">Latest status</div><div class="kpi-value"><span class="status-pill">{last_status}</span></div><div class="kpi-note">{orders[0]["order_id"] if orders else "No orders yet"}</div></div>', unsafe_allow_html=True)
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("Start a new order", type="primary"):
            st.session_state.retailer_view = "New order"
            st.rerun()
        if orders:
            st.dataframe(
                [{"Order": o["order_id"], "Date": o["created_at"], "Items": o["items_summary"] or "—", "Status": o["status"]} for o in orders],
                use_container_width=True,
                hide_index=True,
            )
        return

    if view == "My orders":
        orders = retailer_orders(retailer_id, 200)
        if not orders:
            st.info("No confirmed orders yet.")
            return
        st.dataframe(
            [{"Order": o["order_id"], "Date": o["created_at"], "Items": o["items_summary"] or "—", "Status": o["status"]} for o in orders],
            use_container_width=True,
            hide_index=True,
        )
        chosen = st.selectbox("Order details", [o["order_id"] for o in orders])
        detail = get_order(chosen)
        if detail and detail["order"]["retailer_id"] == retailer_id:
            st.dataframe(
                [{"Medicine": i["product_name"], "Qty": fmt_qty(i["placed_qty"]), "Unit": i["stock_unit"]} for i in detail["items"]],
                use_container_width=True,
                hide_index=True,
            )
        return

    if view == "Contact":
        a, b = st.columns(2)
        a.markdown(f'<div class="info-card"><b>Phone</b><br>{PHONE}</div>', unsafe_allow_html=True)
        b.markdown(f'<div class="info-card"><b>Email</b><br>{EMAIL}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="info-card" style="margin-top:12px;"><b>Address</b><br>{ADDRESS}</div>', unsafe_allow_html=True)
        return

    chat_col, cart_col = st.columns([1.65, 1], gap="medium")
    with chat_col:
        render_chat_panel(session_id)
    with cart_col:
        render_cart_panel(session_id, session)


def render_admin():
    st.markdown(
        """
        <div class="page-header">
          <div><h2>Admin workspace</h2><p>Orders, inventory, and retailer imports</p></div>
          <div class="header-pills">
            <span class="header-pill verified">Admin Portal</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    expected = os.getenv("ADMIN_PASSWORD", "")
    if not expected:
        st.error("ADMIN_PASSWORD is not configured.")
        return
    if not st.session_state.get("admin_authenticated"):
        with st.form("admin_login"):
            pw = st.text_input("Admin password", type="password")
            if st.form_submit_button("Sign in", type="primary"):
                if pw == expected:
                    st.session_state.admin_authenticated = True
                    st.rerun()
                st.error("Incorrect password.")
        return

    if st.button("Sign out"):
        st.session_state.admin_authenticated = False
        st.rerun()

    counts = dashboard_counts()
    cols = st.columns(5)
    for col, (label, val) in zip(
        cols,
        [
            ("Orders", counts["orders"]),
            ("Today", counts["today"]),
            ("Retailers", counts["retailers"]),
            ("Medicines", counts["products"]),
            ("Low stock", counts["low"]),
        ],
    ):
        col.markdown(f'<div class="kpi"><div class="kpi-label">{label}</div><div class="kpi-value">{val}</div></div>', unsafe_allow_html=True)

    tabs = st.tabs(["Orders", "Inventory", "Retailers", "Import"])
    with tabs[0]:
        orders = list_orders(500)
        if orders:
            st.dataframe(orders, use_container_width=True, hide_index=True)
    with tabs[1]:
        inv = inventory_rows()
        if inv:
            st.dataframe(inv, use_container_width=True, hide_index=True)
    with tabs[2]:
        rets = retailer_rows()
        if rets:
            st.dataframe(rets, use_container_width=True, hide_index=True)
    with tabs[3]:
        inv_file = st.file_uploader("Inventory (.xlsx)", type=["xlsx"], key="inv_xlsx")
        if st.button("Import inventory", disabled=inv_file is None, type="primary"):
            st.success(f"Imported {import_inventory(inv_file.getvalue())['imported_products']} products.")
        ret_file = st.file_uploader("Retailers (.xlsx)", type=["xlsx"], key="ret_xlsx")
        if st.button("Import retailers", disabled=ret_file is None):
            st.success(f"Imported {import_retailers(ret_file.getvalue())['imported_retailers']} retailers.")


def main():
    st.session_state.setdefault("portal_mode", "Retailer ordering")
    st.session_state.setdefault("retailer_view", "New order")

    with st.sidebar:
        st.markdown(
            f"""
            <div class="srk-side-brand">
              <div class="srk-side-logo">✚</div>
              <div>
                <div class="srk-side-title">{AGENCY}</div>
                <div class="srk-side-loc">Tanuku · Andhra Pradesh</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="srk-side-section">Portal</div>', unsafe_allow_html=True)
        for mode_label, mode_val, icon in [
            ("Retailer ordering", "Retailer ordering", "🏪"),
            ("Admin workspace", "Admin dashboard", "🛡️"),
        ]:
            is_active = st.session_state.portal_mode == mode_val
            if st.button(
                f"{icon}  {mode_label}",
                key=f"side_mode_{mode_val.lower().replace(' ', '_')}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                if not is_active:
                    st.session_state.portal_mode = mode_val
                    st.rerun()

        if st.session_state.portal_mode == "Retailer ordering" and st.session_state.get("chat_session_id"):
            st.markdown('<div class="srk-side-section">Menu</div>', unsafe_allow_html=True)
            menu_items = [
                ("New order", "💬"),
                ("Home", "📊"),
                ("My orders", "📦"),
                ("Contact", "📞"),
            ]
            for view_name, icon in menu_items:
                is_current = st.session_state.retailer_view == view_name
                if st.button(
                    f"{icon}  {view_name}",
                    key=f"side_view_{view_name.lower().replace(' ', '_')}",
                    type="primary" if is_current else "secondary",
                    use_container_width=True,
                ):
                    if not is_current:
                        st.session_state.retailer_view = view_name
                        st.rerun()

            if st.button("Sign out", key="side_sign_out", use_container_width=True):
                reset_retailer_session()
                st.rerun()

        st.markdown(
            f"""
            <div class="srk-side-card">
              <div class="srk-side-card-row">
                <span class="srk-side-card-label">Support Line</span>
                <span class="srk-side-card-val">{PHONE}</span>
              </div>
              <div class="srk-side-card-row">
                <span class="srk-side-card-label">Email</span>
                <span class="srk-side-card-val">{EMAIL}</span>
              </div>
              <div class="srk-side-card-row">
                <span class="srk-side-card-label">Branch</span>
                <span class="srk-side-card-val">{ADDRESS}</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if st.session_state.portal_mode == "Retailer ordering":
        render_retailer()
    else:
        render_admin()

    st.markdown('<div class="footer">SRK Enterprisers · Prices are not displayed on this portal</div>', unsafe_allow_html=True)


if __name__ == "__main__":
    main()