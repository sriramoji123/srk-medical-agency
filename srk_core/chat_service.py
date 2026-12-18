import json, uuid, re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from .db import connect, transaction
from .services import normalize, search_products, stock_for_product, place_order
from .groq_agent import extract_order_items


def _now():
    return datetime.now(timezone.utc).isoformat()


def create_chat_session(shop_name: str, town: str | None = None):
    from .services import validate_retailer
    result = validate_retailer(shop_name, town)
    if not result.get("matched"):
        return {"matched": False, **result}
    retailer = result["retailer"]
    session_id = "CHAT-" + uuid.uuid4().hex[:12].upper()
    state = {"pending": None, "pending_queue": [], "pending_quantity": None,
             "cart": [], "out_of_stock": [], "unmatched": [], "phase": "COLLECTING"}
    with transaction() as conn:
        conn.execute("INSERT INTO chat_sessions(session_id,retailer_id,state_json,updated_at) VALUES(?,?,?,?)",
                     (session_id, retailer["retailer_id"], json.dumps(state), _now()))
    return {"matched": True, "session_id": session_id,
            "retailer": {"retailer_id": retailer["retailer_id"], "retailer_name": retailer["retailer_name"]},
            "reply": f"Welcome {retailer['retailer_name']}. Tell me the medicines you need. You can provide quantities now or one medicine at a time. I will check availability as we go. I will not place the order until you confirm."}


def _get_session(session_id):
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM chat_sessions WHERE session_id=?", (session_id,)).fetchone()
        if not row: return None
        data = dict(row); data["state"] = json.loads(data.pop("state_json") or "{}")
        return data
    finally: conn.close()


def _save_state(session_id, state):
    with transaction() as conn:
        conn.execute("UPDATE chat_sessions SET state_json=?,updated_at=? WHERE session_id=?",
                     (json.dumps(state), _now(), session_id))


def _best_product(query):
    candidates = search_products(query, limit=20)
    if not candidates: return None, []
    nq = normalize(query); ranked=[]; conn=connect()
    try:
        for p in candidates:
            name=normalize(p.get("product_name", ""))
            score=SequenceMatcher(None,nq,name).ratio()
            aliases=conn.execute("SELECT normalized_alias FROM product_aliases WHERE product_id=?",(p["product_id"],)).fetchall()
            for a in aliases: score=max(score,SequenceMatcher(None,nq,a["normalized_alias"]).ratio())
            if nq and (nq in name or name in nq): score=max(score,.88)
            ranked.append((score,p))
    finally: conn.close()
    ranked.sort(key=lambda x:x[0],reverse=True)
    if ranked[0][0] < .48: return None,[x[1] for x in ranked[:3]]
    if len(ranked)>1 and ranked[0][0]-ranked[1][0]<.06 and ranked[1][0]>=.55: return None,[x[1] for x in ranked[:3]]
    return ranked[0][1],[]


def _available(product_id):
    conn=connect()
    try: return sum(float(b["sellable_qty"]) for b in stock_for_product(conn,product_id))
    finally: conn.close()


def _cart_qty(state, product_id):
    return sum(float(x["quantity"]) for x in state.get("cart",[]) if x["product_id"]==product_id)


def _add_product(state, product, qty):
    existing=next((x for x in state["cart"] if x["product_id"]==product["product_id"]),None)
    if existing: existing["quantity"] += float(qty)
    else: state["cart"].append({"product_id":product["product_id"],"product_name":product["product_name"],
                                "quantity":float(qty),"stock_unit":product.get("stock_unit") or "units"})


def _partial_prompt(p):
    return (f"{p['product_name']}: you requested {p['requested_qty']:g} {p['stock_unit']}, "
            f"but only {p['available_qty']:g} {p['stock_unit']} are available. "
            f"Would you like to add {p['available_qty']:g} instead? Reply yes or no.")


def _yes(text):
    return normalize(text) in {"yes","yeah","yep","ok","okay","accept","accept it","send it","send available","yes please","okay send","fine","confirm","confirm order","place order","yes place order"}


def _no(text):
    t=normalize(text)
    return t in {"no","no thanks","skip","reject","dont want","do not want","cancel this item","no more","thats all","that is all","done","finish"} or t.startswith("skip ")


def _quantity_from_text(text):
    m=re.search(r"\b(\d+(?:\.\d+)?)\b",text)
    return float(m.group(1)) if m else None


