from __future__ import annotations

from abc import ABC, abstractmethod


class BaseMetric(ABC):
    name: str
    description: str

    @abstractmethod
    def compute(self, trajectory):
        """
        Returns a dict of {metric_key: value}.
        One metric class can return multiple related values.
        """
        raise NotImplementedError
