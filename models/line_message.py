# -*- coding: utf-8 -*-
from odoo import fields, models


class LineMessage(models.Model):
    _name = "line.message"
    _description = "LINE Message"
    _order = "create_date desc"

    user_id = fields.Many2one("line.user", required=True, ondelete="cascade")
    official_account_id = fields.Many2one(related="user_id.official_account_id", store=True, readonly=True)

    line_message_type = fields.Selection(
        [
            ("text", "Text"),
            ("image", "Image"),
            ("video", "Video"),
            ("audio", "Audio"),
            ("file", "File"),
            ("sticker", "Sticker"),
            ("location", "Location"),
            ("unknown", "Unknown"),
        ],
        default="text",
        required=True,
    )
    body = fields.Text()
    state = fields.Selection([("received", "Received"), ("replied", "Replied"), ("failed", "Failed")], default="received")
    line_message_id = fields.Char(string="LINE Message ID")
    event_timestamp = fields.Datetime(string="Event Time")
    raw_json = fields.Text(string="Raw JSON")
