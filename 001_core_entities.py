"""Core entity models — the foundation of the asset management system.

This module covers the four root entities from DATA_MODEL.md:
    Entity   -> the legal owner (Exact Capital, project LLC, JV partner)
    Property -> a physical project at one address with one regulatory wrapper
    Building -> a structure within a property (LIHTC tracks at building level)
    Unit     -> the atomic asset

These are the "skeleton" tables. Restrictions, AMI tables, leases, and
compliance events come in migrations 002 and 003.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    ARRAY,
    Date,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    # Forward references for relationships defined in later migrations
    pass


# ---------------------------------------------------------------------------
# Entity: the legal owner
# ---------------------------------------------------------------------------
class Entity(Base):
    """A legal entity that owns property or participates in ownership.

    Examples: Exact Capital Group LLC, Exact Ventures LLC, project-level
    LLCs (e.g., "Blondell Commons LLC"), JV partners (Peebles Corporation).

    `parent_entity_id` lets us model JV / parent-subsidiary structures
    without forcing a flat list. A project LLC can point to its managing
    member; Exact Ventures can point to Exact Capital.
    """

    __tablename__ = "entity"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    entity_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # 'corp', 'llc', 'lp', 'individual'
    ein: Mapped[str | None] = mapped_column(String(20), nullable=True)

    parent_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("entity.id", ondelete="RESTRICT"),
        nullable=True,
    )

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Self-referential relationship for parent/child entities
    parent: Mapped["Entity | None"] = relationship(
        "Entity",
        remote_side="Entity.id",
        back_populates="children",
    )
    children: Mapped[list["Entity"]] = relationship(
        "Entity",
        back_populates="parent",
    )

    # Reverse relationship: properties this entity owns
    properties: Mapped[list["Property"]] = relationship(
        "Property",
        back_populates="owning_entity",
    )

    def __repr__(self) -> str:
        return f"<Entity {self.legal_name!r}>"


# ---------------------------------------------------------------------------
# Property: a physical project
# ---------------------------------------------------------------------------
class Property(Base):
    """A real estate project at a single address.

    One property maps to one regulatory wrapper (one set of program tags,
    one compliance period). If you have two phases of a development on
    adjacent parcels with different LIHTC allocations, that's two properties.

    `program_tags` is a Postgres array so a single property can carry
    multiple program affiliations (e.g., LIHTC + HPD 15/15 + 421a).
    The actual rules live in `unit_restriction` rows; these tags are
    just a fast filter for "show me all our LIHTC properties."
    """

    __tablename__ = "property"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    # Address
    street_address: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(2), nullable=False)  # USPS code
    zip: Mapped[str] = mapped_column(String(10), nullable=False)
    msa_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # MSA matters because AMI tables are published per MSA. NYC and Newark
    # are different MSAs; an Atlanta property uses the Atlanta MSA table.

    owning_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("entity.id", ondelete="RESTRICT"),
        nullable=False,
    )

    total_units: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Cached aggregate; recomputed when units are added/removed.

    program_tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)),
        nullable=False,
        default=list,
        server_default="{}",
    )

    placed_in_service_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    compliance_period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    compliance_period_end: Mapped[date | None] = mapped_column(Date, nullable=True)

    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="predevelopment",
    )
    # 'predevelopment', 'construction', 'lease_up', 'stabilized', 'disposed'

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    owning_entity: Mapped["Entity"] = relationship(
        "Entity",
        back_populates="properties",
    )
    buildings: Mapped[list["Building"]] = relationship(
        "Building",
        back_populates="property",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Property {self.name!r} ({self.city}, {self.state})>"


# ---------------------------------------------------------------------------
# Building: a structure within a property
# ---------------------------------------------------------------------------
class Building(Base):
    """A building within a property.

    Why this layer exists: LIHTC compliance is tracked at the BIN level
    (Building Identification Number, IRS Form 8609). A property can have
    multiple buildings each with its own BIN, its own placed-in-service
    date, and therefore its own compliance period start.

    For single-building properties, you still create one Building row.
    Don't try to be clever and put units directly under Property.
    """

    __tablename__ = "building"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("property.id", ondelete="CASCADE"),
        nullable=False,
    )

    bin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Building Identification Number for LIHTC. Nullable because non-LIHTC
    # buildings won't have one.

    street_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Override only if different from the parent Property's address
    # (e.g., a multi-building site with separate street numbers).

    placed_in_service_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    property: Mapped["Property"] = relationship(
        "Property",
        back_populates="buildings",
    )
    units: Mapped[list["Unit"]] = relationship(
        "Unit",
        back_populates="building",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Building bin={self.bin!r} property_id={self.property_id}>"


# ---------------------------------------------------------------------------
# Unit: the atomic asset
# ---------------------------------------------------------------------------
class Unit(Base):
    """A single rentable unit (apartment, commercial space, super's unit).

    This is the atomic record everything else hangs off of: restrictions,
    leases, rent schedules, reconciliation rows. Keep this table lean —
    physical attributes only. Anything that changes over time (rent,
    occupancy, restriction tier) belongs in a related table.
    """

    __tablename__ = "unit"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    building_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("building.id", ondelete="CASCADE"),
        nullable=False,
    )

    unit_number: Mapped[str] = mapped_column(String(32), nullable=False)
    floor: Mapped[int | None] = mapped_column(Integer, nullable=True)

    bedrooms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # 0 = studio. Use 0 not NULL so rent-limit lookups don't have to handle NULL.

    bathrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Stored as integer (count of bathrooms). If you need half-baths,
    # promote to a Numeric later — but most affordable housing reporting
    # only cares about bedroom count for rent limits.

    square_feet: Mapped[int | None] = mapped_column(Integer, nullable=True)

    unit_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="residential",
    )
    # 'residential', 'commercial', 'super', 'model', 'common_area'
    # Super's units and model units are typically excluded from compliance
    # counts — flagging them here lets us filter cleanly later.

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    building: Mapped["Building"] = relationship(
        "Building",
        back_populates="units",
    )

    def __repr__(self) -> str:
        return f"<Unit {self.unit_number!r} building_id={self.building_id}>"
