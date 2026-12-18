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
    session_id = "CHAT-" + uuid.uuid4().hex.upper()
    greeting = (f"Hello {retailer['retailer_name']}! Welcome to SRK Enterprisers. "
                "What medicines are you looking for today? You can tell me one medicine at a time or share your full list. "
                "I’ll check availability, help you build your cart, and only place the order when you give the final confirmation.")
    state = {"pending": None, "pending_queue": [], "pending_quantity": None,
             "cart": [], "out_of_stock": [], "unmatched": [], "phase": "COLLECTING",
             "last_product_id": None, "last_product_name": None,
             "messages": [{"role": "assistant", "content": greeting}]}
    with transaction() as conn:
        conn.execute("INSERT INTO chat_sessions(session_id,retailer_id,state_json,updated_at) VALUES(?,?,?,?)",
                     (session_id, retailer["retailer_id"], json.dumps(state), _now()))
    return {"matched": True, "session_id": session_id,
            "retailer": {"retailer_id": retailer["retailer_id"], "retailer_name": retailer["retailer_name"]},
            "reply": greeting}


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


def record_chat_message(session_id: str, role: str, content: str):
    """Persist retailer/assistant messages with the draft so context survives reruns."""
    session = _get_session(session_id)
    if not session:
        raise ValueError("Chat session not found")
    state = session["state"]
    history = state.setdefault("messages", [])
    history.append({"role": role, "content": str(content)})
    # Keep a bounded but useful conversation history in the database.
    state["messages"] = history[-150:]
    _save_state(session_id, state)
    return state["messages"]


def _last_cart_line(state):
    product_id = state.get("last_product_id")
    return next((x for x in state.get("cart", []) if x["product_id"] == product_id), None)


def _set_line_quantity(session_id, state, line, quantity):
    quantity = float(quantity)
    state["phase"] = "COLLECTING"
    if quantity <= 0:
        return {"session_id": session_id, "reply": "Quantity must be greater than zero. Say 'remove' followed by the medicine name to delete it.",
                "conversation_status": "COLLECTING", "cart": state.get("cart", [])}
    available = _available(line["product_id"])
    if quantity > available:
        return {"session_id": session_id, "reply": f"Only {available:g} {line['stock_unit']} of {line['product_name']} are currently available. Your draft remains unchanged at {line['quantity']:g}.",
                "conversation_status": "COLLECTING", "cart": state.get("cart", [])}
    line["quantity"] = quantity
    state["last_product_id"] = line["product_id"]
    state["last_product_name"] = line["product_name"]
    state["phase"] = "COLLECTING"
    _save_state(session_id, state)
    return {"session_id": session_id, "reply": f"Updated {line['product_name']} quantity to {quantity:g} {line['stock_unit']} (replaced the previous quantity). " + _cart_summary(state),
            "conversation_status": "COLLECTING", "cart": state["cart"]}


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
    state["last_product_id"] = product["product_id"]
    state["last_product_name"] = product["product_name"]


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
    return {"reply":f"Good news — {qty:g} {unit} of {product['product_name']} are available. I’ve added them to your draft cart. Nothing has been deducted from stock yet.","status":"AVAILABLE"}


def _cart_summary(state):
    if not state.get("cart"): return "Your draft order is currently empty."
    return "Draft order: " + "; ".join(f"{x['product_name']} – {x['quantity']:g} {x['stock_unit']}" for x in state["cart"])+"."


def _ask_more(state, prefix=""):
    state["phase"]="COLLECTING"
    return (prefix+"\n" if prefix else "")+_cart_summary(state)+"\nWould you like me to add anything else for your shop? You can name another medicine, or choose ‘no more’ when you’re ready to review."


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




def _pending_product(product):
    return {"product_id": product["product_id"], "product_name": product["product_name"],
            "stock_unit": product.get("stock_unit") or "units"}

