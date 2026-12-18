from openpyxl import load_workbook
from datetime import datetime, date
from io import BytesIO
from .db import transaction
from .services import normalize

def val(row, name, default=None):
    return row.get(name, default)

def import_inventory(file_bytes: bytes):
    wb=load_workbook(BytesIO(file_bytes), data_only=True, read_only=True)
    if "Inventory" not in wb.sheetnames:
        raise ValueError("Workbook must contain an 'Inventory' sheet")
    ws=wb["Inventory"]
    rows=ws.iter_rows(values_only=True)
    headers=[str(x).strip() if x is not None else "" for x in next(rows)]
    required={"product_id","product_name","available_qty_demo","stock_unit"}
    missing=required-set(headers)
    if missing: raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")
    imported=0
    with transaction() as conn:
        for values in rows:
            row=dict(zip(headers,values))
            pid=str(val(row,"product_id") or "").strip()
            name=str(val(row,"product_name") or "").strip()
            if not pid or not name: continue
            qty=float(val(row,"available_qty_demo",0) or 0)
            if qty < 0: raise ValueError(f"Negative quantity for {pid}")
            expiry=val(row,"expiry_date_demo")
            if isinstance(expiry,(datetime,date)): expiry=expiry.date().isoformat() if isinstance(expiry,datetime) else expiry.isoformat()
            elif expiry: expiry=str(expiry)[:10]
            conn.execute("""INSERT INTO products(product_id,product_name,active_ingredient,strength,dosage_form,pack_size,
                            manufacturer,stock_unit,mrp,wholesale_price,active)
                            VALUES(?,?,?,?,?,?,?,?,?,?,1)
                            ON CONFLICT(product_id) DO UPDATE SET product_name=excluded.product_name,
                            active_ingredient=excluded.active_ingredient,strength=excluded.strength,
                            dosage_form=excluded.dosage_form,pack_size=excluded.pack_size,
                            manufacturer=excluded.manufacturer,stock_unit=excluded.stock_unit,
                            mrp=excluded.mrp,wholesale_price=excluded.wholesale_price""",
                         (pid,name,val(row,"active_ingredient"),val(row,"strength"),val(row,"dosage_form"),
                          str(val(row,"pack_size") or ""),val(row,"manufacturer_demo"),str(val(row,"stock_unit") or "units"),
                          val(row,"mrp_inr_demo"),val(row,"wholesale_price_inr_demo")))
            # Aliases are replaced on each import for this product.
            conn.execute("DELETE FROM product_aliases WHERE product_id=?",(pid,))
            aliases=str(val(row,"aliases") or "")
            for alias in [a.strip() for a in aliases.split(";") if a.strip()]:
                conn.execute("INSERT INTO product_aliases(product_id,alias,normalized_alias) VALUES(?,?,?)",
                             (pid,alias,normalize(alias)))
            batch=str(val(row,"batch_no_demo") or f"IMPORT-{pid}")
            conn.execute("""INSERT INTO batches(product_id,batch_no,expiry_date,available_qty)
                            VALUES(?,?,?,?) ON CONFLICT(product_id,batch_no) DO UPDATE SET
                            expiry_date=excluded.expiry_date,available_qty=excluded.available_qty""",
                         (pid,batch,expiry,qty))
            imported+=1
    return {"imported_products":imported,"warning":"The supplied workbook is marked DEMO. Its batches, expiry dates, quantities and prices are fictitious. Do not use it as live stock without replacing and reconciling the data."}

def import_retailers(file_bytes: bytes):
    wb=load_workbook(BytesIO(file_bytes),data_only=True,read_only=True)
    if "Retailers" not in wb.sheetnames: raise ValueError("Workbook must contain a 'Retailers' sheet")
    rows=wb["Retailers"].iter_rows(values_only=True)
    headers=[str(x).strip() if x is not None else "" for x in next(rows)]
    required={"retailer_id","retailer_name","active"}
    missing=required-set(headers)
    if missing: raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")
    imported=0
    with transaction() as conn:
        for values in rows:
            row=dict(zip(headers,values))
            rid=str(row.get("retailer_id") or "").strip()
            name=str(row.get("retailer_name") or "").strip()
            if not rid or not name: continue
            active=row.get("active")
            is_active=1 if str(active).strip().lower() in ("true","1","yes","y") else 0
            conn.execute("""INSERT INTO retailers(retailer_id,retailer_name,normalized_name,contact_person,mobile_number,address,village_town,district,active)
                            VALUES(?,?,?,?,?,?,?,?,?)
                            ON CONFLICT(retailer_id) DO UPDATE SET retailer_name=excluded.retailer_name,
                            normalized_name=excluded.normalized_name,contact_person=excluded.contact_person,
                            mobile_number=excluded.mobile_number,address=excluded.address,
                            village_town=excluded.village_town,district=excluded.district,active=excluded.active""",
                         (rid,name,normalize(name),row.get("contact_person"),row.get("mobile_number"),
                          row.get("address"),row.get("village_town"),row.get("district"),is_active))
            imported+=1
    return {"imported_retailers":imported,"warning":"Verify sample retailer data and replace it with your actual approved retailer list before accepting live orders."}
