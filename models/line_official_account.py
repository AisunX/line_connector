# -*- coding: utf-8 -*-
import json
import logging
import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class LineOfficialAccount(models.Model):
    _name = "line.official.account"
    _description = "LINE Official Account"

    name = fields.Char(required=True, default="LINE OA")
    channel_id = fields.Char(string="Channel ID")
    line_official_account_user_id = fields.Char(string="Line Official Account User ID")
    access_token = fields.Char(string="Access Token", password=True)
    channel_secret = fields.Char(string="Channel Secret", password=True)

    notify_user_ids = fields.Many2many(
        "res.users",
        "line_oa_notify_users_rel",
        "oa_id",
        "user_id",
        string="Notify users",
        help="Users who can use/monitor this OA in Odoo",
    )

    line_user_count = fields.Integer(string="Line Users", compute="_compute_line_user_count")

    def _compute_line_user_count(self):
        for rec in self:
            rec.line_user_count = self.env["line.user"].sudo().search_count([("official_account_id", "=", rec.id)])

    # ---------- LINE API helpers ----------
    def _line_headers(self):
        self.ensure_one()
        if not self.access_token:
            raise UserError(_("Missing Access Token"))
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def _line_get(self, url):
        self.ensure_one()
        resp = requests.get(url, headers=self._line_headers(), timeout=20)
        if resp.status_code >= 400:
            _logger.error("LINE GET error %s: %s", resp.status_code, resp.text)
            raise UserError(_("LINE API error: %s") % resp.text)
        return resp.json()

    # ---------- Buttons ----------
    def action_get_line_official_account_user_id(self):
        """Fetch bot info: /v2/bot/info"""
        for rec in self:
            data = rec._line_get("https://api.line.me/v2/bot/info")
            # userId = LINE OA User ID
            rec.line_official_account_user_id = data.get("userId") or rec.line_official_account_user_id
        return True

    def action_get_friends(self):
        """
        Try syncing followers list.
        NOTE: Some OA/plan may restrict this endpoint; if LINE rejects, we just raise UserError.
        """
        LineUser = self.env["line.user"].sudo()
        for rec in self:
            next_token = None
            while True:
                url = "https://api.line.me/v2/bot/followers/ids?limit=300"
                if next_token:
                    url += "&start=" + next_token
                data = rec._line_get(url)
                user_ids = data.get("userIds") or []
                for uid in user_ids:
                    LineUser._get_or_create_from_line_user_id(rec, uid, following=True)
                next_token = data.get("next")
                if not next_token:
                    break
        return True
