#!/usr/bin/env python3
"""Put back this server's own Google sign-in after a live restore (BaRe#16); the archive brought its maker's.

    <bench>/env/bin/python restore_google_sign_in.py <site> <site_dir>/socials_google.json      (run from sites/)

Works inside Frappe, not through the web API as before, so it needs no API key.
"""
import json
import sys

import frappe

site, settings = sys.argv[1:3]
frappe.init(site=site, sites_path=".")
frappe.connect()
with open(settings) as f:
    values = json.load(f)
if frappe.db.exists("Social Login Key", "google"):
    frappe.delete_doc("Social Login Key", "google", force=True)
frappe.get_doc(dict(values, doctype="Social Login Key")).insert(ignore_permissions=True)
frappe.db.commit()
print("Google sign-in restored")
