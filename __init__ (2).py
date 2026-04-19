"""SQLAlchemy declarative base.

All ORM models inherit from `Base`. Keeping this in its own module avoids
circular imports between models and the database session.
"""

from datetime import datetime
from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Project-wide declarative base.

    Every table gets `created_at` and `updated_at` for auditability.
    Compliance records are audit material — we never want a row without
    knowing when it was created or last touched.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
