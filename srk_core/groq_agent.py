import os, json
from groq import Groq

def extract_order_items(message: str):
    api_key=os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")
    client=Groq(api_key=api_key)
    model=os.getenv("GROQ_MODEL","openai/gpt-oss-120b")
    completion=client.chat.completions.create(
        model=model,
        temperature=0,
        response_format={"type":"json_object"},
        messages=[
            {"role":"system","content":(
                "You extract wholesale medicine order lines from retailer messages. "
                "Return JSON only with shape {\"items\":[{\"product_query\":\"English product name or phrase\","
                "\"quantity\": number, \"unit\":\"unit stated by retailer or null\"}],"
                "\"needs_clarification\": boolean, \"clarification\":\"string or null\"}. "
                "Preserve medicine strength and form. Never invent a medicine, quantity, or unit. "
                "If a medicine is named but quantity is missing, STILL return that medicine in items with quantity null; do not discard it. "
                "Set needs_clarification true only as an additional signal, not instead of returning the identified medicine. "
                "Translate Telugu medicine names to their likely English catalogue search phrase only when clear. "
                "Do not provide medical advice or substitutions."
            )},
            {"role":"user","content":message}
        ]
    )
    data=json.loads(completion.choices[0].message.content)
    if not isinstance(data.get("items"),list):
        raise ValueError("Groq returned an invalid order structure")
    for item in data["items"]:
        if item.get("quantity") is not None and (not isinstance(item.get("quantity"),(int,float)) or item["quantity"] <= 0):
            item["quantity"] = None
            data["needs_clarification"] = True
    return data
