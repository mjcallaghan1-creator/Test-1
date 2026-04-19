"""Restriction and AMI reference data models.

This module covers the second tier of the schema:
    UnitRestriction -> a regulatory commitment on a unit (LIHTC, HPD, HUD)
    AmiTable        -> a published AMI table version (e.g., HUD FY2025 NY MSA)
    AmiLimit        -> one row per (table, household size, AMI tier)
    ProgramRule     -> versioned reference to which Python rule engine applies

Design principles enforced here:
- A unit can carry MULTIPLE restrictions (LIHTC + HPD layered). Each is
  one row in unit_restriction; we never flatten to a single "tier."
- AMI tables are immutable. When HUD publishes new limits, we insert a
  new ami_table row with a new version_label; we never update old rows.
- Every compliance determination (later, in income_certification) will
  store the exact ami_limit_id used, so the math is reproducible from
  the database alone.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.core import Unit


# ---------------------------------------------------------------------------
# AmiTable: a published HUD AMI table for a given MSA and year
# ---------------------------------------------------------------------------
class AmiTable(Base):
    """A published HUD AMI table.

    Example: "HUD FY2025 NY-Newark-Jersey City MSA" — the table HUD
    publishes annually that defines income limits for that MSA.

    These rows are IMMUTABLE. When a new table is published, insert a
    new row. Never update an existing row, because compliance
    determinations point at specific table IDs.
    """

    __tablename__ = "ami_table"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    version_label: Mapped[str] = mapped_column(String(128), nullable=False)
    # Human-readable label, e.g., "HUD FY2025 NY-NJ MSA"

    msa_code: Mapped[str] = mapped_column(String(16), nullable=False)
    # Same code used on Property.msa_code, so we can join.

    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    # When HUD says this table takes effect.

    published_by: Mapped[str] = mapped_column(
        String(64), nullable=False, default="HUD"
    )
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    limits: Mapped[list["AmiLimit"]] = relationship(
        "AmiLimit",
        back_populates="table",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint(
            "version_label", "msa_code", name="uq_ami_table_version_msa"
        ),
    )

    def __repr__(self) -> str:
        return f"<AmiTable {self.version_label!r} msa={self.msa_code}>"


# ---------------------------------------------------------------------------
# AmiLimit: one row per (table, household size, AMI tier)
# ---------------------------------------------------------------------------
class AmiLimit(Base):
    """One income/rent limit row from an AMI table.

    A complete AMI table has roughly:
        ~7 household sizes (1, 2, 3, 4, 5, 6, 7, 8)
      x ~6 AMI tiers (30, 40, 50, 60, 80, 120)
      = ~42 rows per MSA per year

    `income_limit` is the income cap for the household at that tier.
    `max_rent_*` are the maximum gross rents by bedroom count, derived
    from income limits via the standard 30%-of-income / 1.5-person-per-
    bedroom convention. We store them denormalized because HUD publishes
    them this way and recomputing on the fly invites bugs.

    Money columns use Numeric(12, 2) — never float. Floats lose pennies.
    """

    __tablename__ = "ami_limit"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    ami_table_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ami_table.id", ondelete="CASCADE"),
        nullable=False,
    )

    household_size: Mapped[int] = mapped_column(Integer, nullable=False)
    ami_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    # 30, 40, 50, 60, 80, 120, etc.

    income_limit: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    # Max gross rent per bedroom count (HUD-published).
    # Nullable because a table might not include every bedroom column.
    max_rent_studio: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    max_rent_1br: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    max_rent_2br: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    max_rent_3br: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    max_rent_4br: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )

    table: Mapped["AmiTable"] = relationship("AmiTable", back_populates="limits")

    __table_args__ = (
        UniqueConstraint(
            "ami_table_id",
            "household_size",
            "ami_percent",
            name="uq_ami_limit_table_size_tier",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<AmiLimit hh={self.household_size} {self.ami_percent}% "
            f"income={self.income_limit}>"
        )


# ---------------------------------------------------------------------------
# ProgramRule: versioned pointer to a rule engine module
# ---------------------------------------------------------------------------
class ProgramRule(Base):
    """A versioned reference to which Python module implements a program's rules.

    We don't try to model the entire LIHTC rulebook in tables. Instead,
    each program version points to a Python module path (e.g.,
    "app.rules.lihtc_v1") that the rule engine dispatches to. This lets
    the SQL stay simple while the actual logic lives in code that can
    be tested with pytest + hypothesis.

    `version` increments when rules change (statute, regulation, IRS
    guidance). Old determinations keep pointing at the old version,
    so we never lose audit trail.
    """

    __tablename__ = "program_rule"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    program: Mapped[str] = mapped_column(String(32), nullable=False)
    # 'LIHTC_9', 'LIHTC_4', 'HPD_15_15', 'HDC_ELLA', 'HUD_HAP', 'NYC_421a'

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)

    rule_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    rule_module_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    # e.g., "app.rules.lihtc_v1" — Python import path

    __table_args__ = (
        UniqueConstraint("program", "version", name="uq_program_rule_program_version"),
    )

    def __repr__(self) -> str:
        return f"<ProgramRule {self.program} v{self.version}>"


# ---------------------------------------------------------------------------
# UnitRestriction: a regulatory commitment on a unit
# ---------------------------------------------------------------------------
class UnitRestriction(Base):
    """A single regulatory commitment on a unit.

    THIS IS THE CRITICAL TABLE. A unit can have many restrictions —
    a Blondell unit might be HPD 15/15 only; a future Aspen Stratford
    unit might be LIHTC + HUD HAP layered. We never collapse layered
    restrictions; each one is its own row.

    `effective_from` and `effective_to` model the time dimension. A
    restriction can end (e.g., affordability period expires) without
    deleting the row — set effective_to and the rule engine filters
    by date.

    `set_aside_basis` distinguishes restrictions that only cap household
    income (e.g., NYC 421a in some forms) from restrictions that cap
    BOTH income and rent (LIHTC, HUD).
    """

    __tablename__ = "unit_restriction"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("unit.id", ondelete="CASCADE"),
        nullable=False,
    )

    program: Mapped[str] = mapped_column(String(32), nullable=False)
    # Same vocabulary as ProgramRule.program

    ami_tier: Mapped[int] = mapped_column(Integer, nullable=False)
    # 30, 40, 50, 60, 80, 120

    set_aside_basis: Mapped[str] = mapped_column(
        String(32), nullable=False, default="income_and_rent"
    )
    # 'income_only' or 'income_and_rent'

    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    regulatory_doc_ref: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    # e.g., "Blondell RAC §3.2(a)" — pointer to the source document

    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    # Soft-active flag for quick filtering. Effective dates are the
    # source of truth, but this avoids a date comparison on every query.

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    unit: Mapped["Unit"] = relationship("Unit")

    def __repr__(self) -> str:
        return (
            f"<UnitRestriction {self.program} @{self.ami_tier}% "
            f"unit_id={self.unit_id}>"
        )