def _cart_command(session_id, state, message):
    text = message.strip()
    norm = normalize(text)
    clear_phrases = {"remove the draft order", "remove draft order", "clear draft",
                     "clear draft order", "empty draft", "cancel draft", "remove all items",
                     "clear my order", "clear the order"}
    if norm in clear_phrases:
        state["cart"] = []
        state["phase"] = "COLLECTING"
        state["pending"] = None
        state["pending_quantity"] = None
        state["pending_queue"] = []
        state["phase"] = "COLLECTING"
        _save_state(session_id, state)
        return {"session_id": session_id, "reply": "Your draft order has been cleared. No stock was deducted. Tell me the medicines you need.",
                "conversation_status": "COLLECTING", "cart": []}

    # Resolve natural shorthand when the intended cart line is unambiguous.
    cart_lines = state.get("cart", [])
    if norm in {"remove it", "remove this", "remove this item", "delete it", "delete this"}:
        target = _last_cart_line(state) or (cart_lines[0] if len(cart_lines) == 1 else None)
        if target:
            removed = target["product_name"]
            state["cart"] = [x for x in cart_lines if x["product_id"] != target["product_id"]]
            state["phase"] = "COLLECTING"
            state["last_product_id"] = state["cart"][-1]["product_id"] if state["cart"] else None
            state["last_product_name"] = state["cart"][-1]["product_name"] if state["cart"] else None
            _save_state(session_id, state)
            return {"session_id": session_id, "reply": f"Removed {removed} from your draft. No stock was deducted. " + _cart_summary(state),
                    "conversation_status": "COLLECTING", "cart": state["cart"]}
        if len(cart_lines) > 1:
            return {"session_id": session_id, "reply": "Which medicine should I remove? Please say its name, or use the Remove option beside the item in your cart.",
                    "conversation_status": "COLLECTING", "cart": cart_lines}

    # "update it to 2" / "increase Olmesartan 20 to 3 sheets" means
    # set the target quantity, not add that amount to the existing quantity.
    target_patterns = [
        r"^(?:please\s+)?(?:update|change|set|increase)\s+(?P<product>.+?)\s+(?:quantity\s+)?(?:to|as)\s+(?P<qty>\d+(?:\.\d+)?)\s*(?:sheets?|strips?|packs?|units?)?$",
        r"^(?:please\s+)?(?:update|change|set|increase)\s+(?P<product>.+?)\s+quantity\s+(?:to\s+)?(?P<qty>\d+(?:\.\d+)?)\s*(?:sheets?|strips?|packs?|units?)?$",
    ]
    for pattern in target_patterns:
        match = re.match(pattern, text, re.I)
        if not match:
            continue
        query = match.group("product").strip(" .,-")
        qty = float(match.group("qty"))
        if normalize(query) in {"it", "this", "that", "the quantity", "its quantity"}:
            line = _last_cart_line(state)
            if not line:
                if len(cart_lines) == 1:
                    line = cart_lines[0]
                elif len(cart_lines) > 1:
                    return {"session_id": session_id, "reply": "Which medicine should I update? Please mention its name because your cart has multiple items.",
                            "conversation_status": "NEEDS_PRODUCT_CLARIFICATION", "cart": cart_lines}
                else:
                    return {"session_id": session_id, "reply": "There is no medicine in your cart to update yet. Please add a medicine first.",
                            "conversation_status": "COLLECTING", "cart": cart_lines}
            return _set_line_quantity(session_id, state, line, qty)
        product, alternatives = _best_product(query)
        if not product:
            options = ", ".join(x["product_name"] for x in alternatives)
            return {"session_id": session_id, "reply": f"I couldn't identify which draft item to update{': ' + options if options else '.'} Please provide the exact medicine name.",
                    "conversation_status": "NEEDS_PRODUCT_CLARIFICATION", "cart": cart_lines}
        line = next((x for x in cart_lines if x["product_id"] == product["product_id"]), None)
        if not line:
            return {"session_id": session_id, "reply": f"{product['product_name']} is not currently in your draft order, so there is no quantity to update.",
                    "conversation_status": "COLLECTING", "cart": cart_lines}
        return _set_line_quantity(session_id, state, line, qty)

    shorthand_add = re.match(r"^(?:please\s+)?(?:add|increase)\s+(\d+(?:\.\d+)?)\s*(?:more)?$", text, re.I)
    if shorthand_add:
        item = _last_cart_line(state) or (cart_lines[0] if len(cart_lines) == 1 else None)
        if item:
            qty = float(shorthand_add.group(1))
            remaining = max(0, _available(item["product_id"]) - _cart_qty(state, item["product_id"]))
            if qty <= 0 or qty > remaining:
                return {"session_id": session_id, "reply": f"Only {remaining:g} additional {item['stock_unit']} are available. Your draft is unchanged.",
                        "conversation_status": "COLLECTING", "cart": cart_lines}
            item["quantity"] += qty
            state["phase"] = "COLLECTING"
            state["last_product_id"] = item["product_id"]
            state["last_product_name"] = item["product_name"]
            _save_state(session_id, state)
            return {"session_id": session_id, "reply": f"Added {qty:g} more {item['stock_unit']} of {item['product_name']}. New quantity: {item['quantity']:g}.",
                    "conversation_status": "COLLECTING", "cart": state["cart"]}
        if len(cart_lines) > 1:
            return {"session_id": session_id, "reply": "Which medicine should I increase? Please include its name, for example 'add 2 more of Dolo 650'.",
                    "conversation_status": "COLLECTING", "cart": cart_lines}

    # Explicit increment commands add to an existing cart line (unlike update/set, which replace it).
    increment_patterns = [
        r"^(?:please\s+)?(?:add|increase)\s+(?P<qty>\d+(?:\.\d+)?)\s+(?:more\s+)?(?:of\s+)?(?P<product>.+?)$",
        r"^(?:please\s+)?(?:increase|add)\s+(?P<product>.+?)\s+by\s+(?P<qty>\d+(?:\.\d+)?)\s*(?:more)?$",
    ]
    for pattern in increment_patterns:
        match = re.match(pattern, text, re.I)
        if not match:
            continue
        query = match.group("product").strip(" .,-")
        qty = float(match.group("qty"))
        if qty <= 0:
            return {"session_id": session_id, "reply": "Quantity to add must be greater than zero.",
                    "conversation_status": "COLLECTING", "cart": state.get("cart", [])}
        product, alternatives = _best_product(query)
        if not product:
            options = ", ".join(x["product_name"] for x in alternatives)
            return {"session_id": session_id, "reply": f"I couldn't identify the medicine to add{': ' + options if options else '.'} Please provide its full name and strength.",
                    "conversation_status": "NEEDS_PRODUCT_CLARIFICATION", "cart": state.get("cart", [])}
        line = next((x for x in state.get("cart", []) if x["product_id"] == product["product_id"]), None)
        if not line:
            return {"session_id": session_id, "reply": f"{product['product_name']} is not in your draft yet. Tell me the total quantity you need, for example '{product['product_name']} 2'.",
                    "conversation_status": "COLLECTING", "cart": state.get("cart", [])}
        remaining = max(0, _available(product["product_id"]) - _cart_qty(state, product["product_id"]))
        if qty > remaining:
            return {"session_id": session_id, "reply": f"Only {remaining:g} additional {line['stock_unit']} of {line['product_name']} are available. Your draft remains unchanged at {line['quantity']:g}.",
                    "conversation_status": "COLLECTING", "cart": state.get("cart", [])}
        line["quantity"] += qty
        state["phase"] = "COLLECTING"
        state["last_product_id"] = line["product_id"]
        state["last_product_name"] = line["product_name"]
        _save_state(session_id, state)
        return {"session_id": session_id, "reply": f"Added {qty:g} more {line['stock_unit']} of {line['product_name']}. New draft quantity: {line['quantity']:g}. " + _cart_summary(state),
                "conversation_status": "COLLECTING", "cart": state["cart"]}

    remove_match = re.match(r"^(?:please\s+)?(?:remove|delete|drop)\s+(?:the\s+)?(.+?)(?:\s+from\s+(?:the\s+)?(?:draft|order))?$", text, re.I)
    if remove_match:
        query = remove_match.group(1).strip(" .,-")
        product, alternatives = _best_product(query)
        if product:
            before = len(state.get("cart", []))
            state["cart"] = [x for x in state.get("cart", []) if x["product_id"] != product["product_id"]]
            if len(state["cart"]) == before:
                reply = f"{product['product_name']} is not in your draft order."
            else:
                reply = f"Removed {product['product_name']} from your draft. No stock was deducted. " + _cart_summary(state)
            state["phase"] = "COLLECTING"
            if state.get("last_product_id") == product["product_id"]:
                state["last_product_id"] = state["cart"][-1]["product_id"] if state["cart"] else None
                state["last_product_name"] = state["cart"][-1]["product_name"] if state["cart"] else None
            _save_state(session_id, state)
            return {"session_id": session_id, "reply": reply, "conversation_status": "COLLECTING", "cart": state["cart"]}
        if alternatives:
            return {"session_id": session_id, "reply": "Which medicine should I remove? " + ", ".join(x["product_name"] for x in alternatives),
                    "conversation_status": "NEEDS_PRODUCT_CLARIFICATION", "cart": state.get("cart", [])}
    return None


