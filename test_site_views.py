#!/usr/bin/env python3
"""site_views.py: statement format and credentials (BaRe#15). Run: ./test_site_views.py"""
import json
import os
import shutil
import tempfile
import unittest

import site_views


class DdlLines(unittest.TestCase):
    def test_format_matches_what_handleRestore_reapplies(self):
        lines = site_views.ddl_lines([("vSales", "select `a` from `t`")])
        self.assertEqual(lines, ["DROP TABLE IF EXISTS `vSales`; CREATE OR REPLACE VIEW `vSales` AS select `a` from `t`; "])

    def test_braces_in_a_definition_survive(self):
        self.assertIn("'{x}'", site_views.ddl_lines([("v", "select '{x}'")])[0])

    def test_no_views_no_lines(self):
        self.assertEqual(site_views.ddl_lines([]), [])


class Credentials(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.site = os.path.join(self.tmp, "site.test")
        os.makedirs(self.site)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, path, data):
        with open(path, "w") as f:
            json.dump(data, f)

    def test_site_user_defaults_to_db_name(self):
        self.write(os.path.join(self.site, "site_config.json"), {"db_name": "_abc", "db_password": "p"})
        c = site_views.site_credentials(self.site)
        self.assertEqual((c["user"], c["database"], c["host"], c["port"]), ("_abc", "_abc", "localhost", 3306))

    def test_common_config_host_and_port_apply(self):
        self.write(os.path.join(self.tmp, "common_site_config.json"), {"db_host": "10.0.0.5", "db_port": 3307})
        self.write(os.path.join(self.site, "site_config.json"), {"db_name": "_abc", "db_password": "p"})
        c = site_views.site_credentials(self.site)
        self.assertEqual((c["host"], c["port"]), ("10.0.0.5", 3307))


if __name__ == "__main__":
    unittest.main()