def _stock_decision(state, product, qty):
    unit=product.get("stock_unit") or "units"
    available=max(0,_available(product["product_id"])-_cart_qty(state,product["product_id"]))
    if available <= 0:
        state.setdefault("out_of_stock",[]).append(product["product_id"])
        return {"reply":f"{product['product_name']}: currently out of stock. I have not added it to your order.","status":"OUT_OF_STOCK"}
    if available < qty:
        return {"pending":{"product_id":product["product_id"],"product_name":product["product_name"],
                           "requested_qty":float(qty),"available_qty":available,"stock_unit":unit},
                "reply":f"{product['product_name']}: requested {qty:g} {unit}; currently {available:g} {unit} available. "
                        f"Would you like to add {available:g} {unit} instead? Reply yes or no.","status":"PARTIAL_STOCK"}
    _add_product(state,product,qty)
    return {"reply":f"{product['product_name']}: {qty:g} {unit} available and added to your draft order. No stock has been deducted yet.","status":"AVAILABLE"}


def _cart_summary(state):
    if not state.get("cart"): return "Your draft order is currently empty."
    return "Draft order: " + "; ".join(f"{x['product_name']} – {x['quantity']:g} {x['stock_unit']}" for x in state["cart"])+"."


def _ask_more(state, prefix=""):
    state["phase"]="COLLECTING"
    return (prefix+"\n" if prefix else "")+_cart_summary(state)+"\nWould you like to add any more medicines? Say 'no more' when you have finished."


def _ask_confirmation(session, state, prefix=""):
    if not state.get("cart"):
        state["phase"]="COLLECTING"; _save_state(session["session_id"],state)
        return {"session_id":session["session_id"],"reply":(prefix+"\n" if prefix else "")+"Your draft order is empty. You can tell me a medicine to add.","conversation_status":"COLLECTING","items":[]}
    state["phase"]="AWAITING_CONFIRMATION"; _save_state(session["session_id"],state)
    return {"session_id":session["session_id"],"reply":(prefix+"\n" if prefix else "")+_cart_summary(state)+"\nCan I place this order? Reply 'yes, place order' to confirm or 'no' to keep editing.",
            "conversation_status":"AWAITING_CONFIRMATION","cart":state["cart"]}


def _place_confirmed(session,state):
    totals={}
    for line in state.get("cart",[]): totals[line["product_id"]]=totals.get(line["product_id"],0)+float(line["quantity"])
    try:
        order=place_order(session["retailer_id"],[{"product_id":pid,"quantity":qty} for pid,qty in totals.items()],
                          "CHAT-"+uuid.uuid4().hex,"WEB_CHAT")
    except ValueError as exc:
        state["phase"]="COLLECTING"; _save_state(session["session_id"],state)
        return {"session_id":session["session_id"],"reply":f"I couldn't place the order because stock changed: {exc}. Your draft has been retained. Please review the quantities.","conversation_status":"STOCK_RECHECK_REQUIRED","cart":state.get("cart",[])}
    state["cart"]=[]; state["phase"]="COLLECTING"; _save_state(session["session_id"],state)
    lines="; ".join(f"{x['product_name']} ({x['quantity']:g} {x['stock_unit']})" for x in order["items"])
    return {"session_id":session["session_id"],"reply":f"Order placed successfully. Order ID: {order['order_id']}. Items: {lines}. Stock has now been deducted. Would you like to start another order?",
            "conversation_status":"ORDER_PLACED","order":order,"cart":[]}


