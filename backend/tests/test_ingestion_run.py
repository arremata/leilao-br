import asyncio

from db.base import get_engine, init_db, make_session_factory
from db.models import Property, PropertyEvent
from ingestion.adapters.base import RawListing
from ingestion.adapters.caixa_csv import CaixaCsvAdapter
from ingestion.run import ingest


class _StubAdapter(CaixaCsvAdapter):
    """Caixa adapter whose fetch_raw returns injected rows (no network)."""

    def __init__(self, uf, rows):
        super().__init__(uf=uf)
        self._rows = rows

    def fetch_raw(self):
        return self._rows

    async def fetch_raw_async(self):
        return self._rows


def _stub_validate_photo_url(url):
    """Hermetic validator: assume every derived photo URL is valid so the tests
    don't hit the live Caixa /fotos/ endpoint. ingest() resolves the photo but
    the photo content itself is irrelevant to these upsert/event tests."""
    return True


def _row(source_id, preco, modalidade="Outros"):
    return RawListing(
        source="caixa", source_id=source_id,
        raw={
            "source_id": source_id, "uf": "PR", "city": "CURITIBA",
            "neighborhood": "CENTRO", "address": f"RUA {source_id}",
            "preco": preco, "avaliacao": "200.000,00", "desconto_csv": "0",
            "descricao": "Casa, área total 50,00 m2, 2 quartos.",
            "modalidade": modalidade, "detail_url": "http://x",
        },
    )


def _factory():
    engine = get_engine("sqlite://")
    init_db(engine)
    return make_session_factory(engine)


def test_ingest_inserts_new_properties_and_new_events():
    factory = _factory()
    adapter = _StubAdapter("PR", [_row("1", "100.000,00"), _row("2", "90.000,00")])
    summary = asyncio.run(ingest(
        factory, adapter, validate_photo_url=_stub_validate_photo_url,
    ))
    assert summary.inserted == 2
    with factory() as s:
        assert s.query(Property).count() == 2
        assert s.query(PropertyEvent).filter_by(event_type="new").count() == 2


def test_ingest_second_run_detects_price_change():
    factory = _factory()
    asyncio.run(ingest(
        factory, _StubAdapter("PR", [_row("1", "100.000,00")]),
        validate_photo_url=_stub_validate_photo_url,
    ))
    summary = asyncio.run(ingest(
        factory, _StubAdapter("PR", [_row("1", "80.000,00")]),
        validate_photo_url=_stub_validate_photo_url,
    ))
    assert summary.updated == 1
    with factory() as s:
        prop = s.query(Property).filter_by(source_id="1").one()
        assert prop.preco == 80000.0
        ev = s.query(PropertyEvent).filter_by(event_type="price_change").one()
        assert ev.old_value == "100000.0"
        assert ev.new_value == "80000.0"


def test_ingest_marks_missing_properties_removed():
    factory = _factory()
    asyncio.run(ingest(
        factory, _StubAdapter("PR", [_row("1", "100.000,00"), _row("2", "90.000,00")]),
        validate_photo_url=_stub_validate_photo_url,
    ))
    summary = asyncio.run(ingest(
        factory, _StubAdapter("PR", [_row("1", "100.000,00")]),
        validate_photo_url=_stub_validate_photo_url,
    ))
    assert summary.removed == 1
    with factory() as s:
        gone = s.query(Property).filter_by(source_id="2").one()
        assert gone.status == "removed"
        assert s.query(PropertyEvent).filter_by(event_type="removed").count() == 1


def test_ingest_geocodes_new_properties_when_geocoder_given():
    factory = _factory()

    class _Geo:
        def geocode(self, address):
            return (-25.4, -49.2)

    asyncio.run(ingest(
        factory, _StubAdapter("PR", [_row("1", "100.000,00")]),
        geocoder=_Geo(), validate_photo_url=_stub_validate_photo_url,
    ))
    with factory() as s:
        prop = s.query(Property).filter_by(source_id="1").one()
        assert prop.lat == -25.4
        assert prop.lng == -49.2
        assert prop.geocode_status == "ok"


from ingestion.run import _preco_changed, build_parser, run_cli


def test_preco_changed_ignores_subcent_noise():
    # Differences below half a cent are float noise, not real price changes.
    assert _preco_changed(100000.0, 100000.004) is False
    assert _preco_changed(100000.0, 100000.0) is False
    # A one-cent difference is a real change.
    assert _preco_changed(100000.0, 100000.01) is True
    # None handling: appearing/disappearing prices count as a change.
    assert _preco_changed(None, 100.0) is True
    assert _preco_changed(100.0, None) is True
    assert _preco_changed(None, None) is False


def test_build_parser_defaults():
    args = build_parser().parse_args([])
    assert args.source == "caixa"
    assert args.uf == "PR"
    assert args.file is None


