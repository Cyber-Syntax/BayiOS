from __future__ import annotations

from bayios.web.templating import (
    tr_movement_note,
    tr_price_field,
    tr_price_source,
)


def test_price_history_field_labels_are_turkish() -> None:
    assert tr_price_field("regular_price") == "Normal Fiyat"
    assert tr_price_field("website_discounted_price") == "Oliz / İndirimli Fiyat"
    assert tr_price_field("cost_price") == "Alış Maliyeti"


def test_price_history_source_labels_are_turkish() -> None:
    assert tr_price_source("manual") == "Manuel"
    assert tr_price_source("csv_import") == "CSV İçe Aktarma"
    assert tr_price_source("scraper_import") == "Scraper İçe Aktarma"
    assert tr_price_source("other") == "Diğer"


def test_unknown_and_empty_price_history_values_pass_through() -> None:
    assert tr_price_field("future_field") == "future_field"
    assert tr_price_source("future_source") == "future_source"
    assert tr_price_field(None) == ""
    assert tr_price_source(None) == ""


def test_legacy_english_stock_movement_notes_are_turkish() -> None:
    assert (
        tr_movement_note("Stock update from bayios-urunler-20-11-2026-17-54.xlsx")
        == "Stok güncellemesi: bayios-urunler-20-11-2026-17-54.xlsx"
    )
    assert (
        tr_movement_note("Initial import from catalog.csv")
        == "İlk içe aktarma: catalog.csv"
    )


def test_other_stock_movement_notes_pass_through_unchanged() -> None:
    assert tr_movement_note("hasarlı ürün") == "hasarlı ürün"
    assert tr_movement_note("Aylık Depo Sayımı") == "Aylık Depo Sayımı"
    assert tr_movement_note("") == ""
    assert tr_movement_note(None) == ""
