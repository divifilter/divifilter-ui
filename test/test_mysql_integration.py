"""
Runs the real SQL against a real MySQL, which the mocked tests can't check. The CI sets TEST_MYSQL_HOST to a throwaway
server. The tables these tests use are dropped, so never point it at a database you want to keep.
"""
import os
import unittest

import pymysql

from dividend_stocks_filterer.db_functions import MysqlConnection
from dividend_stocks_filterer.helper_functions import radar_dict_to_table

TEST_MYSQL_HOST = os.getenv("TEST_MYSQL_HOST")
SCHEMA = "divifilter_test"

FLOAT_COLUMNS = (
    "Price", "Div Yield", "5Y Avg Yield", "DGR 1Y", "DGR 3Y", "DGR 5Y", "DGR 10Y", "Chowder Number", "FV %",
    "Revenue 1Y", "NPM", "CF/Share", "ROE", "P/E", "P/BV", "Debt/Capital", "Payout Ratio",
)
# A stock which every filter in FILTERS accepts, each value being exactly at the edge of what is accepted
STOCK = {
    "Symbol": "BASE", "Sector": "Energy", "Industry": "Oil", "No Years": 10, "Price": 50.0, "Div Yield": 4.0,
    "5Y Avg Yield": 4.0, "DGR 1Y": 5.0, "DGR 3Y": 5.0, "DGR 5Y": 5.0, "DGR 10Y": 5.0, "Chowder Number": 8.0,
    "FV %": -2.0, "Revenue 1Y": 3.0, "NPM": 6.0, "CF/Share": 7.0, "ROE": 9.0, "P/E": 15.0, "P/BV": 2.0,
    "Debt/Capital": 0.5, "Payout Ratio": 60.0,
}
FILTERS = {
    "min_streak_years": 10, "yield_range_min": 4.0, "yield_range_max": 6.0, "min_dgr": 5.0, "chowder_number": 8,
    "price_range_min": 50.0, "price_range_max": 100.0, "fair_value": -2, "min_revenue": 3.0, "min_npm": 6.0,
    "min_cf_per_share": 7.0, "min_roe": 9.0, "pe_range_min": 15.0, "pe_range_max": 20.0,
    "max_price_per_book_value": 2.0, "max_debt_per_capital_value": 0.5, "max_payout_ratio": 60.0,
    "excluded_symbols": [], "excluded_sectors": [], "excluded_industries": [],
}


