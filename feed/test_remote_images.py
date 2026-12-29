
import base64

from django.test import SimpleTestCase

from feed.views import remote_image_url


class RemoteImageTests(SimpleTestCase):

    def test_valid_png(self):
        image = b"\x89PNG\r\n\x1a\n" + b"test-data"
        encoded = base64.b64encode(image).decode("ascii")

        result = remote_image_url("image/png;base64", encoded)

        self.assertEqual(
            result,
            f"data:image/png;base64,{encoded}",
        )

    def test_valid_jpeg(self):
        image = b"\xff\xd8\xff" + b"test-data"
        encoded = base64.b64encode(image).decode("ascii")

        result = remote_image_url("image/jpeg;base64", encoded)

        self.assertEqual(
            result,
            f"data:image/jpeg;base64,{encoded}",
        )

    def test_invalid_base64(self):
        result = remote_image_url(
            "image/png;base64",
            "not-valid-base64!!!",
        )

        self.assertIsNone(result)

    def test_wrong_image_type(self):
        image = b"\x89PNG\r\n\x1a\n" + b"test-data"
        encoded = base64.b64encode(image).decode("ascii")

        result = remote_image_url(
            "image/jpeg;base64",
            encoded,
        )

        self.assertIsNone(result)

    def test_unsupported_content_type(self):
        result = remote_image_url(
            "text/html",
            "<script>alert(1)</script>",
        )

        self.assertIsNone(result)

    def test_oversized_image(self):
        encoded = "A" * 7_000_004

        result = remote_image_url(
            "image/png;base64",
            encoded,
        )

        self.assertIsNone(result)


    def test_generic_base64_png(self):
        image = b"\x89PNG\r\n\x1a\n" + b"test-data"

        encoded = base64.b64encode(image).decode("ascii")

        self.assertEqual(
            remote_image_url("application/base64", encoded),
            f"data:image/png;base64,{encoded}",
        )

    def test_generic_base64_jpeg(self):
        image = b"\xff\xd8\xff" + b"test-data"

        encoded = base64.b64encode(image).decode("ascii")

        self.assertEqual(
            remote_image_url("application/base64", encoded),
            f"data:image/jpeg;base64,{encoded}",
        )

    def test_base64_html_rejected(self):
        encoded = base64.b64encode(
            b"<script>alert(1)</script>"
        ).decode("ascii")

        self.assertIsNone(
            remote_image_url("application/base64", encoded)
        )

    def test_base64_svg_rejected(self):
        encoded = base64.b64encode(
            b"<svg onload='alert(1)'></svg>"
        ).decode("ascii")

        self.assertIsNone(
            remote_image_url("application/base64", encoded)
        )

    def test_empty_image_rejected(self):
        self.assertIsNone(
            remote_image_url("image/png;base64", "")
        )

    def test_invalid_image_content_type(self):
        self.assertIsNone(
            remote_image_url("image/png;base64", 12345)
        )

    def test_decoded_image_size_limit(self):
        image = (
            b"\x89PNG\r\n\x1a\n"
            + b"A" * (5 * 1024 * 1024)
        )

        encoded = base64.b64encode(image).decode("ascii")

        self.assertIsNone(
            remote_image_url("image/png;base64", encoded)
        )