# -*- coding: utf-8 -*-
{
    "name": "LINE Connector",
    "summary": "Connect LINE Official Account (LINE OA) with Odoo via Webhook",
    "version": "0.1",
    "category": "Tools",
    "license": "LGPL-3",
    "depends": ["base", "sale_management", "product"],
    "data": [
        "security/ir.model.access.csv",
        "views/line_official_account_views.xml",
        "views/line_user_views.xml",
        "views/line_message_views.xml",
        "views/menu.xml"
    ],
    "application": True,
    "installable": True,
}
