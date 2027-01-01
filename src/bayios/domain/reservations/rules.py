from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

REMINDER_MONTHS = 13
SNOOZE_MONTHS = 1
MIN_REMINDER_MONTHS = 1
MAX_REMINDER_MONTHS = 60


class ReservationStatus(StrEnum):
    RESERVED = "reserved"
    DELIVERY_REQUESTED = "delivery_requested"
    DEPOT_READY = "depot_ready"
    SERVICE_ASSIGNED = "service_assigned"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class ReminderStatus(StrEnum):
    PENDING = "pending"
    SNOOZED = "snoozed"
    RESOLVED = "resolved"


ACTIVE_STATUSES: tuple[ReservationStatus, ...] = (
    ReservationStatus.RESERVED,
    ReservationStatus.DELIVERY_REQUESTED,
    ReservationStatus.DEPOT_READY,
    ReservationStatus.SERVICE_ASSIGNED,
)
TERMINAL_STATUSES: frozenset[ReservationStatus] = frozenset(
    {ReservationStatus.DELIVERED, ReservationStatus.CANCELLED}
)

SUMMARY_RESERVED = "Rezerve"
SUMMARY_PARTIAL = "Kısmi süreçte"
SUMMARY_DELIVERED = "Teslim edildi"
SUMMARY_CANCELLED = "İptal"
SUMMARY_PARTIALLY_CANCELLED = "Kısmen iptal"
SUMMARY_EMPTY = "Boş"


@dataclass(frozen=True)
class StockPosition:
    physical: int
    open_reservation: int


@dataclass(frozen=True)
class ReservationSummary:
    total_quantity: int
    delivered_quantity: int
    cancelled_quantity: int
    open_quantity: int
    label: str

    @property
    def is_open(self) -> bool:
        return self.open_quantity > 0


