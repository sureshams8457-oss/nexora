from contextlib import contextmanager
from datetime import datetime, date, timedelta
from pathlib import Path
import os
import sqlite3
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB = os.environ.get("NEXORA_DB", str(Path(__file__).with_name("nexora.db")))
@contextmanager
def database():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        with c:
            yield c
    finally:
        c.close()

def init():
    with database() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, stock INTEGER NOT NULL CHECK(stock>=0), minimum INTEGER NOT NULL CHECK(minimum>=0), price REAL NOT NULL CHECK(price>=0), supplier TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, status TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, department TEXT NOT NULL, role TEXT NOT NULL, status TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL REFERENCES employees(id), day TEXT NOT NULL, check_in TEXT NOT NULL, check_out TEXT, UNIQUE(employee_id,day));
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), created TEXT NOT NULL, status TEXT NOT NULL, total REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), product_id INTEGER NOT NULL REFERENCES products(id), quantity INTEGER NOT NULL, price REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id), delta INTEGER NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, event_key TEXT NOT NULL UNIQUE, message TEXT NOT NULL, kind TEXT NOT NULL, created TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        """)
        if not c.execute("SELECT 1 FROM settings WHERE key='seed'").fetchone():
            c.executemany("INSERT INTO products(name,category,stock,minimum,price,supplier) VALUES(?,?,?,?,?,?)", [
                ("Precision Motor A1","Machinery",84,15,245,"Atlas Motion"),
                ("Steel Coupling","Components",12,20,38,"ForgeWorks"),
                ("Control Module X4","Electronics",46,10,189,"Nova Controls"),
                ("Hydraulic Valve","Components",8,15,112,"Delta Fluidics"),
                ("Sensor Array","Electronics",62,12,76,"Nova Controls"),
                ("Drive Belt Pro","Machinery",110,25,54,"Atlas Motion")])
            c.executemany("INSERT INTO customers(name,email,status) VALUES(?,?,?)", [("Northstar Manufacturing","orders@northstar.example","Active"),("Meridian Works","sales@meridian.example","Active"),("Vertex Industries","hello@vertex.example","Active")])
            c.executemany("INSERT INTO employees(name,email,department,role,status) VALUES(?,?,?,?,?)", [("Alex Morgan","alex@nexora.example","Operations","Lead","Active"),("Priya Shah","priya@nexora.example","Supply Chain","Coordinator","Active"),("Jordan Lee","jordan@nexora.example","Warehouse","Technician","Active"),("Sam Rivera","sam@nexora.example","Sales","Manager","Active")])
            for i in range(12):
                stamp=(datetime.now()-timedelta(days=i*3)).isoformat(timespec="seconds")
                qty=3+i%5
                oid=c.execute("INSERT INTO orders(customer_id,created,status,total) VALUES(?,?,?,?)", (i%3+1,stamp,"Pending" if i<2 else "Completed",qty*245)).lastrowid
                c.execute("INSERT INTO order_items(order_id,product_id,quantity,price) VALUES(?,?,?,?)",(oid,1,qty,245))
            c.execute("INSERT INTO attendance(employee_id,day,check_in) VALUES(?,?,?)",(1,date.today().isoformat(),datetime.now().isoformat()))
            c.execute("INSERT INTO settings VALUES('seed','1')")
        refresh(c)

def notify(c,key,msg,kind):
    c.execute("INSERT OR IGNORE INTO notifications(event_key,message,kind,created) VALUES(?,?,?,?)",(key,msg,kind,datetime.now().isoformat()))
def refresh(c):
    for p in c.execute("SELECT * FROM products").fetchall():
        key=f"stock:{p['id']}"
        if p["stock"] < p["minimum"]:
            notify(c,key,f"{p['name']} is below minimum stock ({p['stock']} units).","Inventory")
        else: c.execute("DELETE FROM notifications WHERE event_key=?",(key,))
    for o in c.execute("SELECT * FROM orders WHERE status='Pending'").fetchall():
        notify(c,f"order:{o['id']}",f"Order #{o['id']} is awaiting confirmation.","Orders")
        if datetime.fromisoformat(o["created"]) < datetime.now()-timedelta(days=2):
            notify(c,f"late:{o['id']}",f"Order #{o['id']} has been pending over two days.","Delayed")
    c.execute("DELETE FROM notifications WHERE kind IN ('Orders','Delayed') AND event_key NOT IN (SELECT 'order:'||id FROM orders WHERE status='Pending' UNION SELECT 'late:'||id FROM orders WHERE status='Pending')")

app=FastAPI(title="NEXORA Operations")
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5173","http://127.0.0.1:5173"],allow_methods=["*"],allow_headers=["*"])
@app.on_event("startup")
def startup(): init()

class Product(BaseModel):
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    stock: int = Field(ge=0)
    minimum: int = Field(ge=0)
    price: float = Field(ge=0)
    supplier: str = Field(min_length=1)
class Customer(BaseModel):
    name: str = Field(min_length=1)
    email: str = Field(min_length=3)
    status: str = "Active"
class Employee(Customer):
    department: str = Field(min_length=1)
    role: str = Field(min_length=1)
class Line(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)
class Order(BaseModel):
    customer_id: int
    items: list[Line] = Field(min_length=1)
class Movement(BaseModel):
    delta: int
    reason: str = Field(min_length=1)

def rows(c,sql,args=()): return [dict(r) for r in c.execute(sql,args)]
def exists(c,table,id):
    r=c.execute(f"SELECT * FROM {table} WHERE id=?",(id,)).fetchone()
    if not r: raise HTTPException(404,"Record not found")
    return r
def save(table,data,id=None):
    with database() as c:
        try:
            keys=list(data)
            if id is None:
                id=c.execute(f"INSERT INTO {table}({','.join(keys)}) VALUES({','.join('?' for _ in keys)})",list(data.values())).lastrowid
            else:
                old=exists(c,table,id)
                if table=="products" and old["stock"]!=data["stock"]:
                    c.execute("INSERT INTO movements(product_id,delta,reason,created) VALUES(?,?,?,?)",(id,data["stock"]-old["stock"],"Product edit",datetime.now().isoformat()))
                c.execute(f"UPDATE {table} SET {','.join(k+'=?' for k in keys)} WHERE id=?",[*data.values(),id])
            refresh(c)
            return dict(exists(c,table,id))
        except sqlite3.IntegrityError:
            raise HTTPException(409,"A duplicate or related record prevents this change")

@app.get("/api/{table}")
def listing(table: str):
    if table=="dashboard": return dashboard()
    if table not in ("products","customers","employees","attendance","orders","movements","notifications"): raise HTTPException(404)
    with database() as c:
        refresh(c)
        if table=="orders": return rows(c,"SELECT o.*,c.name customer FROM orders o JOIN customers c ON c.id=o.customer_id ORDER BY o.id DESC")
        if table=="attendance": return rows(c,"SELECT a.*,e.name employee FROM attendance a JOIN employees e ON e.id=a.employee_id ORDER BY a.id DESC")
        if table=="movements": return rows(c,"SELECT m.*,p.name product FROM movements m JOIN products p ON p.id=m.product_id ORDER BY m.id DESC")
        return rows(c,f"SELECT * FROM {table} ORDER BY id DESC")
@app.post("/api/products")
def add_product(p: Product): return save("products",p.model_dump())
@app.put("/api/products/{id}")
def edit_product(id:int,p: Product): return save("products",p.model_dump(),id)
@app.delete("/api/products/{id}")
def delete_product(id:int):
    with database() as c:
        exists(c,"products",id)
        if c.execute("SELECT 1 FROM order_items WHERE product_id=? UNION SELECT 1 FROM movements WHERE product_id=?",(id,id)).fetchone():
            raise HTTPException(409,"Product has history and cannot be deleted")
        c.execute("DELETE FROM products WHERE id=?",(id,))
        c.execute("DELETE FROM notifications WHERE event_key=?",(f"stock:{id}",))
    return {"ok":True}
@app.post("/api/customers")
def add_customer(p:Customer): return save("customers",p.model_dump())
@app.put("/api/customers/{id}")
def edit_customer(id:int,p:Customer): return save("customers",p.model_dump(),id)
@app.post("/api/employees")
def add_employee(p:Employee): return save("employees",p.model_dump())
@app.put("/api/employees/{id}")
def edit_employee(id:int,p:Employee): return save("employees",p.model_dump(),id)
@app.post("/api/products/{id}/movement")
def move(id:int,p:Movement):
    with database() as c:
        c.execute("BEGIN IMMEDIATE")
        product=exists(c,"products",id)
        if product["stock"]+p.delta<0: raise HTTPException(409,"Insufficient stock")
        c.execute("UPDATE products SET stock=stock+? WHERE id=?",(p.delta,id))
        c.execute("INSERT INTO movements(product_id,delta,reason,created) VALUES(?,?,?,?)",(id,p.delta,p.reason,datetime.now().isoformat()))
        refresh(c)
    return {"ok":True}
@app.post("/api/orders")
def create_order(p:Order):
    with database() as c:
        c.execute("BEGIN IMMEDIATE")
        exists(c,"customers",p.customer_id)
        quantities={}
        for line in p.items: quantities[line.product_id]=quantities.get(line.product_id,0)+line.quantity
        products={id:exists(c,"products",id) for id in quantities}
        for id,q in quantities.items():
            if q>products[id]["stock"]: raise HTTPException(409,f"Insufficient stock for {products[id]['name']}")
        total=round(sum(products[id]["price"]*q for id,q in quantities.items()),2)
        stamp=datetime.now().isoformat()
        oid=c.execute("INSERT INTO orders(customer_id,created,status,total) VALUES(?,?,?,?)",(p.customer_id,stamp,"Pending",total)).lastrowid
        for id,q in quantities.items():
            c.execute("INSERT INTO order_items(order_id,product_id,quantity,price) VALUES(?,?,?,?)",(oid,id,q,products[id]["price"]))
            c.execute("UPDATE products SET stock=stock-? WHERE id=?",(q,id))
            c.execute("INSERT INTO movements(product_id,delta,reason,created) VALUES(?,?,?,?)",(id,-q,f"Order #{oid}",stamp))
        refresh(c)
    return {"id":oid,"total":total}
@app.post("/api/orders/{id}/complete")
def complete(id:int):
    with database() as c:
        o=exists(c,"orders",id)
        if o["status"]!="Pending": raise HTTPException(409,"Order is already completed")
        c.execute("UPDATE orders SET status='Completed' WHERE id=?",(id,))
        refresh(c)
    return {"ok":True}
@app.post("/api/attendance/{id}/check-in")
def checkin(id:int):
    with database() as c:
        exists(c,"employees",id)
        try: c.execute("INSERT INTO attendance(employee_id,day,check_in) VALUES(?,?,?)",(id,date.today().isoformat(),datetime.now().isoformat()))
        except sqlite3.IntegrityError: raise HTTPException(409,"Already checked in today")
    return {"ok":True}
@app.post("/api/attendance/{id}/check-out")
def checkout(id:int):
    with database() as c:
        r=exists(c,"attendance",id)
        if r["check_out"]: raise HTTPException(409,"Already checked out")
        c.execute("UPDATE attendance SET check_out=? WHERE id=?",(datetime.now().isoformat(),id))
    return {"ok":True}
@app.post("/api/notifications/{id}/read")
def read(id:int):
    with database() as c:
        exists(c,"notifications",id)
        c.execute("UPDATE notifications SET read=1 WHERE id=?",(id,))
    return {"ok":True}
@app.get("/api/dashboard")
def dashboard():
    with database() as c:
        refresh(c)
        scalar=lambda sql:c.execute(sql).fetchone()[0]
        return {
          "inventory":scalar("SELECT COALESCE(SUM(stock*price),0) FROM products"),
          "orders":scalar("SELECT COUNT(*) FROM orders"),
          "customers":scalar("SELECT COUNT(*) FROM customers WHERE status='Active'"),
          "employees":scalar("SELECT COUNT(*) FROM employees"),
          "attendance":c.execute("SELECT COUNT(*) FROM attendance WHERE day=?",(date.today().isoformat(),)).fetchone()[0],
          "pending":scalar("SELECT COUNT(*) FROM orders WHERE status='Pending'"),
          "low":scalar("SELECT COUNT(*) FROM products WHERE stock<minimum"),
          "revenue":c.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE status='Completed' AND substr(created,1,7)=?",(date.today().strftime("%Y-%m"),)).fetchone()[0],
          "stock_summary":rows(c,"SELECT category,COUNT(*) count FROM products GROUP BY category ORDER BY count DESC"),
          "series":rows(c,"SELECT substr(created,1,10) month,SUM(CASE WHEN status='Completed' THEN total ELSE 0 END) revenue,COUNT(*) orders FROM orders GROUP BY month ORDER BY month LIMIT 12"),
          "recent":rows(c,"SELECT o.*,c.name customer FROM orders o JOIN customers c ON c.id=o.customer_id ORDER BY o.id DESC LIMIT 5"),
          "alerts":rows(c,"SELECT * FROM notifications ORDER BY id DESC LIMIT 5"),
          "unread":scalar("SELECT COUNT(*) FROM notifications WHERE read=0")
        }

# Serve the compiled interface from the same web service.
from fastapi.staticfiles import StaticFiles
frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
@app.get("/healthz")
def health():
    return {"status": "ok"}

if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