@unittest.skipUnless(TEST_MYSQL_HOST, "TEST_MYSQL_HOST is not set")
class TestMysqlIntegration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server = pymysql.connect(host=TEST_MYSQL_HOST, user="root", password="", autocommit=True)
        cls.addClassCleanup(cls.server.close)
        cls._execute("CREATE DATABASE IF NOT EXISTS " + SCHEMA)
        cls.server.select_db(SCHEMA)

    @classmethod
    def _execute(cls, query, params=None):
        with cls.server.cursor() as cursor:
            cursor.execute(query, params)

    def setUp(self):
        self._execute("DROP TABLE IF EXISTS dividend_data_table, dividend_update_times")
        self._execute(
            "CREATE TABLE dividend_data_table (`Symbol` VARCHAR(32) PRIMARY KEY, `Sector` VARCHAR(255), "
            "`Industry` VARCHAR(255), `No Years` INT, " + ", ".join(f"`{name}` DOUBLE" for name in FLOAT_COLUMNS) + ")"
        )
        self._execute("CREATE TABLE dividend_update_times (name VARCHAR(32) PRIMARY KEY, last_update_time VARCHAR(32))")
        self.db = MysqlConnection(db_host=TEST_MYSQL_HOST, db_port=3306, db_user="root", db_password="",
                                  db_schema=SCHEMA)
        self.addCleanup(self.db._pool.close)
        self.addCleanup(self.db._dict_pool.close)

    def _add_stock(self, symbol, **changes):
        stock = {**STOCK, "Symbol": symbol, **changes}
        columns = ", ".join("`" + name.replace("%", "%%") + "`" for name in stock)
        self._execute(f"INSERT INTO dividend_data_table ({columns}) VALUES ({', '.join(['%s'] * len(stock))})",
                      list(stock.values()))

    def _filter(self, **changes):
        return set(self.db.run_filter_query(**{**FILTERS, **changes}))

    def test_filter_limits_are_inclusive(self):
        self._add_stock("BASE")
        self._add_stock("MAX", **{"Div Yield": 6.0, "5Y Avg Yield": 6.0, "Price": 100.0, "P/E": 20.0})
        self.assertEqual(self._filter(), {"BASE", "MAX"})

    def test_every_column_is_filtered(self):
        # each stock is just outside the limit of one single filter
        outside = {
            "No Years": 9, "Div Yield": 3.9, "5Y Avg Yield": 6.1, "DGR 1Y": 4.9, "DGR 3Y": 4.9, "DGR 5Y": 4.9,
            "DGR 10Y": 4.9, "Chowder Number": 7.9, "Price": 100.1, "FV %": -1.9, "Revenue 1Y": 2.9, "NPM": 5.9,
            "CF/Share": 6.9, "ROE": 8.9, "P/E": 20.1, "P/BV": 2.1, "Debt/Capital": 0.6, "Payout Ratio": 60.1,
        }
        self.assertEqual(set(outside), {"No Years", *FLOAT_COLUMNS})
        self._add_stock("BASE")
        for number, (column, value) in enumerate(outside.items()):
            with self.subTest(column=column):
                self._add_stock(f"OUT{number}", **{column: value})
                self.assertEqual(self._filter(), {"BASE"})

    def test_stocks_with_unknown_values_are_kept(self):
        self._add_stock("UNKNOWN", **{name: None for name in ("No Years", *FLOAT_COLUMNS)})
        self.assertEqual(self._filter(), {"UNKNOWN"})

    def test_exclusions(self):
        self._add_stock("BASE")
        self._add_stock("TECH", Sector="Technology", Industry="Software")
        self._add_stock("BANK", Sector="Financials", Industry="Banking")
        self.assertEqual(self._filter(excluded_symbols=["BASE", "TECH"]), {"BANK"})
        self.assertEqual(self._filter(excluded_sectors=["Technology"]), {"BASE", "BANK"})
        self.assertEqual(self._filter(excluded_industries=["Banking"]), {"BASE", "TECH"})
        self.assertEqual(self._filter(excluded_symbols=["BASE"], excluded_sectors=["Technology"],
                                      excluded_industries=["Banking"]), set())

    def test_exclusions_keep_stocks_with_unknown_values(self):
        self._add_stock("BASE")
        self._add_stock("NOSECTOR", Sector=None)
        self._add_stock("NOINDUSTRY", Industry=None)
        self.assertEqual(self._filter(excluded_sectors=["Energy"]), {"NOSECTOR"})
        self.assertEqual(self._filter(excluded_industries=["Oil"]), {"NOINDUSTRY"})
        # an unknown value in one column doesn't protect the stock from the other exclusions
        self.assertEqual(self._filter(excluded_sectors=["Energy"], excluded_industries=["Oil"]), set())
        self.assertEqual(self._filter(excluded_symbols=["NOSECTOR"], excluded_sectors=["Energy"]), set())

    def test_exclusion_value_can_not_inject_sql(self):
        self._add_stock("BASE")
        self.assertEqual(self._filter(excluded_symbols=["x') OR 1=1; DROP TABLE dividend_data_table; -- 100%"]),
                         {"BASE"})
        self.assertEqual(self._filter(), {"BASE"})

    def test_result_converts_to_a_table(self):
        self._add_stock("BASE")
        table = radar_dict_to_table(self.db.run_filter_query(**FILTERS))
        self.assertEqual(list(table.index), ["BASE"])
        self.assertEqual(table.loc["BASE", "FV %"], -2.0)

    def test_min_max_values_belong_to_their_columns(self):
        # every column gets its own pair of values, so that a query and key list in different order is noticed
        low = {name: float(number) for number, name in enumerate(FLOAT_COLUMNS)}
        high = {name: value + 100 for name, value in low.items()}
        self._add_stock("LOW", **low)
        self._add_stock("HIGH", **high)
        self._add_stock("NOYIELD", **{**{name: 9999.0 for name in FLOAT_COLUMNS}, "Div Yield": None})
        expected = {
            "yield_max_raw": high["Div Yield"], "5y_yield_max": high["5Y Avg Yield"],
            "chowder_max_raw": high["Chowder Number"], "price_max_raw": high["Price"],
            "fv_min_raw": low["FV %"], "fv_max_raw": high["FV %"],
            "pe_min_raw": low["P/E"], "pe_max_raw": high["P/E"],
            "debt_max_raw": high["Debt/Capital"], "payout_ratio_max_raw": high["Payout Ratio"],
        }
        for key, column in (("dgr1y", "DGR 1Y"), ("dgr3y", "DGR 3Y"), ("dgr5y", "DGR 5Y"), ("dgr10y", "DGR 10Y"),
                            ("revenue", "Revenue 1Y"), ("npm", "NPM"), ("cf", "CF/Share"), ("roe", "ROE"),
                            ("pbv", "P/BV")):
            expected[key + "_min"] = low[column]
            expected[key + "_max"] = high[column]
        self.assertEqual(self.db.min_max_all_values(), expected)

    def test_listed_values_are_distinct(self):
        self._add_stock("BASE")
        self._add_stock("SECOND")
        self.assertEqual(sorted(self.db.list_values_of_key_in_db("Symbol")), ["BASE", "SECOND"])
        self.assertEqual(self.db.list_values_of_key_in_db("Sector"), ["Energy"])
        self.assertEqual(self.db.list_values_of_key_in_db("Industry"), ["Oil"])

    def test_unknown_values_are_not_listed(self):
        self._add_stock("BASE")
        self._add_stock("UNKNOWN", Sector=None, Industry=None)
        self.assertEqual(self.db.list_values_of_key_in_db("Sector"), ["Energy"])
        self.assertEqual(self.db.list_values_of_key_in_db("Industry"), ["Oil"])

    def test_update_dates(self):
        self.assertEqual(self.db.check_db_update_dates(), {})
        self._execute("INSERT INTO dividend_update_times VALUES ('radar_file', '2026-01-01 00:00:00')")
        self.assertEqual(self.db.check_db_update_dates(), {"radar_file": "2026-01-01 00:00:00"})

    def test_failed_query_does_not_exhaust_the_pool(self):
        # the pool blocks once all of its 3 connections are taken
        for _ in range(4):
            with self.assertRaises(pymysql.err.ProgrammingError):
                self.db.run_sql_query("SELECT * FROM missing_table")
        self.assertEqual(self.db.run_sql_query("SELECT 1"), ((1,),))
