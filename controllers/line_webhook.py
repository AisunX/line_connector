# -*- coding: utf-8 -*-
import base64
import hashlib
import hmac
import json
import logging
import re
from datetime import datetime, timezone

import requests
from odoo import http
from odoo.http import request
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# ===== [FIX-1] กัน LINE 400: ตัด control chars + กัน unicode เพี้ยน + จำกัดความยาว =====
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")

# ตรวจว่าเป็นคำสั่งสั่งซื้อรูปแบบ CODE=QTY
ORDER_PATTERN = re.compile(r"([A-Za-z0-9_\-]+)\s*=\s*([0-9]+(?:\.[0-9]+)?)")


class LineWebhookController(http.Controller):

    @http.route(
        "/line/webhook/<int:official_account_id>",
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
    )
    def line_webhook(self, official_account_id, **kwargs):
        _logger.info("Received Webhook for OA ID: %s", official_account_id)

        oa = request.env["line.official.account"].sudo().browse(official_account_id)
        if not oa.exists():
            return request.make_response("OA not found", status=404)

        body = request.httprequest.data or b""
        sig = request.httprequest.headers.get("X-Line-Signature", "")

        if not self._verify_signature(oa.channel_secret or "", body, sig):
            _logger.warning("Invalid signature for OA %s", oa.id)
            return request.make_response("Invalid signature", status=403)

        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            _logger.exception("Invalid JSON")
            return request.make_response("Invalid JSON", status=400)

        events = payload.get("events") or []
        _logger.info("Processing %s events...", len(events))

        for ev in events:
            try:
                self._handle_event(oa, ev)
            except Exception:
                _logger.exception("Handle event error")

        return request.make_response("OK", status=200)

    # ----------------------------
    # Verify Signature
    # ----------------------------
    def _verify_signature(self, channel_secret: str, body: bytes, signature: str) -> bool:
        if not channel_secret or not signature:
            return False
        mac = hmac.new(channel_secret.encode("utf-8"), body, hashlib.sha256).digest()
        expected = base64.b64encode(mac).decode("utf-8")
        return hmac.compare_digest(expected, signature)

    # ----------------------------
    # ===== [FIX-1] Sanitize LINE text =====
    # ----------------------------
    def _safe_line_text(self, text, max_len=1900) -> str:
        """
        LINE จะ error 400 ถ้า messages[0].text มีอักขระแปลก / surrogate / ยาวเกิน
        เลยต้อง sanitize ก่อนทุกครั้ง
        """
        if text is None:
            text = ""
        if not isinstance(text, str):
            text = str(text)

        # ตัด control chars ที่ทำให้ LINE งอแง
        text = _CONTROL_CHARS.sub("", text)

        # กัน unicode เพี้ยน/surrogate (ต้นเหตุยอดฮิต)
        text = text.encode("utf-8", "ignore").decode("utf-8", "ignore")

        text = text.strip()
        if not text:
            text = "(empty)"

        if len(text) > max_len:
            text = text[:max_len] + "…"

        return text

    # ----------------------------
    # Reply Helper
    # ----------------------------
    def _reply_text(self, oa, reply_token: str, text: str) -> bool:
        """
        ===== [FIX-2] ใช้ requests.post(json=payload) แทน data=json.dumps(...)
        เพื่อให้ encoding ถูกต้อง และลดปัญหา LINE text invalid
        """
        if not reply_token:
            return False

        text = self._safe_line_text(text)

        payload = {
            "replyToken": reply_token,
            "messages": [{"type": "text", "text": text}],
        }

        try:
            resp = requests.post(
                "https://api.line.me/v2/bot/message/reply",
                headers={
                    "Authorization": f"Bearer {oa.access_token}",
                    "Content-Type": "application/json",
                },
                json=payload,  # ✅ [FIX-2] จุดแก้สำคัญ
                timeout=20,
            )
            if resp.status_code >= 400:
                _logger.error("Reply failed %s: %s", resp.status_code, resp.text)
                _logger.error("Reply text len=%s repr=%r", len(text), text)
                return False
            _logger.info("Reply OK")
            return True
        except Exception:
            _logger.exception("Reply exception")
            return False

    # ----------------------------
    # Bot replies
    # ----------------------------
    def _help_text(self) -> str:
        return (
            "📌 วิธีใช้ทำใบเสนอราคา\n"
            "พิมพ์ รหัสสินค้า=จำนวน แล้วคั่นด้วย , ได้\n\n"
            "ตัวอย่าง:\n"
            "• FURN_5800=5\n"
            "• FURN_5800=5, FURN_5555=7\n\n"
            "คำสั่ง:\n"
            "• HELP / วิธีใช้ / เมนู\n"
            "• ราคา / สินค้า / ติดต่อ\n"
        )

    def _faq_text(self, text: str) -> str | None:
        t = (text or "").strip().lower()

        # 1) ทักทาย
        if t in ("hi", "hello", "hey", "สวัสดี", "หวัดดี", "ดีครับ", "ดีค่ะ"):
            return "สวัสดีครับ 👋 พิมพ์ HELP เพื่อดูวิธีใช้งานได้เลย"

        # 2) ช่วยเหลือ/เมนู
        if "help" in t or "วิธีใช้" in t or "เมนู" in t:
            return self._help_text()

        # 3) ติดต่อ
        if "ติดต่อ" in t or "แอดมิน" in t or "admin" in t:
            return "ติดต่อแอดมินได้ที่นี่ครับ ✅ (ใส่ช่องทางติดต่อ/เบอร์/ไลน์สำรองได้)"

        # 4) ราคา
        if "ราคา" in t:
            return "ถ้าต้องการให้ทำใบเสนอราคา พิมพ์แบบนี้ได้เลย: FURN_5800=5, FURN_5555=7"

        # 5) สินค้า
        if "สินค้า" in t or "product" in t:
            return "ส่งรหัสสินค้าที่สนใจมาได้เลยครับ เช่น FURN_5800=1 (ระบบจะทำใบเสนอราคาให้)"

        # ✅ 6) ถามนอกเหนือจากนี้ -> บอทยังตอบไม่ได้
        return (
                "ขอโทษครับ ตอนนี้บอทยังไม่สามารถตอบคำถามนี้ได้ 😅\n"
                "พิมพ์ HELP เพื่อดูคำสั่งที่รองรับ\n\n"
                + self._help_text()
        )

    def _looks_like_order(self, text: str) -> bool:
        return bool(ORDER_PATTERN.search(text or ""))

    # ----------------------------
    # Event Handler
    # ----------------------------
    def _handle_event(self, oa, ev: dict):
        ev_type = ev.get("type")
        source = ev.get("source") or {}
        line_user_id = source.get("userId")

        _logger.info("Event Type: %s, UserID: %s", ev_type, line_user_id)

        timestamp_ms = ev.get("timestamp")
        event_dt = None
        if timestamp_ms:
            event_dt = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).astimezone(timezone.utc)

        LineUser = request.env["line.user"].sudo()
        LineMessage = request.env["line.message"].sudo()

        # FOLLOW -> create line.user
        if ev_type == "follow" and line_user_id:
            LineUser._get_or_create_from_line_user_id(oa, line_user_id, following=True)
            return

        # UNFOLLOW -> mark following false
        if ev_type == "unfollow" and line_user_id:
            user = LineUser.search([("official_account_id", "=", oa.id), ("line_user_id", "=", line_user_id)], limit=1)
            if user:
                user.following = False
            return

        # MESSAGE -> create line.message + reply bot
        if ev_type == "message" and line_user_id:
            user = LineUser._get_or_create_from_line_user_id(oa, line_user_id, following=True)

            msg = ev.get("message") or {}
            msg_type = msg.get("type") or "unknown"
            msg_id = msg.get("id")
            reply_token = ev.get("replyToken")

            # เก็บข้อความ
            if msg_type == "text":
                text = (msg.get("text") or "").strip()
                body_for_store = text
            else:
                text = ""
                body_for_store = json.dumps(msg, ensure_ascii=False)

            rec = LineMessage.create({
                "user_id": user.id,
                "line_message_type": msg_type if msg_type in dict(LineMessage._fields["line_message_type"].selection) else "unknown",
                "body": body_for_store,
                "state": "received",
                "line_message_id": msg_id,
                "event_timestamp": event_dt.replace(tzinfo=None) if event_dt else None,
                "raw_json": json.dumps(ev, ensure_ascii=False),
            })

            # ===== Decide reply =====
            reply_text = self._dispatch_reply(user, msg_type, text)

            if reply_text and reply_token:
                ok = self._reply_text(oa, reply_token, reply_text)
                rec.state = "replied" if ok else "failed"

    # ----------------------------
    # Bot Brain
    # ----------------------------
    def _dispatch_reply(self, user, msg_type: str, text: str) -> str:
        """
        โหมดบอท:
        - CODE=QTY -> สร้าง Quotation แล้วตอบผล
        - HELP/FAQ -> ตอบ
        - อย่างอื่น -> echo ข้อความเดิม (ตาม requirement)
        """
        if msg_type != "text":
            return "รับข้อความแล้วครับ ✅ ถ้าต้องการใบเสนอราคา พิมพ์: FURN_5800=5, FURN_5555=7"

        text = (text or "").strip()

        # 1) Create Quotation
        if self._looks_like_order(text):
            partner = user.partner_id
            if not partner:
                return "❌ ยังไม่ผูกลูกค้ากับ LINE User ใน Odoo (partner_id ว่าง)\nพิมพ์ HELP เพื่อดูวิธีใช้"

            try:
                order = request.env["text.toso.service"].sudo().create_sale_order_from_text(partner, text)

                lines = []
                for l in order.order_line:
                    code = l.product_id.default_code or l.product_id.display_name
                    lines.append(f"- {code} x {l.product_uom_qty:g}")

                return (
                    f"✅ สร้างใบเสนอราคาแล้ว: {order.name}\n"
                    + "\n".join(lines)
                    + f"\nรวมทั้งสิ้น: {order.amount_total:g}"
                )
            except Exception as e:
                return (
                    f"❌ ทำรายการไม่สำเร็จ: {str(e)}\n"
                    "ตัวอย่างที่ถูกต้อง: FURN_5800=5, FURN_5555=7\n"
                    "พิมพ์ HELP เพื่อดูวิธีใช้"
                )

        # FAQ จะคืนข้อความเสมออยู่แล้ว (รวมถึง fallback ตอบไม่ได้)
        return self._faq_text(text)

