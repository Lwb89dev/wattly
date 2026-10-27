"""End-to-end web tests: full import → review → confirm → analytics → export."""

from __future__ import annotations

LUCEVERDE_FORM = {
    "provider_name": "LUCEVERDE ENERGIA S.P.A.",
    "account_number": "40219376",
    "pod_identifier": "IT001E12345678",
    "issue_date": "2026-09-05",
    "billing_period_start": "2026-08-01",
    "billing_period_end": "2026-08-31",
    "tariff_type": "Trifaria F1/F2/F3",
    "currency": "EUR",
    "total_amount": "91,88",
    "total_kwh": "347",
    "energy_charges": "50,17",
    "fixed_charges": "11,84",
    "taxes_and_fees": "29,87",
    "previous_reading": "12450",
    "current_reading": "12797",
    "reading_start_date": "2026-08-01",
    "reading_end_date": "2026-08-31",
    "band_label": ["F1", "F2", "F3"],
    "band_kwh": ["132", "114", "101"],
    "band_amount": ["19,93", "16,30", "13,94"],
    "notes": "test import",
}


class TestPages:
    def test_dashboard_empty(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert b"Understand your energy" in r.data

    def test_dashboard_with_demo_data(self, client):
        client.post("/settings/demo")
        r = client.get("/")
        assert r.status_code == 200
        assert b"Consumption" in r.data
        assert b"trend" in r.data.lower()

    def test_analytics_page(self, client):
        client.post("/settings/demo")
        r = client.get("/analytics")
        assert r.status_code == 200
        assert b"Effective" in r.data
        assert b"Year over year" in r.data

    def test_compare_page_defaults(self, client):
        client.post("/settings/demo")
        r = client.get("/compare")
        assert r.status_code == 200
        assert b"Period A" in r.data

    def test_compare_specific(self, client):
        client.post("/settings/demo")
        r = client.get("/compare?kind_a=month&value_a=2026-01&kind_b=month&value_b=2026-08")
        assert r.status_code == 200
        assert "Δ".encode() in r.data or b"Delta" in r.data

    def test_compare_seasons(self, client):
        client.post("/settings/demo")
        r = client.get("/compare?kind_a=season&value_a=winter&kind_b=season&value_b=summer")
        assert r.status_code == 200


class TestManualEntry:
    def test_create_and_detail(self, client):
        r = client.post("/bills/new", data=LUCEVERDE_FORM, follow_redirects=False)
        assert r.status_code == 302
        detail = client.get(r.headers["Location"])
        assert detail.status_code == 200
        assert "91,88".encode("utf-8") in detail.data
        assert b"Extraction audit" not in detail.data  # manual bill: no parse logs

    def test_validation_errors(self, client):
        bad = dict(LUCEVERDE_FORM, total_amount="abc", billing_period_start="")
        r = client.post("/bills/new", data=bad)
        assert r.status_code == 422
        assert b"required" in r.data or b"Cannot read" in r.data

    def test_edit_and_delete(self, client):
        r = client.post("/bills/new", data=LUCEVERDE_FORM)
        bill_id = r.headers["Location"].rstrip("/").split("/")[-1]
        updated = dict(LUCEVERDE_FORM, total_kwh="400", total_amount="99,90")
        r = client.post(f"/bills/{bill_id}/edit", data=updated)
        assert r.status_code == 302
        detail = client.get(f"/bills/{bill_id}")
        assert "99,90".encode() in detail.data
        r = client.post(f"/bills/{bill_id}/delete")
        assert r.status_code == 302
        assert client.get(f"/bills/{bill_id}").status_code == 404


class TestImportFlow:
    def _upload(self, client, pdf_bytes, name):
        import io

        return client.post(
            "/import/upload",
            data={"file": (io.BytesIO(pdf_bytes), name)},
            content_type="multipart/form-data",
        )

    def test_upload_review_confirm(self, client, pdf_bytes):
        raw = pdf_bytes["wattly_bill_luceverde_2026-08.pdf"]
        r = self._upload(client, raw, "bill.pdf")
        assert r.status_code == 200 and r.json["ok"]
        doc_id = r.json["doc_id"]

        # duplicate detection
        r2 = self._upload(client, raw, "bill-again.pdf")
        assert r2.json["duplicate"] is True

        review = client.get(f"/import/review/{doc_id}")
        assert review.status_code == 200
        assert b"Review extracted data" in review.data
        assert "91,88".encode() in review.data  # prefilled from extraction

        r = client.post(f"/import/review/{doc_id}", data=LUCEVERDE_FORM)
        assert r.status_code == 302
        detail = client.get(r.headers["Location"])
        assert detail.status_code == 200
        assert b"time bands" in detail.data.lower() or b"Time bands" in detail.data
        assert b"Extraction audit" in detail.data

    def test_upload_rejects_non_pdf(self, client):
        import io

        r = client.post(
            "/import/upload",
            data={"file": (io.BytesIO(b"hello"), "notes.txt")},
            content_type="multipart/form-data",
        )
        assert r.status_code == 400

    def test_reparse_updates_bill(self, client, pdf_bytes):
        raw = pdf_bytes["wattly_bill_luceverde_2026-08.pdf"]
        doc_id = self._upload(client, raw, "bill.pdf").json["doc_id"]
        r = client.post(f"/import/review/{doc_id}", data=LUCEVERDE_FORM)
        bill_id = r.headers["Location"].rstrip("/").split("/")[-1]

        r = client.post(f"/bills/{bill_id}/reparse")
        assert r.status_code == 302
        assert f"/import/review/{doc_id}" in r.headers["Location"]

        # confirm the re-parse (same values) → back to the same bill, no new bill
        r = client.post(f"/import/review/{doc_id}", data=dict(LUCEVERDE_FORM, bill_id=bill_id))
        assert r.status_code == 302
        assert r.headers["Location"].rstrip("/").endswith(bill_id)


class TestHistoryFilters:
    def test_filter_by_provider(self, client):
        client.post("/settings/demo")
        r = client.get("/bills?provider=luceverde")
        assert r.status_code == 200
        assert b"LuceVerde" in r.data
        assert b"Elettra" not in r.data

    def test_filter_by_year(self, client):
        client.post("/settings/demo")
        r = client.get("/bills?year=2026")
        assert r.status_code == 200


class TestExport:
    def test_bills_csv(self, client):
        client.post("/settings/demo")
        r = client.get("/export/download?what=bills&fmt=csv")
        assert r.status_code == 200
        assert "text/csv" in r.content_type
        assert r.data.startswith(b"ID,Provider")

    def test_monthly_csv(self, client):
        client.post("/settings/demo")
        r = client.get("/export/download?what=monthly&fmt=csv")
        assert r.status_code == 200
        assert b"Rolling avg" in r.data

    def test_zero_kwh_exports_blank_unit_cost(self, client):
        import csv
        import io

        from openpyxl import load_workbook

        data = dict(LUCEVERDE_FORM, total_kwh="0", band_label=[], band_kwh=[], band_amount=[])
        assert client.post("/bills/new", data=data).status_code == 302

        response = client.get("/export/download?what=monthly&fmt=csv")
        assert response.status_code == 200
        row = list(csv.reader(io.StringIO(response.data.decode())))[1]
        assert row[4] == ""

        response = client.get("/export/download?what=bills&fmt=xlsx")
        assert response.status_code == 200
        sheet = load_workbook(io.BytesIO(response.data))["Monthly"]
        assert sheet.cell(2, 5).value is None

    def test_comparison_csv_uses_last_compare(self, client):
        client.post("/settings/demo")
        r = client.get("/export/download?what=comparison&fmt=csv")
        assert r.status_code == 302  # no comparison yet → redirect with flash
        client.get("/compare")
        r = client.get("/export/download?what=comparison&fmt=csv")
        assert r.status_code == 200
        assert b"Delta" in r.data

    def test_xlsx_workbook(self, client):
        client.post("/settings/demo")
        r = client.get("/export/download?what=bills&fmt=xlsx")
        assert r.status_code == 200
        assert r.data[:2] == b"PK"  # zip magic of a real xlsx


class TestSettings:
    def test_update_settings(self, client):
        r = client.post("/settings", data={
            "currency": "USD", "locale": "en", "theme": "dark", "ocr_enabled": "1",
        })
        assert r.status_code == 302
        r = client.get("/settings")
        assert b"USD" in r.data

    def test_theme_endpoint(self, client):
        r = client.post("/settings/theme", data={"theme": "dark"})
        assert r.json["ok"] is True


class TestI18n:
    def test_catalogs_complete(self):
        from wattly.web.i18n import missing_keys

        assert missing_keys("it") == []

    def test_italian_switch(self, client):
        client.post("/settings", data={
            "language": "it", "currency": "EUR", "locale": "it", "theme": "auto",
        })
        r = client.get("/")
        assert "Cruscotto".encode("utf-8") in r.data
        assert "Fasce orarie".encode("utf-8") in r.data or "Analitiche".encode("utf-8") in r.data

    def test_back_to_english(self, client):
        client.post("/settings", data={
            "language": "it", "currency": "EUR", "locale": "it", "theme": "auto",
        })
        client.post("/settings", data={
            "language": "en", "currency": "EUR", "locale": "it", "theme": "auto",
        })
        r = client.get("/")
        assert b"Dashboard" in r.data

    def test_env_override(self, client):
        # conftest forces WATTLY_LANGUAGE=en: pages render in English
        # even though the host OS locale is Italian.
        r = client.get("/")
        assert b"local-first" in r.data


class TestAutoImport:
    def _upload(self, client, pdf_bytes, name):
        import io

        return client.post(
            "/import/upload",
            data={"file": (io.BytesIO(pdf_bytes), name)},
            content_type="multipart/form-data",
        )

    def test_bulk_import_two_bills(self, client, pdf_bytes):
        self._upload(client, pdf_bytes["wattly_bill_enel.pdf"], "enel.pdf")
        self._upload(client, pdf_bytes["wattly_bill_octopus.pdf"], "octopus.pdf")
        r = client.post("/import/auto")
        assert r.status_code == 200 and r.json["ok"]
        assert len(r.json["imported"]) == 2
        assert r.json["review"] == []
        assert r.json["duplicates"] == []
        assert r.json["pending"] == 0
        # bills are really in the archive
        hist = client.get("/bills")
        assert b"Octopus Energy" in hist.data
        assert b"Enel Energia" in hist.data

    def test_bulk_import_leaves_hard_ones_for_review(self, client, pdf_bytes):
        self._upload(client, pdf_bytes["wattly_bill_enel.pdf"], "enel.pdf")
        self._upload(client, pdf_bytes["wattly_bill_luceverde_2026-08_scanned.pdf"], "scan.pdf")
        r = client.post("/import/auto")
        assert len(r.json["imported"]) == 1
        assert len(r.json["review"]) == 1
        assert r.json["review"][0]["filename"] == "scan.pdf"

    def test_bulk_import_flags_duplicates(self, client, pdf_bytes):
        # an existing bill with the same provider+period blocks auto-import
        client.post("/bills/new", data={
            "provider_name": "Enel Energia - Mercato libero dell'energia",
            "billing_period_start": "2026-05-01",
            "billing_period_end": "2026-06-30",
            "issue_date": "2026-07-10",
            "total_amount": "141,05",
            "total_kwh": "236",
            "currency": "EUR",
        })
        self._upload(client, pdf_bytes["wattly_bill_enel.pdf"], "enel.pdf")
        r = client.post("/import/auto")
        assert len(r.json["duplicates"]) == 1
        assert len(r.json["imported"]) == 0
        # the pending doc remains for manual review
        assert r.json["pending"] == 1

    def test_import_page_shows_pending_count(self, client, pdf_bytes):
        import io

        client.post("/import/upload",
                    data={"file": (io.BytesIO(pdf_bytes["wattly_bill_enel.pdf"]), "enel.pdf")},
                    content_type="multipart/form-data")
        r = client.get("/import")
        assert b"auto-import-btn" in r.data
        assert b'"pending": 1' in r.data or b"data-pending=\"1\"" in r.data


class TestWebRegressions:
    def _upload(self, client, pdf_bytes):
        import io

        return client.post(
            "/import/upload",
            data={"file": (io.BytesIO(pdf_bytes), "bill.pdf")},
            content_type="multipart/form-data",
        )

    def test_double_review_confirm_is_idempotent(self, client, db_session, pdf_bytes):
        from wattly.database.repositories import BillRepository

        raw = pdf_bytes["wattly_bill_luceverde_2026-08.pdf"]
        doc_id = self._upload(client, raw).json["doc_id"]
        first = client.post(f"/import/review/{doc_id}", data=LUCEVERDE_FORM)
        second = client.post(f"/import/review/{doc_id}", data=LUCEVERDE_FORM)

        assert first.status_code == second.status_code == 302
        assert second.headers["Location"] == first.headers["Location"]
        assert len(BillRepository(db_session).by_document(doc_id)) == 1

    def test_missing_review_document_returns_404(self, client):
        assert client.get("/import/review/999999").status_code == 404
        assert client.post("/import/review/999999", data=LUCEVERDE_FORM).status_code == 404

    def test_ocr_config_default_and_db_override(self, app):
        from wattly.web.utils import load_settings, ocr_enabled, save_settings

        with app.test_request_context():
            assert app.extensions["wattly_config"].ocr_enabled is False
            assert load_settings()["ocr_enabled"] == "0"
            assert ocr_enabled() is False
            save_settings({"ocr_enabled": "1"})
            assert ocr_enabled() is True
            app.extensions["wattly_config"].ocr_enabled = True
            save_settings({"ocr_enabled": "0"})
            assert ocr_enabled() is False

    def test_invalid_band_amount_returns_422(self, client, db_session):
        from wattly.database.repositories import BillRepository

        data = dict(LUCEVERDE_FORM, band_label=["F1"], band_kwh=["10"],
                    band_amount=["not-a-number"])
        response = client.post("/bills/new", data=data)
        assert response.status_code == 422
        assert b"Cannot read amount" in response.data
        assert BillRepository(db_session).count() == 0

    def test_jpy_stays_selected_in_bill_and_review_forms(self, client, pdf_bytes):
        data = dict(LUCEVERDE_FORM, currency="JPY", total_amount="invalid")
        response = client.post("/bills/new", data=data)
        assert response.status_code == 422
        assert b'<option value="JPY" selected>' in response.data

        raw = pdf_bytes["wattly_bill_luceverde_2026-08.pdf"]
        doc_id = self._upload(client, raw).json["doc_id"]
        response = client.post(f"/import/review/{doc_id}", data=data)
        assert response.status_code == 422
        assert b'<option value="JPY" selected>' in response.data

    def test_compare_uses_sorted_union_of_band_labels(self, client):
        import json
        import re

        first = dict(
            LUCEVERDE_FORM,
            provider_name="Bands A",
            billing_period_start="2026-01-01",
            billing_period_end="2026-01-31",
            band_label=["F2"], band_kwh=["20"], band_amount=["10"],
        )
        second = dict(
            LUCEVERDE_FORM,
            provider_name="Bands B",
            billing_period_start="2026-02-01",
            billing_period_end="2026-02-28",
            band_label=["F3", "F1"], band_kwh=["30", "10"],
            band_amount=["15", "5"],
        )
        client.post("/bills/new", data=first)
        client.post("/bills/new", data=second)
        response = client.get(
            "/compare?kind_a=month&value_a=2026-01&kind_b=month&value_b=2026-02"
        )
        match = re.search(
            rb"bandLabels: (\[.*?\]),\s*bandA: (\[.*?\]),\s*bandB: (\[.*?\])",
            response.data,
            re.S,
        )
        assert match is not None
        assert json.loads(match.group(1)) == ["F1", "F2", "F3"]
        assert json.loads(match.group(2)) == [0, 20.0, 0]
        assert json.loads(match.group(3)) == [10.0, 0, 30.0]

    def test_server_theme_synchronizes_local_storage(self, client):
        client.post("/settings/theme", data={"theme": "auto"})
        response = client.get("/settings")
        assert b'localStorage.removeItem("wattly-theme")' in response.data
        assert b"if (!saved)" not in response.data
        script = client.get("/static/js/app.js")
        assert b'localStorage.removeItem("wattly-theme")' in script.data

    def test_month_filter_without_year(self, client):
        august = dict(LUCEVERDE_FORM, provider_name="August Only")
        july = dict(
            LUCEVERDE_FORM,
            provider_name="July Only",
            billing_period_start="2026-07-01",
            billing_period_end="2026-07-31",
        )
        client.post("/bills/new", data=august)
        client.post("/bills/new", data=july)
        response = client.get("/bills?month=8")
        assert b"August Only" in response.data
        assert b"July Only" not in response.data

    def test_kwh_filters_use_locale_decimal_comma(self, client):
        low = dict(LUCEVERDE_FORM, provider_name="Low kWh", total_kwh="100")
        high = dict(LUCEVERDE_FORM, provider_name="High kWh", total_kwh="200")
        client.post("/bills/new", data=low)
        client.post("/bills/new", data=high)

        response = client.get("/bills?min_kwh=150,5")
        assert b"Low kWh" not in response.data
        assert b"High kWh" in response.data
        response = client.get("/bills?max_kwh=150,5")
        assert b"Low kWh" in response.data
        assert b"High kWh" not in response.data

    def test_upload_too_large_returns_direct_json_413(self, app, client, pdf_bytes):
        app.config["MAX_CONTENT_LENGTH"] = 1
        response = self._upload(client, pdf_bytes["wattly_bill_luceverde_2026-08.pdf"])
        assert response.status_code == 413
        assert response.is_json
        assert response.json["ok"] is False
        assert response.json["error"]

    def test_locale_options_use_existing_translations(self, client):
        response = client.get("/settings")
        assert "⟦".encode() not in response.data
        assert b"Italian format (1.234,56)" in response.data
        assert b"International (1,234.56)" in response.data

    def test_workbook_sums_duplicate_band_rows(self, client):
        import io

        from openpyxl import load_workbook

        data = dict(
            LUCEVERDE_FORM,
            band_label=["F1", "F1"], band_kwh=["1,5", "2,5"],
            band_amount=["1,00", "2,00"],
        )
        assert client.post("/bills/new", data=data).status_code == 302
        response = client.get("/export/download?what=bills&fmt=xlsx")
        sheet = load_workbook(io.BytesIO(response.data))["Bills"]
        headers = [cell.value for cell in sheet[1]]
        assert sheet.cell(2, headers.index("F1 kWh") + 1).value == 4.0

    def test_upload_javascript_shares_pending_state_and_handles_http_errors(self, client):
        source = client.get("/static/js/app.js").data.decode()
        assert source.index("function bumpPending") < source.index("function initDropzone")
        assert "if (!data.duplicate)" in source
        assert 'data = { ok: false, error: _("js.upload_failed") };' in source
        assert "window.bumpPending" not in source
