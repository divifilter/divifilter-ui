import json
import os
import tempfile
import unittest
from unittest.mock import patch
from dividend_stocks_filterer.configure import read_configurations


class TestReadConfigurations(unittest.TestCase):

    def test_read_configurations(self):
        # Test reading all configurations with default values
        config = read_configurations()
        self.assertEqual(config["db_user"], "root")

    def test_read_configurations_missing_key(self):
        # Test missing configuration key
        config = read_configurations(config_folder="tests/test_configs/missing_key")
        with self.assertRaises(KeyError):
            config["non_existent_key"]

    def test_read_configurations_default_values(self):
        # Test reading configurations with default values and some overridden values
        config = read_configurations(config_folder="tests/test_configs/default_values")
        self.assertEqual(config["db_port"], 3306)
        self.assertEqual(config["db_user"], "root")
        self.assertEqual(config["db_schema"], "defaultdb")

    def test_read_configurations_env_var_override(self):
        original = os.environ.get("DB_HOST")
        try:
            os.environ["DB_HOST"] = "env-host.example.com"
            config = read_configurations(config_folder="tests/test_configs/missing_key")
            self.assertEqual(config["db_host"], "env-host.example.com")
        finally:
            if original is None:
                del os.environ["DB_HOST"]
            else:
                os.environ["DB_HOST"] = original

    def test_read_configurations_db_pass_env_var_override(self):
        original = os.environ.get("DB_PASS")
        try:
            os.environ["DB_PASS"] = "secret123"
            config = read_configurations(config_folder="tests/test_configs/missing_key")
            self.assertEqual(config["db_pass"], "secret123")
        finally:
            if original is None:
                del os.environ["DB_PASS"]
            else:
                os.environ["DB_PASS"] = original

    def test_ga_measurement_id_defaults_to_empty(self):
        config = read_configurations()
        self.assertFalse(config["ga_measurement_id"])

    def test_ga_measurement_id_env_var_override(self):
        original = os.environ.get("GA_MEASUREMENT_ID")
        try:
            os.environ["GA_MEASUREMENT_ID"] = "G-TESTID123"
            config = read_configurations(config_folder="tests/test_configs/missing_key")
            self.assertEqual(config["ga_measurement_id"], "G-TESTID123")
        finally:
            if original is None:
                del os.environ["GA_MEASUREMENT_ID"]
            else:
                os.environ["GA_MEASUREMENT_ID"] = original

    def test_config_file_overrides_defaults(self):
        with tempfile.TemporaryDirectory() as config_folder:
            with open(os.path.join(config_folder, "config.json"), "w") as f:
                json.dump({"db_host": "file-host", "db_port": 3307, "db_user": "file-user"}, f)
            config = read_configurations(config_folder=config_folder)
            self.assertEqual(config["db_host"], "file-host")
            self.assertEqual(config["db_port"], 3307)
            self.assertEqual(config["db_user"], "file-user")
            self.assertEqual(config["db_schema"], "defaultdb")

            # environment variables win over the file
            with patch.dict(os.environ, {"DB_HOST": "env-host"}):
                self.assertEqual(read_configurations(config_folder=config_folder)["db_host"], "env-host")