@dataclass(frozen=True)
class ReservationItem:
    """A quantity-bearing reservation line with independent delivery progress.

    The status tracks the operational phase of the line; delivered and cancelled
    quantities track the closed part of the quantity independently. Status changes
    never touch physical stock; only ``deliver`` does.
    """

    product_id: str | None
    quantity: int
    delivered_quantity: int = 0
    cancelled_quantity: int = 0
    status: ReservationStatus = ReservationStatus.RESERVED
    product_name: str = ""

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("Miktar sıfırdan büyük olmalıdır.")
        if self.delivered_quantity < 0 or self.cancelled_quantity < 0:
            raise ValueError("Teslim ve iptal miktarları negatif olamaz.")
        if self.delivered_quantity + self.cancelled_quantity > self.quantity:
            raise ValueError("Teslim ve iptal miktarları toplam miktarı aşamaz.")

    @property
    def open_quantity(self) -> int:
        return self.quantity - self.delivered_quantity - self.cancelled_quantity

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    @property
    def is_removable(self) -> bool:
        return self.delivered_quantity == 0 and self.cancelled_quantity == 0

    def ensure_removable(self) -> None:
        if not self.is_removable:
            raise ValueError(
                "Teslim veya iptal miktarı olan satır kaldırılamaz."
            )

    def change_quantity(self, new_quantity: int) -> ReservationItem:
        if self.is_terminal:
            raise ValueError("Tamamlanmış rezervasyon satırının miktarı değiştirilemez.")
        if new_quantity <= 0:
            raise ValueError("Miktar sıfırdan büyük olmalıdır.")
        closed_quantity = self.delivered_quantity + self.cancelled_quantity
        if new_quantity < closed_quantity:
            raise ValueError(
                "Miktar, teslim ve iptal edilen miktarların altına inemez."
            )
        status = self.status
        if new_quantity == closed_quantity:
            status = (
                ReservationStatus.DELIVERED
                if self.delivered_quantity > 0
                else ReservationStatus.CANCELLED
            )
        return replace(self, quantity=new_quantity, status=status)

    def deliver(
        self,
        quantity: int,
        physical_stock: int,
        idempotency_key: str,
        processed_idempotency_keys: frozenset[str] = frozenset(),
        low_stock_reason: str | None = None,
    ) -> DeliveryOutcome:
        if idempotency_key in processed_idempotency_keys:
            return DeliveryOutcome(
                item=self,
                physical_stock=physical_stock,
                processed_idempotency_keys=processed_idempotency_keys,
            )
        if self.is_terminal:
            raise ValueError("Tamamlanmış rezervasyon satırı teslim edilemez.")
        if quantity <= 0:
            raise ValueError("Teslim miktarı sıfırdan büyük olmalıdır.")
        if quantity > self.open_quantity:
            raise ValueError("Teslim miktarı açık miktarı aşamaz.")
        low_stock = quantity > physical_stock
        if low_stock and not low_stock_reason:
            raise ValueError("Fiziksel stok yetersizken gerekçe girilmelidir.")

        delivered_quantity = self.delivered_quantity + quantity
        status = (
            ReservationStatus.DELIVERED
            if self.open_quantity == quantity
            else self.status
        )
        return DeliveryOutcome(
            item=replace(
                self,
                delivered_quantity=delivered_quantity,
                status=status,
            ),
            physical_stock=physical_stock - quantity,
            processed_idempotency_keys=processed_idempotency_keys | {idempotency_key},
            warning="Fiziksel stok yetersiz." if low_stock else None,
            reason=low_stock_reason,
        )

    def cancel(self, quantity: int) -> ReservationItem:
        if self.is_terminal:
            raise ValueError("Tamamlanmış rezervasyon satırı iptal edilemez.")
        if quantity <= 0:
            raise ValueError("İptal miktarı sıfırdan büyük olmalıdır.")
        if quantity > self.open_quantity:
            raise ValueError("İptal miktarı açık miktarı aşamaz.")
        cancelled_quantity = self.cancelled_quantity + quantity
        status = (
            ReservationStatus.CANCELLED
            if self.open_quantity == quantity
            else self.status
        )
        return replace(
            self,
            cancelled_quantity=cancelled_quantity,
            status=status,
        )

    def return_delivered(self, quantity: int) -> ReservationItem:
        """Take back already delivered units and reopen the line.

        The caller adds the quantity back to physical stock; this method only
        updates the line counters and status.
        """
        if quantity <= 0:
            raise ValueError("İade miktarı sıfırdan büyük olmalıdır.")
        if quantity > self.delivered_quantity:
            raise ValueError("İade miktarı teslim edilen miktarı aşamaz.")
        delivered_quantity = self.delivered_quantity - quantity
        return replace(
            self,
            delivered_quantity=delivered_quantity,
            status=self._status_for_quantities(
                delivered_quantity=delivered_quantity,
                cancelled_quantity=self.cancelled_quantity,
            ),
        )

    def restore_cancelled(self) -> ReservationItem:
        """Undo the whole cancelled quantity and reserve the line again."""
        if self.cancelled_quantity <= 0:
            raise ValueError("Geri alınacak iptal miktarı yok.")
        return replace(
            self,
            cancelled_quantity=0,
            status=self._status_for_quantities(
                delivered_quantity=self.delivered_quantity,
                cancelled_quantity=0,
            ),
        )

    def _status_for_quantities(
        self, *, delivered_quantity: int, cancelled_quantity: int
    ) -> ReservationStatus:
        open_quantity = self.quantity - delivered_quantity - cancelled_quantity
        if open_quantity > 0:
            return ReservationStatus.RESERVED
        if delivered_quantity > 0:
            return ReservationStatus.DELIVERED
        return ReservationStatus.CANCELLED


@dataclass(frozen=True)
class DeliveryOutcome:
    item: ReservationItem
    physical_stock: int
    processed_idempotency_keys: frozenset[str]
    warning: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Reservation:
    items: tuple[ReservationItem, ...]

    def open_quantity_for(self, product_id: str) -> int:
        return sum(
            item.open_quantity
            for item in self.items
            if item.product_id == product_id
        )

    @property
    def summary(self) -> ReservationSummary:
        return summarize_reservation(self.items)


