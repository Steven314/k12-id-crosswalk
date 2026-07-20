import json
import os
import time
from typing import Any, List, Tuple

import polars as pl
import requests
from playwright.sync_api import sync_playwright

from utils.duckdb import DuckDB

# The K-12 school CEEB codes are six digits. There is no publicly available
# nationwide index of these -- this pulls from the College Board's own K-12
# code search tool.
#
# The tool's UI calls a JSON API
# (organization.cds-prod.collegeboard.org/pine/aisearch) directly with a static
# `x-api-key` header -- no session cookies, no WAF challenge. That key is baked
# into the front-end (it's already present on the very first request the page
# fires, before any user interaction, and is identical across cold browser
# sessions), not derived per-request from client characteristics. So rather
# than driving the search UI with Selenium for all ~57 states/territories, a
# single headless Playwright page load captures the key (and the dropdown's
# state list) once, and the rest of the fetching happens over plain HTTP.


class CEEBHighSchool:
    def __init__(
        self, duck: DuckDB, timeout_limit: int = 20, page_size: int = 250
    ):
        # initial URL of the page
        self.url = (
            "https://satsuite.collegeboard.org/"
            "k12-educators/"
            "tools-resources/"
            "k12-school-code-search"
        )

        self.select_selector = "select[id^='apricot_select__r_4']"
        self.submit_selector = ".cb-btn-primary"
        self.results_selector = "ul.cb-text-list.cb-text-list-feature"

        self.timeout_limit = timeout_limit
        self.timeout_ms = timeout_limit * 1000

        self.page_size = page_size

        self.storage_path = os.path.join("collect", "ceeb_utils", "raw")

        self.table_name = "school"

        self.duck = duck

    def __enter__(self):
        self.capture_session()

        return self

    def __exit__(self, exc_type, exc_value, traceback):  # type: ignore
        pass

    def capture_session(self):
        """Drive the search UI once, headless, to capture the `aisearch`
        endpoint's URL, `x-api-key`, and the dropdown's state list -- then
        the rest of the fetching happens over plain HTTP.
        """

        captured: List[Any] = []

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()

            page.goto(self.url, wait_until="load")

            # dismiss the cookies popup, if present, and reload manually to
            # avoid the weird refresh issue when rejecting cookies.
            try:
                page.click(
                    "#onetrust-reject-all-handler", timeout=self.timeout_ms
                )
                page.goto(self.url, wait_until="load")
            except Exception:
                pass

            page.wait_for_selector(
                self.select_selector, timeout=self.timeout_ms
            )

            self.states: List[Tuple[str, str]] = [
                (value, text)
                for value, text in page.eval_on_selector_all(
                    f"{self.select_selector} option",
                    "els => els.map(e => [e.value, e.textContent.trim()])",
                )
                if value
            ]

            page.on(
                "request",
                lambda r: (
                    captured.append(r) if "pine/aisearch" in r.url else None
                ),
            )

            page.select_option(self.select_selector, index=1)
            page.click(self.submit_selector)

            page.wait_for_selector(
                self.results_selector, timeout=self.timeout_ms
            )

            browser.close()

        if not captured:
            raise RuntimeError(
                "Could not capture an aisearch request from the browser session."
            )

        request = captured[0]
        api_key = request.headers.get("x-api-key")

        if not api_key:
            raise RuntimeError(
                "Captured aisearch request had no x-api-key header."
            )

        self.aisearch_url = request.url.split("?")[0]
        self.headers = {
            "x-api-key": api_key,
            "user-agent": request.headers.get("user-agent", ""),
            "referer": request.headers.get("referer", self.url),
        }

    def fetch_state(self, state_abbr: str) -> List[dict[str, Any]]:
        """Page through every K12 result for a state/territory."""

        responses: List[dict[str, Any]] = []
        offset = 0
        total = None

        while total is None or offset < total:
            params = {
                "aidomain": "K12",
                "aistatus": 2,
                "from": offset,
                "size": self.page_size,
                "sort": "org_id",
                "iso": "US",
                "state": state_abbr,
            }

            response = requests.get(
                self.aisearch_url,
                headers=self.headers,
                params=params,
                timeout=self.timeout_limit,
            )
            response.raise_for_status()

            data = response.json()
            responses.append(data)

            total = data["hits"]["total"]
            offset += self.page_size

        return responses

    def pull_json(self, state_abbr: str, state_name: str):
        self.file_path = os.path.join(self.storage_path, state_name + ".json")

        if os.path.exists(self.file_path):
            return

        responses = self.fetch_state(state_abbr)

        if not os.path.exists(self.storage_path):
            os.makedirs(self.storage_path)

        with open(self.file_path, "w") as f:
            json.dump(responses, f, indent=2)

    def process(self):
        for state_abbr, state_name in self.states:
            print(f"fetching {state_name} ({state_abbr})")

            self.pull_json(state_abbr, state_name)

            # wait a bit to be polite
            time.sleep(0.25)

    def collect_data(self) -> pl.DataFrame:
        # convert build the table from JSON with DuckDB
        sql = (
            "with unnested as ("
            "  select "
            "    var: unnest(hits.hits)._source, "
            "    state: parse_filename(filename, true) "
            f"  from '{self.storage_path.replace('\\', '/')}/*.json'"
            "), "
            "pieces as ("
            "  select "
            "    ceeb: var.ais[1].ai_code,"
            "    nces: lpad(var.org_nces_sch_id, 12, '0'),"
            "    ipeds: var.org_ipeds_id,"
            "    full_name: var.org_full_name,"
            "    name: var.di_name,"
            "    short_name: var.org_short_name,"
            "    abbreviated_name: var.org_abbrev_name,"
            "    address: var.org_street_addr1,"
            "    city: var.org_city,"
            "    state,"
            "    state_abbr: var.org_state_cd,"
            "    country: var.org_country_iso_cd,"
            "    zip: var.org_zip5,"
            "    latitude: var.org_geo.lat,"
            "    longitude: var.org_geo.lon,"
            "    updated: make_timestamp(var.last_update_dt::BIGINT * 1000),"
            "    org_type_cd: var.org_type_cd"
            "  from unnested"
            ") "
            # org_type_cd 4/6/7 are non-school administrative entities
            # (school districts, county education offices, testing centers)
            # rather than K-12 schools -- excluding them avoids spurious
            # matches like a district record exact-matching an NCES row.
            # org_type_cd 2 is colleges. org_type_cd 9 is left in: it's a
            # mixed bag that also contains legitimate private/religious
            # schools.
            "select * exclude (org_type_cd) "
            "from pieces "
            "where org_type_cd not in ('2', '4', '6', '7')"
        )

        self.data = self.duck.sql(sql).pl()

        return self.data

    def append_to_duckdb(self):
        data = self.data  # type: ignore # noqa: F841
        sql = "SELECT * FROM data"

        # Because of a scope issue, the DuckDB wrapper must be bypassed.
        self.duck.duck.execute(
            f"create or replace table {self.table_name} as ({sql})"
        )
