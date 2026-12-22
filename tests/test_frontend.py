from fastapi.testclient import TestClient
from app.main import create_app
from test_foundation import settings

def test_static_dashboard_and_auth_boundary(settings):
    with TestClient(create_app(settings)) as api:
        for path in ["/","/dashboard/","/assets/dashboard.js","/assets/style.css","/assets/vendor/chart.js","/docs"]:
            r=api.get(path)
            assert r.status_code==200
            assert settings.password not in r.text and settings.secret not in r.text
        assert api.get("/api/machines").status_code==401
        assert api.get("/assets/.env").status_code==404
        assert "GEMINI_API_KEY" not in api.get("/assets/dashboard.js").text