def transition_item(item: ReservationItem, target: ReservationStatus) -> ReservationItem:
    """Move an active line to another active phase without touching stock.

    Intermediate phases are optional: an employee may jump forward and may step
    back until the line is delivered or cancelled. Terminal statuses are produced
    only by ``deliver`` and ``cancel``.
    """
    if item.status in TERMINAL_STATUSES:
        raise ValueError(
            f"Tamamlanmış rezervasyon satırının durumu değiştirilemez: {item.status}"
        )
    if target in TERMINAL_STATUSES:
        raise ValueError(f"{target} yalnızca teslim veya iptal işlemiyle oluşturulur.")
    if target not in ACTIVE_STATUSES:
        raise ValueError(f"Geçersiz rezervasyon hedef durumu: {target}")
    if target is item.status:
        raise ValueError(f"Rezervasyon satırı zaten {target} durumunda.")
    return replace(item, status=target)


def add_reservation_line(
    items: Sequence[ReservationItem],
    item: ReservationItem,
) -> tuple[ReservationItem, ...]:
    """Append a line, refusing a second line for the same product."""
    if item.product_id is not None and any(
        existing.product_id == item.product_id for existing in items
    ):
        raise ValueError("Ürün rezervasyonda zaten mevcut.")
    return (*items, item)


def remove_reservation_line(
    items: Sequence[ReservationItem],
    product_id: str,
) -> tuple[ReservationItem, ...]:
    """Remove a line only while it has no delivered or cancelled quantity."""
    target = next(
        (existing for existing in items if existing.product_id == product_id), None
    )
    if target is None:
        raise ValueError("Rezervasyon satırı bulunamadı.")
    target.ensure_removable()
    return tuple(existing for existing in items if existing is not target)


def summarize_reservation(
    items: Sequence[ReservationItem],
) -> ReservationSummary:
    total_quantity = sum(item.quantity for item in items)
    delivered_quantity = sum(item.delivered_quantity for item in items)
    cancelled_quantity = sum(item.cancelled_quantity for item in items)
    open_quantity = sum(item.open_quantity for item in items)

    if not items:
        label = SUMMARY_EMPTY
    elif open_quantity == 0:
        if cancelled_quantity == total_quantity:
            label = SUMMARY_CANCELLED
        elif delivered_quantity == total_quantity:
            label = SUMMARY_DELIVERED
        else:
            label = SUMMARY_PARTIALLY_CANCELLED
    elif delivered_quantity or cancelled_quantity or any(
        item.status is not ReservationStatus.RESERVED for item in items
    ):
        label = SUMMARY_PARTIAL
    else:
        label = SUMMARY_RESERVED

    return ReservationSummary(
        total_quantity=total_quantity,
        delivered_quantity=delivered_quantity,
        cancelled_quantity=cancelled_quantity,
        open_quantity=open_quantity,
        label=label,
    )


def add_months(moment: datetime, months: int) -> datetime:
    """Calendar month arithmetic that clamps the day to the target month's end."""
    month_index = moment.month - 1 + months
    year = moment.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return moment.replace(year=year, month=month, day=min(moment.day, last_day))


def initial_reminder_due(
    reservation_date: datetime, months: int = REMINDER_MONTHS
) -> datetime:
    """Default reminder due date, configurable from Settings."""
    return add_months(reservation_date, months)


def validate_reminder_months(months: int) -> int:
    if not MIN_REMINDER_MONTHS <= months <= MAX_REMINDER_MONTHS:
        raise ValueError(
            f"Hatırlatma süresi {MIN_REMINDER_MONTHS} ile "
            f"{MAX_REMINDER_MONTHS} ay arasında olmalıdır."
        )
    return months


def default_snooze_due(reference: datetime) -> datetime:
    """Default snooze target: one calendar month after the reference moment."""
    return add_months(reference, SNOOZE_MONTHS)


def is_reservation_resolved(items: Sequence[ReservationItem]) -> bool:
    """A reservation is resolved when no line keeps an open quantity."""
    return all(item.open_quantity == 0 for item in items)


def next_reminder_status(
    current: ReminderStatus,
    items: Sequence[ReservationItem],
) -> ReminderStatus:
    """Resolve finished reservations and reopen them when a line is added again."""
    if is_reservation_resolved(items):
        return ReminderStatus.RESOLVED
    if current is ReminderStatus.RESOLVED:
        return ReminderStatus.PENDING
    return current