def process_chat_message(session_id: str, message: str):
    session=_get_session(session_id)
    if not session: raise ValueError("Chat session not found. Start a new conversation.")
    message=(message or "").strip()
    if not message: raise ValueError("Message cannot be empty")
    state=session["state"]; phase=state.get("phase","COLLECTING")

    # Awaiting the quantity for a medicine name that the retailer already supplied.
    if state.get("pending_quantity"):
        qty=_quantity_from_text(message)
        if qty is None or qty<=0:
            return {"session_id":session_id,"reply":f"Please tell me the quantity needed for {state['pending_quantity']['product_name']} (for example, 2 strips).","conversation_status":"WAITING_FOR_QUANTITY","items":[]}
        p=state.pop("pending_quantity")
        decision=_stock_decision(state,p["product"],qty)
        if decision.get("pending"):
            state["pending"]=decision["pending"]; state["phase"]="WAITING_FOR_PARTIAL"
            _save_state(session_id,state)
            return {"session_id":session_id,"reply":decision["reply"],"conversation_status":"WAITING_FOR_PARTIAL_ACCEPTANCE","pending_item":state["pending"]}
        _save_state(session_id,state)
        return {"session_id":session_id,"reply":_ask_more(state,decision["reply"]),"conversation_status":"COLLECTING","cart":state["cart"]}

    # Resolve a partial-stock decision. Acceptance adds to the draft only; it never places an order.
    if state.get("pending"):
        p=state["pending"]
        if _yes(message):
            product={"product_id":p["product_id"],"product_name":p["product_name"],"stock_unit":p["stock_unit"]}
            _add_product(state,product,p["available_qty"]); prefix=f"Added {p['available_qty']:g} {p['stock_unit']} of {p['product_name']} to your draft order."
        elif _no(message): prefix=f"Skipped {p['product_name']}."
        else:
            return {"session_id":session_id,"reply":f"Please reply yes to add {p['available_qty']:g} {p['stock_unit']} of {p['product_name']}, or no to skip it.","conversation_status":"WAITING_FOR_PARTIAL_ACCEPTANCE","pending_item":p}
        state["pending"]=None; state["phase"]="COLLECTING"
        _save_state(session_id,state)
        return {"session_id":session_id,"reply":_ask_more(state,prefix),"conversation_status":"COLLECTING","cart":state["cart"]}

    # Final order confirmation is the only point at which stock is deducted.
    if phase=="AWAITING_CONFIRMATION":
        if _yes(message): return _place_confirmed(session,state)
        if _no(message):
            state["phase"]="COLLECTING"; _save_state(session_id,state)
            return {"session_id":session_id,"reply":"No problem. Your draft order is unchanged. Tell me another medicine or quantity to add, or say 'no more' when finished.","conversation_status":"COLLECTING","cart":state["cart"]}

    if phase=="AWAITING_MORE" and _no(message):
        return _ask_confirmation(session,state)

    # Allow simple 'no more/done' to move from collecting into final confirmation.
    if _no(message): return _ask_confirmation(session,state)

    # Parse the new medicine request. A missing quantity is not an error: ask for it and retain the product.
    try: extracted=extract_order_items(message)
    except Exception as exc: raise RuntimeError(f"Could not understand the order: {exc}")
    lines=extracted.get("items",[])
    # Fallback for simple catalogue-name messages if the LLM returns no structured line.
    # This lets messages such as "Azithromycin 500" or "I need Azithromycin 500" proceed to quantity collection.
    if not lines:
        cleaned=re.sub(r"\b(i need|i want|please send|send me|need|want|please|order)\b", " ", message, flags=re.I)
        cleaned=re.sub(r"\s+", " ", cleaned).strip(" .,!?-")
        fallback_product, fallback_alternatives = _best_product(cleaned) if cleaned else (None, [])
        if fallback_product:
            lines=[{"product_query":fallback_product["product_name"],"quantity":None}]
        elif fallback_alternatives:
            names=", ".join(p["product_name"] for p in fallback_alternatives)
            return {"session_id":session_id,"reply":f"I couldn't confidently identify that medicine. Did you mean {names}? Please specify the exact product.","conversation_status":"NEEDS_PRODUCT_CLARIFICATION","items":[]}
        else:
            return {"session_id":session_id,"reply":extracted.get("clarification") or "Please tell me the medicine name. You can provide the quantity in your next message.","conversation_status":"NEEDS_CLARIFICATION","items":[]}
    replies=[]; checked=[]
    for line in lines:
        query=str(line.get("product_query") or "").strip(); qty=line.get("quantity")
        if not query:
            replies.append("I couldn't identify the medicine. Please provide its name and strength."); continue
        product,alternatives=_best_product(query)
        if not product:
            if alternatives:
                names=", ".join(p["product_name"] for p in alternatives)
                replies.append(f"I couldn't confidently match '{query}'. Did you mean {names}?")
                checked.append({"productQuery":query,"status":"NEEDS_PRODUCT_CLARIFICATION","suggestions":[p["product_name"] for p in alternatives]})
            else:
                replies.append(f"{query} is not in our product catalogue. I have not added it to your draft.")
                state.setdefault("unmatched",[]).append(query); checked.append({"productQuery":query,"status":"NOT_IN_CATALOGUE"})
            continue
        if not isinstance(qty,(int,float)) or qty<=0:
            state["pending_quantity"]={"product":{"product_id":product["product_id"],"product_name":product["product_name"],"stock_unit":product.get("stock_unit") or "units"}}
            state["phase"]="WAITING_FOR_QUANTITY"; _save_state(session_id,state)
            return {"session_id":session_id,"reply":f"I found {product['product_name']}. How many {product.get('stock_unit') or 'units'} do you need?", "conversation_status":"WAITING_FOR_QUANTITY","product":{"product_id":product["product_id"],"product_name":product["product_name"]}}
        decision=_stock_decision(state,product,float(qty)); replies.append(decision["reply"])
        checked.append({"productId":product["product_id"],"productName":product["product_name"],"requestedQty":qty,"status":decision["status"]})
        if decision.get("pending"):
            state["pending"]=decision["pending"]; state["phase"]="WAITING_FOR_PARTIAL"; _save_state(session_id,state)
            return {"session_id":session_id,"reply":"\n".join(replies),"conversation_status":"WAITING_FOR_PARTIAL_ACCEPTANCE","pending_item":state["pending"],"items":checked}
    state["phase"]="COLLECTING"; _save_state(session_id,state)
    return {"session_id":session_id,"reply":_ask_more(state,"\n".join(replies)),"conversation_status":"COLLECTING","items":checked,"cart":state["cart"]}
