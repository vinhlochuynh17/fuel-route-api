from typing import Any

from django.db import models


class CharCodeField(models.CharField):
    """A fixed-length CHAR(n) column."""

    def db_type(self, connection: Any) -> str:
        return f"char({self.max_length})"

    def get_internal_type(self) -> str:
        # Django's PostgreSQL bulk insert casts built-in types without their length, and
        # a bare "char" holds one character. A type of our own takes the ordinary insert.
        return "CharCodeField"
