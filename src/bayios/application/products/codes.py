from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from bayios.application.errors import ValidationError
from bayios.application.ports.unit_of_work import UnitOfWork

MAX_PRODUCT_CODE_LINES = 2_000

_HEADER_LABELS = frozenset(
    {
        "ürün id",
        "urun id",
        "id",
        "ürün kodu",
        "urun kodu",
        "product id",
        "product_id",
        "external_id",
    }
)
_INTEGER_WITH_ZERO_DECIMAL = re.compile(r"\d+\.0")


@dataclass(frozen=True)
class ProductCodeLine:
    code: str
    line_number: int


@dataclass(frozen=True)
class ParsedProductCodes:
    unique: tuple[ProductCodeLine, ...]
    duplicates: tuple[ProductCodeLine, ...]
    input_count: int


@dataclass(frozen=True)
class ProductCodeMatch:
    product_id: uuid.UUID
    product_name: str
    external_id: str | None
    is_archived: bool
    input_code: str
    line_number: int
    matched_via: str


@dataclass(frozen=True)
class ProductCodeResolution:
    items: tuple[ProductCodeMatch, ...]
    missing: tuple[ProductCodeLine, ...]
    duplicate_lines: tuple[ProductCodeLine, ...]
    input_count: int


def parse_product_code_text(text: str) -> ParsedProductCodes:
    """Parse a pasted product-ID column into ordered, unique code lines."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    seen: dict[str, ProductCodeLine] = {}
    duplicates: list[ProductCodeLine] = []
    input_count = 0

    for line_number, raw_line in enumerate(normalized.split("\n"), start=1):
        code = raw_line.strip()
        if not code or code.casefold() in _HEADER_LABELS:
            continue
        if _INTEGER_WITH_ZERO_DECIMAL.fullmatch(code):
            code = code[:-2]
        input_count += 1
        if input_count > MAX_PRODUCT_CODE_LINES:
            limit = f"{MAX_PRODUCT_CODE_LINES:,}".replace(",", ".")
            raise ValidationError(
                f"Tek seferde en fazla {limit} ürün ID'si yapıştırabilirsiniz."
            )
        if code in seen:
            duplicates.append(ProductCodeLine(code=code, line_number=line_number))
            continue
        seen[code] = ProductCodeLine(code=code, line_number=line_number)

    if not seen:
        raise ValidationError("En az bir ürün ID'si girin.")

    return ParsedProductCodes(
        unique=tuple(seen.values()),
        duplicates=tuple(duplicates),
        input_count=input_count,
    )


def resolve_product_codes(uow: UnitOfWork, text: str) -> ProductCodeResolution:
    """Resolve pasted product IDs against current IDs and old-ID aliases."""
    parsed = parse_product_code_text(text)
    with uow:
        products = uow.products.get_by_external_ids_including_history(
            [line.code for line in parsed.unique]
        )

    items: list[ProductCodeMatch] = []
    missing: list[ProductCodeLine] = []
    for line in parsed.unique:
        product = products.get(line.code)
        if product is None:
            missing.append(line)
            continue
        items.append(
            ProductCodeMatch(
                product_id=product.id,
                product_name=product.name,
                external_id=product.external_id,
                is_archived=bool(product.is_archived),
                input_code=line.code,
                line_number=line.line_number,
                matched_via=(
                    "external_id"
                    if product.external_id == line.code
                    else "history"
                ),
            )
        )

    return ProductCodeResolution(
        items=tuple(items),
        missing=tuple(missing),
        duplicate_lines=parsed.duplicates,
        input_count=parsed.input_count,
    )
