"""r263: единая веб-авторизация владельца (PBKDF2 + HttpOnly cookie сессии из site/)."""
from fastapi.testclient import TestClient

from solo.app import create_app


def test_web_auth_disabled_by_default_preserves_local_api(tmp_path):
    with TestClient(create_app(tmp_path / "solo.sqlite3", offline_mock=True)) as client:
        assert client.get("/api/campaigns").status_code == 200
        status = client.get("/api/auth/status").json()
        assert status["enabled"] is False


def test_web_auth_blocks_unauthenticated_api_and_redirects_root_to_setup(tmp_path):
    app = create_app(tmp_path / "solo.sqlite3", offline_mock=True, web_auth=True)
    with TestClient(app, base_url="http://solo.example:8080") as client:
        # Health stays reachable for systemd/crashwatch without leaking user data
        assert client.get("/api/health").status_code == 200

        # Unauthenticated API routes return 401
        for api_path in ("/api/campaigns", "/api/data/export", "/api/ai/profiles"):
            res = client.get(api_path)
            assert res.status_code == 401, (api_path, res.text)
            assert res.json()["detail"]["code"] == "auth_required"

        # Root redirects to /auth/setup when no owner account exists
        root_res = client.get("/", follow_redirects=False)
        assert root_res.status_code == 303
        assert root_res.headers["location"] == "/auth/setup"

        # Setup page renders with external stylesheet (strict CSP compatible, no inline style)
        setup_html = client.get("/auth/setup").text
        assert "/static/auth.css" in setup_html
        assert "style=" not in setup_html


def test_owner_setup_locks_second_registration_and_enables_session_and_logout(tmp_path):
    app = create_app(tmp_path / "solo.sqlite3", offline_mock=True, web_auth=True)
    with TestClient(app, base_url="http://solo.example:8080") as client:
        # 1. Create owner account
        res = client.post(
            "/auth/setup",
            data={"email": "Owner@Example.com", "name": "Иван", "password": "strong-password-2026"},
            headers={"Origin": "http://solo.example:8080"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        assert res.headers["location"] == "/"
        assert "solo_session=" in res.headers.get("set-cookie", "")
        assert "HttpOnly" in res.headers.get("set-cookie", "")

        # 2. Authenticated requests now succeed on non-localhost domain
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "owner@example.com"
        assert me.json()["user"]["name"] == "Иван"
        assert client.get("/api/campaigns").status_code == 200
        assert client.get("/").status_code == 200

        # 3. Cross-origin CSRF mutation is blocked with 403
        csrf = client.post(
            "/auth/logout",
            headers={"Origin": "https://attacker.invalid"},
            follow_redirects=False,
        )
        assert csrf.status_code == 403

        # 4. Valid same-origin logout clears session
        out = client.post(
            "/auth/logout",
            headers={"Origin": "http://solo.example:8080"},
            follow_redirects=False,
        )
        assert out.status_code == 303
        assert client.get("/api/campaigns").status_code == 401

        # 5. Once owner exists, a stranger cannot register a second account via /auth/setup
        stranger = client.post(
            "/auth/setup",
            data={"email": "hacker@example.com", "name": "Hacker", "password": "another-password"},
            headers={"Origin": "http://solo.example:8080"},
        )
        assert stranger.status_code == 403

        # 6. Wrong password fails with 401, right password logs back in
        bad = client.post(
            "/auth/login",
            data={"email": "owner@example.com", "password": "wrong-password"},
            headers={"Origin": "http://solo.example:8080"},
        )
        assert bad.status_code == 401

        good = client.post(
            "/auth/login",
            data={"email": "owner@example.com", "password": "strong-password-2026"},
            headers={"Origin": "http://solo.example:8080"},
            follow_redirects=False,
        )
        assert good.status_code == 303
        assert client.get("/api/campaigns").status_code == 200
