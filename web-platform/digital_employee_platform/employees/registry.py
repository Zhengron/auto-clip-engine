from __future__ import annotations

from collections.abc import Callable

from core.models import DigitalEmployee


class EmployeeRegistry:
    def __init__(self):
        self._employees: dict[str, DigitalEmployee] = {}
        self._handlers: dict[str, Callable] = {}

    def register(self, employee: DigitalEmployee, handler: Callable) -> None:
        self._employees[employee.id] = employee
        self._handlers[employee.id] = handler

    def list(self) -> list[dict]:
        return [employee.to_dict() for employee in self._employees.values()]

    def get(self, employee_id: str) -> DigitalEmployee | None:
        return self._employees.get(employee_id)

    def handler(self, employee_id: str) -> Callable:
        if employee_id not in self._handlers:
            raise KeyError(f"Unknown employee: {employee_id}")
        return self._handlers[employee_id]
