"""Track overlapping top-level navigations by WebView2 navigation ID."""
from dataclasses import dataclass

from .engine.network import navigation_failure


@dataclass
class NavigationState:
    navigation_id: str | None = None
    loading: bool = False
    message: str = "Ready"

    def start(self, navigation_id: str):
        self.navigation_id = navigation_id
        self.loading = True
        self.message = "Loading…"

    def fail(self, navigation_id: str, code: int) -> bool:
        if not self.loading or navigation_id != self.navigation_id:
            return False
        failure = navigation_failure(code)
        self.message = f"{failure.description} (WebView2 error {code})."
        return True

    def complete(self, navigation_id: str, success: bool) -> bool:
        if not self.loading or navigation_id != self.navigation_id:
            return False
        self.loading = False
        if success:
            self.message = "Page loaded"
        elif self.message == "Loading…":
            self.message = "Navigation failed (error details unavailable)."
        return True
