from http.cookies import SimpleCookie

import pytest
from fastapi import Response

from app.auth.services.cookie_service import CookieService
from app.core.config import Settings


@pytest.mark.parametrize("environment", ["development", "production"])
def test_session_cookie_policy_and_deletion_paths(test_settings: Settings, environment: str) -> None:
    service = CookieService(test_settings.model_copy(update={"environment": environment}))
    response = Response()
    service.set_session_cookies(response, "access", "refresh")

    def read_cookies(response: Response) -> SimpleCookie:
        cookies = SimpleCookie()
        for header in response.headers.getlist("set-cookie"):
            cookies.load(header)
        return cookies

    cookies = read_cookies(response)
    policy = {
        "access_token": ("access", "/api/v0", "900", True),
        "refresh_token": ("refresh", "/api/v0/auth/refresh", "2592000", True),
        "session_exists": ("1", "/", "2592000", False),
    }
    assert set(cookies) == set(policy)
    cleared = Response()
    service.clear_all_cookies(cleared)
    deleted = read_cookies(cleared)
    assert set(deleted) == set(policy)
    for name, (value, path, max_age, http_only) in policy.items():
        cookie = cookies[name]
        assert (cookie.value, cookie["path"], cookie["max-age"]) == (value, path, max_age)
        assert bool(cookie["httponly"]) == http_only
        assert bool(cookie["secure"]) == (environment == "production")
        assert cookie["samesite"] == "lax"
        assert (deleted[name]["path"], deleted[name]["max-age"]) == (path, "0")
