import importlib
from fastapi.testclient import TestClient

def test_operations(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXORA_DB", str(tmp_path / "test.db"))
    import app
    importlib.reload(app)
    with TestClient(app.app) as client:
        def post(path, body=None):
            response=client.post("/api/"+path,json=body)
            assert response.is_success, response.text
            return response.json()
        def get(path):
            response=client.get("/api/"+path)
            assert response.is_success, response.text
            return response.json()
        before=get("dashboard")
        p=post("products",{"name":"Test pump","category":"Machinery","stock":10,"minimum":4,"price":50,"supplier":"Atlas"})
        r=client.put("/api/products/"+str(p["id"]),json={"name":"Test pump","category":"Machinery","stock":9,"minimum":4,"price":50,"supplier":"Atlas"})
        assert r.is_success
        customer=post("customers",{"name":"Test Customer","email":"test@example.com"})
        employee=post("employees",{"name":"Test Employee","email":"worker@example.com","department":"Ops","role":"Operator"})
        post("attendance/"+str(employee["id"])+"/check-in")
        assert client.post("/api/attendance/"+str(employee["id"])+"/check-in").status_code==409
        attendance=next(a for a in get("attendance") if a["employee_id"]==employee["id"])
        post("attendance/"+str(attendance["id"])+"/check-out")
        order=post("orders",{"customer_id":customer["id"],"items":[{"product_id":p["id"],"quantity":6}]})
        assert order["total"]==300
        assert next(x for x in get("products") if x["id"]==p["id"])["stock"]==3
        assert any("Test pump" in n["message"] for n in get("notifications"))
        assert get("dashboard")["orders"]==before["orders"]+1
        assert client.post("/api/orders",json={"customer_id":customer["id"],"items":[{"product_id":p["id"],"quantity":4}]}).status_code==409
        post("orders/"+str(order["id"])+"/complete")
        assert client.post("/api/products/"+str(p["id"])+"/movement",json={"delta":-10,"reason":"Count"}).status_code==409
    with TestClient(app.app) as client:
        assert any(x["id"]==p["id"] for x in client.get("/api/products").json())