def set_cart_quantity(session_id: str, product_id: str, quantity: float):
    """Set a draft line quantity from the retailer cart controls."""
    session = _get_session(session_id)
    if not session:
        raise ValueError("Chat session not found")
    state = session["state"]
    line = next((x for x in state.get("cart", []) if x["product_id"] == product_id), None)
    if not line:
        raise ValueError("This medicine is no longer in your draft")
    quantity = float(quantity)
    state["phase"] = "COLLECTING"
    if quantity <= 0:
        state["cart"] = [x for x in state.get("cart", []) if x["product_id"] != product_id]
        if state.get("last_product_id") == product_id:
            state["last_product_id"] = state["cart"][-1]["product_id"] if state["cart"] else None
            state["last_product_name"] = state["cart"][-1]["product_name"] if state["cart"] else None
    else:
        state["last_product_id"] = product_id
        state["last_product_name"] = line["product_name"]
        available = _available(product_id)
        if quantity > available:
            raise ValueError(f"Only {available:g} {line['stock_unit']} are currently available")
        line["quantity"] = quantity
    _save_state(session_id, state)
    return state["cart"]

def remove_cart_item(session_id: str, product_id: str):
    """Remove a medicine from the draft without deducting stock."""
    session = _get_session(session_id)
    if not session:
        raise ValueError("Chat session not found")
    state = session["state"]
    state["phase"] = "COLLECTING"
    state["cart"] = [x for x in state.get("cart", []) if x["product_id"] != product_id]
    if state.get("last_product_id") == product_id:
        state["last_product_id"] = state["cart"][-1]["product_id"] if state["cart"] else None
        state["last_product_name"] = state["cart"][-1]["product_name"] if state["cart"] else None
    _save_state(session_id, state)
    return state["cart"]


