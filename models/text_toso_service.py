# -*- coding: utf-8 -*-
from odoo import api, models, _
from odoo.exceptions import UserError


class TextToSoService(models.AbstractModel):
    _name = "text.toso.service"
    _description = "Create Sale Order/Quotation from text (CODE=QTY, ...)"

    @api.model
    def create_sale_order_from_text(self, partner, text_input: str):
        SaleOrder = self.env["sale.order"].sudo()
        Product = self.env["product.product"].sudo()

        qty_map = {}  # product_id -> qty

        lines = (text_input or "").strip().splitlines()
        for line in lines:
            line = (line or "").strip().rstrip(",")
            if not line:
                continue

            # ✅ CODE=QTY, CODE=QTY, ...
            if "=" in line:
                parts = [p.strip() for p in line.split(",") if p.strip()]
                for part in parts:
                    if "=" not in part:
                        raise UserError(_(f"รูปแบบไม่ถูกต้อง: {part} (ต้องเป็น CODE=QTY)"))

                    code, qty_str = part.split("=", 1)
                    code = code.strip()

                    try:
                        qty = float(qty_str.strip())
                    except ValueError:
                        raise UserError(_(f"จำนวนไม่ถูกต้อง: {part}"))

                    if qty <= 0:
                        raise UserError(_(f"จำนวนต้องมากกว่า 0: {part}"))

                    product = Product.search([("default_code", "=", code)], limit=1) or \
                              Product.search([("default_code", "=ilike", code)], limit=1)
                    if not product:
                        raise UserError(_(f"ไม่พบสินค้าที่มีรหัส: {code}"))

                    qty_map[product.id] = qty_map.get(product.id, 0.0) + qty

            # ✅ CODE,QTY
            elif "," in line:
                code, qty_str = [x.strip() for x in line.split(",", 1)]
                try:
                    qty = float(qty_str)
                except ValueError:
                    raise UserError(_(f"จำนวนไม่ถูกต้องที่บรรทัด: {line}"))

                if qty <= 0:
                    raise UserError(_(f"จำนวนต้องมากกว่า 0 ที่บรรทัด: {line}"))

                product = Product.search([("default_code", "=", code)], limit=1) or \
                          Product.search([("default_code", "=ilike", code)], limit=1)
                if not product:
                    raise UserError(_(f"ไม่พบสินค้าที่มีรหัส: {code}"))

                qty_map[product.id] = qty_map.get(product.id, 0.0) + qty

            # ✅ CODE (qty=1)
            else:
                code = line
                product = Product.search([("default_code", "=", code)], limit=1) or \
                          Product.search([("default_code", "=ilike", code)], limit=1)
                if not product:
                    raise UserError(_(f"ไม่พบสินค้าที่มีรหัส: {code}"))

                qty_map[product.id] = qty_map.get(product.id, 0.0) + 1.0

        if not qty_map:
            raise UserError(_("ไม่มีข้อมูลสินค้าที่ถูกต้อง"))

        order_lines = [(0, 0, {"product_id": pid, "product_uom_qty": qty})
                       for pid, qty in qty_map.items()]

        order = SaleOrder.create({
            "partner_id": partner.id,
            "order_line": order_lines,
        })
        return order
