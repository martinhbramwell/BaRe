#!/usr/bin/env python3
"""Read a site's SQL views with the site's own database credentials (BaRe#15).

Run with the bench's Python, which has pymysql on V13 and V16:

    <bench>/env/bin/python site_views.py dump <site_dir> <out_file>

It writes one statement pair per view, the format ce_sri's qikBackup.sh
wrote and handleRestore.sh re-applies:

    DROP TABLE IF EXISTS `v`; CREATE OR REPLACE VIEW `v` AS <definition>;

and prints how many views it wrote. No root, no ~/.my.cnf, no jq.
"""
import json
import os
import sys

QUERY = (
    "SELECT TABLE_NAME, VIEW_DEFINITION FROM information_schema.views"
    " WHERE table_schema = DATABASE() ORDER BY TABLE_NAME"
)


def site_credentials(site_dir):
    """Connection settings from the site's and the bench's config files."""
    with open(os.path.join(site_dir, "site_config.json")) as f:
        site = json.load(f)
    common_path = os.path.join(os.path.dirname(site_dir), "common_site_config.json")
    common = {}
    if os.path.exists(common_path):
        with open(common_path) as f:
            common = json.load(f)
    conf = dict(common, **site)
    return {
        "host": conf.get("db_host") or "localhost",
        "port": int(conf.get("db_port") or 3306),
        "user": conf.get("db_user") or conf["db_name"],
        "password": conf["db_password"],
        "database": conf["db_name"],
    }


def ddl_lines(rows):
    """One line per view, in the format handleRestore.sh re-applies."""
    return [
        "DROP TABLE IF EXISTS `{0}`; CREATE OR REPLACE VIEW `{0}` AS {1}; ".format(name, definition)
        for name, definition in rows
    ]


def fetch_views(site_dir):
    import pymysql

    conn = pymysql.connect(charset="utf8mb4", **site_credentials(site_dir))
    try:
        with conn.cursor() as cur:
            cur.execute(QUERY)
            return list(cur.fetchall())
    finally:
        conn.close()


def main(argv):
    if len(argv) == 4 and argv[1] == "dump":
        lines = ddl_lines(fetch_views(argv[2]))
        with open(argv[3], "w") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        print(len(lines))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
