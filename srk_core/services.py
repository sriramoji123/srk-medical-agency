import re
import uuid
import json
from datetime import datetime, timezone
from difflib import SequenceMatcher
from .db import connect, transaction

def now():
    return datetime.now(timezone.utc).isoformat()

def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()

def validate_retailer(shop_name, town=None):
    key = normalize(shop_name)
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM retailers WHERE active=1 AND normalized_name=?",
            (key,)
        ).fetchall()
        if town and len(rows) != 1:
            t = normalize(town)
            rows = [r for r in conn.execute(
                "SELECT * FROM retailers WHERE active=1 AND normalized_name=?",
                (key,)
            ).fetchall() if t in normalize(r["village_town"] or "")]
        if len(rows) == 1:
            r = dict(rows[0])
            return {"matched": True, "retailer": r}
        if len(rows) > 1:
            return {"matched": False, "ambiguous": True,
                    "matches": [{"retailer_id":r["retailer_id"],"retailer_name":r["retailer_name"],"village_town":r["village_town"]} for r in rows]}
        # Fuzzy suggestions are suggestions only; never authorize from fuzzy match.
        all_rows = conn.execute("SELECT retailer_name FROM retailers WHERE active=1").fetchall()
        suggestions = sorted(
            [{"name":r["retailer_name"],"score":SequenceMatcher(None,key,normalize(r["retailer_name"])).ratio()} for r in all_rows],
            key=lambda x:x["score"], reverse=True
        )[:3]
        return {"matched": False, "suggestions": [x["name"] for x in suggestions if x["score"] >= .65]}
    finally:
        conn.close()

