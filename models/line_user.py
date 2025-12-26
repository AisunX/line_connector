# -*- coding: utf-8 -*-
import json
import logging
import requests

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)


class LineUser(models.Model):
    _name = "line.user"
    _description = "LINE User"
    _order = "create_date desc"
    _sql_constraints = [
        ("uniq_line_user_per_oa", "unique(line_user_id, official_account_id)", "LINE User ID must be unique per OA."),
    ]

    name = fields.Char(string="Name", required=True, default="LINE User")
    line_user_id = fields.Char(string="Line User ID", required=True, index=True)

    official_account_id = fields.Many2one("line.official.account", required=True, ondelete="cascade")
    partner_id = fields.Many2one("res.partner", string="Partner")
    following = fields.Boolean(default=True)

    message_ids = fields.One2many("line.message", "user_id", string="Messages")

    def _line_headers(self):
        self.ensure_one()
        return {
            "Authorization": f"Bearer {self.official_account_id.access_token}",
            "Content-Type": "application/json",
        }

    @api.model
    def _fetch_profile(self, oa, line_user_id):
        """GET /v2/bot/profile/{userId}"""
        try:
            resp = requests.get(
                f"https://api.line.me/v2/bot/profile/{line_user_id}",
                headers={
                    "Authorization": f"Bearer {oa.access_token}",
                    "Content-Type": "application/json",
                },
                timeout=15,
            )
            if resp.status_code >= 400:
                _logger.warning("Fetch profile failed %s: %s", resp.status_code, resp.text)
                return {}
            return resp.json() or {}
        except Exception as e:
            _logger.exception("Fetch profile exception: %s", e)
            return {}

    @api.model
    def _get_or_create_from_line_user_id(self, oa, line_user_id, following=True):
        """Central create/find for follow/message events."""
        LineUser = self.env["line.user"].sudo()
        user = LineUser.search(
            [("official_account_id", "=", oa.id), ("line_user_id", "=", line_user_id)],
            limit=1,
        )
        if user:
            if user.following != following:
                user.following = following
            return user

        profile = LineUser._fetch_profile(oa, line_user_id)
        display_name = profile.get("displayName") or "LINE User"

        # Optional: create/update res.partner
        partner = self.env["res.partner"].sudo().search([("name", "=", display_name)], limit=1)
        if not partner:
            partner = self.env["res.partner"].sudo().create({"name": display_name})

        user = LineUser.create({
            "name": display_name,
            "line_user_id": line_user_id,
            "official_account_id": oa.id,
            "partner_id": partner.id,
            "following": following,
        })
        return user