def test_run_cli_with_file(tmp_path):
    csv_text = (
        "N° do imóvel;UF;Cidade;Bairro;Endereço;Preço;Valor de avaliação;Desconto;"
        "Descrição;Modalidade de venda;Link de acesso\n"
        "555;PR;CURITIBA;CENTRO;RUA Z, 9;10.000,00;20.000,00;50,0;"
        "Casa, área total 40,00 m2, 1 quarto.;Outros;http://x\n"
    )
    csv_file = tmp_path / "lista.csv"
    csv_file.write_bytes(csv_text.encode("latin-1"))

    factory = _factory()
    summary = run_cli(
        ["--uf", "PR", "--file", str(csv_file)],
        session_factory=factory,
        validate_photo_url=_stub_validate_photo_url,
    )
    assert summary.inserted == 1
    with factory() as s:
        assert s.query(Property).filter_by(source_id="555").count() == 1


# --- list downloaded by hand (--file) ----------------------------------------

from datetime import date, datetime, timezone

import pytest

from ingestion.adapters.caixa_csv import parse_list_date
from ingestion.run import SnapshotValidationError, _validate_list_date


def _write_list(tmp_path, modalidade="Leilão SFI - Edital Único", generated="18/12/2026"):
    path = tmp_path / "Lista_imoveis_PR.csv"
    path.write_bytes((
        f" Lista de Imóveis da Caixa;;Data de geração:;{generated};;;;;;;\n"
        " N° do imóvel;UF;Cidade;Bairro;Endereço;Preço;Valor de avaliação;Desconto;"
        "Financiamento;Descrição;Modalidade de venda;Link de acesso\n\n"
        " 555 ;PR ;CURITIBA ;CENTRO ;RUA Z, N. 9 ;10.000,00;20.000,00;50.00;Não;"
        f"Casa, 40.00 de área total, 1 qto(s).;{modalidade};"
        "https://venda-imoveis.caixa.gov.br/sistema/detalhe-imovel.asp?hdnimovel=555\n"
    ).encode("latin-1"))
    return path


async def _no_detail_pages(urls):
    raise AssertionError("a manual list must not open Caixa detail pages")


def _import(factory, path):
    return run_cli(
        ["--uf", "PR", "--file", str(path)], session_factory=factory,
        validate_photo_url=_stub_validate_photo_url,
        fetch_auction_dates=_no_detail_pages,
    )


def test_parse_list_date_reads_caixa_preamble():
    assert parse_list_date(" Lista;;Data de geração:;14/07/2026;;\n".encode("latin-1")) == date(2026, 7, 14)
    assert parse_list_date(b"UF;Cidade\nPR;CURITIBA\n") is None


def test_validate_list_date_rejects_undated_old_and_future_lists():
    today = date(2026, 12, 28)
    _validate_list_date(date(2026, 12, 28), 7, today)
    _validate_list_date(date(2026, 12, 21), 7, today)
    for bad in (None, date(2026, 12, 20), date(2026, 12, 29)):
        with pytest.raises(SnapshotValidationError):
            _validate_list_date(bad, 7, today)


def test_run_cli_refuses_old_list_before_writing(tmp_path):
    factory = _factory()
    with pytest.raises(SnapshotValidationError):
        run_cli(
            ["--file", str(_write_list(tmp_path, generated="01/01/2020")), "--max-age-days", "7"],
            session_factory=factory, validate_photo_url=_stub_validate_photo_url,
        )
    with factory() as s:
        assert s.query(Property).count() == 0


def test_manual_list_keeps_known_dates_and_uses_its_own_date(tmp_path):
    factory = _factory()
    path = _write_list(tmp_path)
    _import(factory, path)
    with factory() as s:
        prop = s.query(Property).one()
        assert (prop.last_seen_at.year, prop.last_seen_at.month, prop.last_seen_at.day) == (2026, 12, 18)
        prop.first_auction_at = datetime(2027, 1, 10, 13, tzinfo=timezone.utc)
        prop.first_auction_price = 10000.0
        s.commit()

    _import(factory, path)
    with factory() as s:
        prop = s.query(Property).one()
        assert prop.first_auction_at is not None
        assert prop.first_auction_price == 10000.0


def test_changed_sale_type_drops_the_previous_auction_schedule(tmp_path):
    factory = _factory()
    _import(factory, _write_list(tmp_path))
    with factory() as s:
        prop = s.query(Property).one()
        prop.first_auction_at = datetime(2026, 12, 1, 13, tzinfo=timezone.utc)
        prop.second_auction_at = datetime(2026, 12, 8, 13, tzinfo=timezone.utc)
        prop.first_auction_price = 20000.0
        prop.second_auction_price = 10000.0
        prop.dates_fetched_at = datetime(2026, 11, 27, tzinfo=timezone.utc)
        s.commit()

    _import(factory, _write_list(tmp_path, modalidade="Venda Direta Online"))
    with factory() as s:
        prop = s.query(Property).one()
        assert prop.modalidade == "Venda Direta Online"
        assert prop.first_auction_at is None and prop.second_auction_at is None
        assert prop.first_auction_price is None and prop.second_auction_price is None
        assert prop.dates_fetched_at is None
