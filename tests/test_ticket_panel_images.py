import base64
import io
import unittest

from PIL import Image

from ticket_panel_images import normalize_ticket_thumbnail, ticket_thumbnail_bytes


class TicketPanelThumbnailTests(unittest.TestCase):
    def test_image_is_resized_and_sanitized(self):
        for fmt, mime in (("PNG", "png"), ("JPEG", "jpeg"), ("WEBP", "webp")):
            with self.subTest(fmt=fmt):
                image = io.BytesIO()
                Image.new("RGB", (900, 450), "gold").save(image, format=fmt)
                data = "data:image/" + mime + ";base64," + base64.b64encode(image.getvalue()).decode()
                result = normalize_ticket_thumbnail(data)
                with Image.open(io.BytesIO(ticket_thumbnail_bytes(result))) as decoded:
                    self.assertEqual(decoded.format, "WEBP")
                    self.assertEqual(decoded.size, (256, 128))

    def test_unsafe_and_invalid_inputs_rejected(self):
        for raw in ("https://example.com/photo.png", "data:image/svg+xml;base64,AA==",
                    "data:image/png;base64,AA==", "data:image/png;base64," + "A" * 180_001, 12):
            with self.subTest(raw=str(raw)[:30]), self.assertRaises(ValueError):
                normalize_ticket_thumbnail(raw)
        self.assertEqual(normalize_ticket_thumbnail(""), "")
        self.assertEqual(normalize_ticket_thumbnail(None), "")
