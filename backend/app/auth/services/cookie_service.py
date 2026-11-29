from datetime import timedelta

from fastapi import Response

from app.core.config import Settings


class CookieService:
    """Issue and clear the three cookies that represent a browser session."""

    access_path = "/api/v0"
    refresh_path = "/api/v0/auth/refresh"
    session_path = "/"

    def __init__(self, settings: Settings) -> None:
        self.secure = settings.is_production

    def set_session_cookies(self, response: Response, access_token: str, refresh_token: str) -> None:
        refresh_max_age = int(timedelta(days=30).total_seconds())
        response.set_cookie(
            "access_token", access_token, path=self.access_path,
            max_age=int(timedelta(minutes=15).total_seconds()), httponly=True, secure=self.secure, samesite="lax",
        )
        response.set_cookie(
            "refresh_token", refresh_token, path=self.refresh_path,
            max_age=refresh_max_age, httponly=True, secure=self.secure, samesite="lax",
        )
        response.set_cookie(
            "session_exists", "1", path=self.session_path,
            max_age=refresh_max_age, httponly=False, secure=self.secure, samesite="lax",
        )

    def clear_all_cookies(self, response: Response) -> None:
        response.delete_cookie("access_token", path=self.access_path)
        response.delete_cookie("refresh_token", path=self.refresh_path)
        response.delete_cookie("session_exists", path=self.session_path)