def process_chat_message(session_id: str, message: str):
    session=_get_session(session_id)
    if not session: raise ValueError("Chat session not found. Start a new conversation.")
    message=(message or "").strip()
    if not message: raise ValueError("Message cannot be empty")
    state=session["state"]; phase=state.get("phase","COLLECTING")

    command_result = _cart_command(session_id, state, message)
    if command_result is not None:
        return command_result

    # Handle conversational greetings locally; do not send small talk to medicine extraction.
    normalized_message = normalize(message)
    if normalized_message in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening", "namaste", "నమస్కారం"}:
        shop = "there"
        conn = connect()
        try:
            row = conn.execute("SELECT r.retailer_name FROM retailers r WHERE r.retailer_id=?", (session["retailer_id"],)).fetchone()
            if row and row[0]: shop = row[0]
        finally:
            conn.close()
        if state.get("pending_quantity"):
            product_name = state["pending_quantity"]["product"]["product_name"]
            reply = f"Hello again, {shop}! I’m ready when you are. We were discussing {product_name} — how many would you like?"
        elif state.get("cart"):
            reply = f"Hello again, {shop}! Your draft is safe with me. Would you like to add another medicine, update your cart, or review your order?"
        else:
            reply = f"Hello, {shop}! Welcome back. What can I help you find today? Just type a medicine name, and I’ll check the available stock for you."
        return {"session_id": session_id, "reply": reply, "conversation_status": "COLLECTING", "cart": state.get("cart", [])}
    if normalized_message in {"thanks", "thank you", "thank you so much", "ధన్యవాదాలు"}:
        return {"session_id": session_id, "reply": "You’re very welcome! Happy to help. Would you like anything else for your shop?", "conversation_status": "COLLECTING", "cart": state.get("cart", [])}

    # If a medicine is awaiting quantity and the retailer names another medicine,
    # queue the first one rather than interpreting the new medicine as a quantity.
    if state.get("pending_quantity"):
        qty=_quantity_from_text(message)
        if qty is None:
            try:
                probe = extract_order_items(message)
                has_new_product = bool(probe.get("items"))
            except Exception:
                has_new_product = False
            if has_new_product:
                state.setdefault("pending_queue", []).append(state["pending_quantity"])
                state["pending_quantity"] = None
                state["phase"] = "COLLECTING"
                _save_state(session_id, state)
            else:
                return {"session_id":session_id,"reply":f"I am still waiting for the quantity of {state['pending_quantity']['product']['product_name']}. You can enter a number, or name another medicine and I will queue it.","conversation_status":"WAITING_FOR_QUANTITY","items":[]}
        else:
            if qty<=0:
                return {"session_id":session_id,"reply":f"Please enter a quantity greater than zero for {state['pending_quantity']['product']['product_name']}, or say 'remove draft' to clear the basket.","conversation_status":"WAITING_FOR_QUANTITY","items":[]}
            pending_item=state.pop("pending_quantity")
            decision=_stock_decision(state,pending_item["product"],qty)
            if decision.get("pending"):
                state["pending"]=decision["pending"]; state["phase"]="WAITING_FOR_PARTIAL"
                _save_state(session_id,state)
                return {"session_id":session_id,"reply":decision["reply"],"conversation_status":"WAITING_FOR_PARTIAL_ACCEPTANCE","pending_item":state["pending"]}
            queued = state.get("pending_queue", [])
            if queued:
                state["pending_quantity"] = queued.pop(0)
                state["pending_queue"] = queued
                _save_state(session_id,state)
                next_name = state["pending_quantity"]["product"]["product_name"]
                return {"session_id":session_id,"reply":decision["reply"] + f"\nNext, how many {state['pending_quantity']['product'].get('stock_unit') or 'units'} of {next_name} do you need?",
                        "conversation_status":"WAITING_FOR_QUANTITY","cart":state["cart"]}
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
        queued = state.get("pending_queue", [])
        if queued:
            state["pending_quantity"] = queued.pop(0)
            state["pending_queue"] = queued
            _save_state(session_id,state)
            next_item = state["pending_quantity"]["product"]
            return {"session_id":session_id,"reply":prefix + f"\nNow, how many {next_item.get('stock_unit') or 'units'} of {next_item['product_name']} do you need?",
                    "conversation_status":"WAITING_FOR_QUANTITY","cart":state["cart"]}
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
            state["last_product_id"] = product["product_id"]
            state["last_product_name"] = product["product_name"]
            state["phase"]="WAITING_FOR_QUANTITY"; _save_state(session_id,state)
            return {"session_id":session_id,"reply":f"I found {product['product_name']}. How many {product.get('stock_unit') or 'units'} do you need?", "conversation_status":"WAITING_FOR_QUANTITY","product":{"product_id":product["product_id"],"product_name":product["product_name"]}}
        decision=_stock_decision(state,product,float(qty)); replies.append(decision["reply"])
        checked.append({"productId":product["product_id"],"productName":product["product_name"],"requestedQty":qty,"status":decision["status"]})
        if decision.get("pending"):
            state["pending"]=decision["pending"]; state["phase"]="WAITING_FOR_PARTIAL"; _save_state(session_id,state)
            return {"session_id":session_id,"reply":"\n".join(replies),"conversation_status":"WAITING_FOR_PARTIAL_ACCEPTANCE","pending_item":state["pending"],"items":checked}
    queued = state.get("pending_queue", [])
    if queued and not state.get("pending_quantity"):
        state["pending_quantity"] = queued.pop(0)
        state["pending_queue"] = queued
        next_item = state["pending_quantity"]["product"]
        state["phase"] = "WAITING_FOR_QUANTITY"
        _save_state(session_id,state)
        return {"session_id":session_id,"reply":"\n".join(replies) + f"\nI still need the quantity for {next_item['product_name']}. How many {next_item.get('stock_unit') or 'units'} do you need?",
                "conversation_status":"WAITING_FOR_QUANTITY","items":checked,"cart":state["cart"]}
    state["phase"]="COLLECTING"; _save_state(session_id,state)
    return {"session_id":session_id,"reply":_ask_more(state,"\n".join(replies)),"conversation_status":"COLLECTING","items":checked,"cart":state["cart"]}