def search_products(query, limit=10):
    q = normalize(query)
    conn = connect()
    try:
        rows = conn.execute("""
          SELECT DISTINCT p.* FROM products p
          LEFT JOIN product_aliases a ON a.product_id=p.product_id
          WHERE p.active=1 AND (
            lower(p.product_name) LIKE ? OR lower(coalesce(p.active_ingredient,'')) LIKE ?
            OR a.normalized_alias LIKE ?
          ) LIMIT ?
        """, (f"%{q}%",f"%{q}%",f"%{q}%",limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def stock_for_product(conn, product_id):
    rows = conn.execute("""
      SELECT batch_id,batch_no,expiry_date,available_qty,blocked_qty,
             max(0, available_qty-blocked_qty) AS sellable_qty
      FROM batches
      WHERE product_id=? AND (expiry_date IS NULL OR expiry_date >= date('now'))
      ORDER BY CASE WHEN expiry_date IS NULL THEN 1 ELSE 0 END, expiry_date ASC
    """, (product_id,)).fetchall()
    return rows

def check_stock(items):
    conn = connect()
    try:
        result=[]
        for item in items:
            p=conn.execute("SELECT product_id,product_name,stock_unit FROM products WHERE product_id=? AND active=1",(item["product_id"],)).fetchone()
            if not p:
                result.append({"product_id":item["product_id"],"found":False,"available_qty":0})
                continue
            batches=stock_for_product(conn,item["product_id"])
            available=sum(float(b["sellable_qty"]) for b in batches)
            result.append({"product_id":p["product_id"],"product_name":p["product_name"],
                           "requested_qty":item["quantity"],"available_qty":available,
                           "stock_unit":p["stock_unit"],"available":available >= item["quantity"]})
        return result
    finally:
        conn.close()

def place_order(retailer_id, items, idempotency_key, channel="WEB_CHAT"):
    if not items:
        raise ValueError("At least one order item is required")
    with transaction() as conn:
        existing=conn.execute("SELECT * FROM orders WHERE idempotency_key=?",(idempotency_key,)).fetchone()
        if existing:
            return {"order_id":existing["order_id"],"status":existing["status"],"duplicate_request":True}
        retailer=conn.execute("SELECT retailer_id FROM retailers WHERE retailer_id=? AND active=1",(retailer_id,)).fetchone()
        if not retailer:
            raise ValueError("Retailer is not active or does not exist")

        # Recheck all lines inside the write transaction before changing any stock.
        prepared=[]
        for item in items:
            p=conn.execute("SELECT * FROM products WHERE product_id=? AND active=1",(item["product_id"],)).fetchone()
            if not p:
                raise ValueError(f"Unknown or inactive product: {item['product_id']}")
            qty=float(item["quantity"])
            if qty <= 0:
                raise ValueError("Quantity must be greater than zero")
            batches=stock_for_product(conn,item["product_id"])
            available=sum(float(b["sellable_qty"]) for b in batches)
            if available < qty:
                raise ValueError(f"Insufficient stock for {p['product_name']}: requested {qty}, available {available}")
            prepared.append((p,qty,batches))

        order_id="SRK-"+datetime.now().strftime("%Y%m%d")+"-"+uuid.uuid4().hex[:6].upper()
        conn.execute("INSERT INTO orders(order_id,retailer_id,created_at,status,idempotency_key,channel) VALUES(?,?,?,?,?,?)",
                     (order_id,retailer_id,now(),"PLACED",idempotency_key,channel))
        placed=[]
        for p,qty,batches in prepared:
            cur=conn.execute("INSERT INTO order_items(order_id,product_id,requested_qty,placed_qty,stock_unit) VALUES(?,?,?,?,?)",
                             (order_id,p["product_id"],qty,qty,p["stock_unit"]))
            order_item_id=cur.lastrowid
            remaining=qty
            allocations=[]
            for b in batches:  # FEFO ordering
                take=min(remaining,float(b["sellable_qty"]))
                if take <= 0: continue
                before=float(b["available_qty"])
                after=before-take
                conn.execute("UPDATE batches SET available_qty=? WHERE batch_id=?",(after,b["batch_id"]))
                conn.execute("INSERT INTO order_item_batches(order_item_id,batch_id,deducted_qty) VALUES(?,?,?)",
                             (order_item_id,b["batch_id"],take))
                conn.execute("""INSERT INTO stock_movements(batch_id,order_id,quantity_delta,before_qty,after_qty,reason,created_at)
                                VALUES(?,?,?,?,?,?,?)""",
                             (b["batch_id"],order_id,-take,before,after,"ORDER_PLACED",now()))
                allocations.append({"batch_no":b["batch_no"],"quantity":take})
                remaining-=take
                if remaining <= 0: break
            placed.append({"product_id":p["product_id"],"product_name":p["product_name"],
                           "quantity":qty,"stock_unit":p["stock_unit"],"batches":allocations})
        return {"order_id":order_id,"status":"PLACED","retailer_id":retailer_id,"items":placed}

def list_orders(limit=100):
    conn=connect()
    try:
        rows=conn.execute("""
          SELECT o.order_id,o.created_at,o.status,r.retailer_name,r.retailer_id,
                 (SELECT group_concat(item_summary, '; ')
                    FROM (SELECT p.product_name || ' (' || oi.placed_qty || ' ' || oi.stock_unit || ')' AS item_summary
                          FROM order_items oi JOIN products p ON p.product_id=oi.product_id
                          WHERE oi.order_id=o.order_id ORDER BY p.product_name)) AS items_summary
          FROM orders o JOIN retailers r ON r.retailer_id=o.retailer_id
          ORDER BY o.created_at DESC LIMIT ?
        """,(limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def get_order(order_id):
    conn=connect()
    try:
        order=conn.execute("""
          SELECT o.*,r.retailer_name FROM orders o JOIN retailers r ON r.retailer_id=o.retailer_id
          WHERE o.order_id=?
        """,(order_id,)).fetchone()
        if not order: return None
        items=conn.execute("""
          SELECT oi.*,p.product_name FROM order_items oi JOIN products p ON p.product_id=oi.product_id
          WHERE oi.order_id=?
        """,(order_id,)).fetchall()
        return {"order":dict(order),"items":[dict(x) for x in items]}
    finally:
        conn.close()
