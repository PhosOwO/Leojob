from __future__ import annotations

from abc import ABC

from jat.core.models import RawApplication, SessionConfig


class AdapterNotImplementedError(NotImplementedError):
    pass


class AdapterSessionError(RuntimeError):
    pass


class CompanyAdapter(ABC):
    company: str
    display_name: str

    def __init__(self, session: SessionConfig | None = None) -> None:
        self.session = session

    def fetch_applications(self) -> list[RawApplication]:
        """Fetch all applications for this company in one request flow."""
        session = self.require_session()
        return self._fetch_applications(session)

    def _fetch_applications(self, session: SessionConfig) -> list[RawApplication]:
        raise AdapterNotImplementedError("个人投递进度接口尚未验证")

    def require_session(self) -> SessionConfig:
        if self.session is None or not self.session.enabled:
            raise AdapterSessionError("未登录或 Session 未启用")
        if not self.session.headers:
            raise AdapterSessionError("未配置 Cookie/Header")
        if any(value.strip().upper() == "TODO" for value in self.session.headers.values()):
            raise AdapterSessionError("Cookie/Header 仍是 TODO，请替换为登录后的真实值")
        return self.session


