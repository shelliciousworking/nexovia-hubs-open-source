import os
from io import BytesIO
import subprocess
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from portfolio_hub.features.image_ocr import OCRUnavailable, image_text
from portfolio_hub.features.publication_review import credential_location


def screenshot(message):
    with Image.new('RGB', (1600, 200), 'white') as image:
        ImageDraw.Draw(image).text((40, 50), message, fill='black', font=ImageFont.load_default(size=48))
        data = BytesIO()
        image.save(data, format='PNG')
    data.seek(0)
    return data


class OCRTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv('NEXOVIA_OCR_BINARY'), 'set NEXOVIA_OCR_BINARY to run the real OCR test')
    def test_reads_screenshot_locally(self):
        image = screenshot('Nexovia example portfolio')
        original = image.getvalue()
        self.assertIn('example portfolio', image_text(image, 'PNG').lower())
        self.assertEqual(image.read(), original)
        key_header = screenshot('-----BEGIN PRIVATE KEY-----')
        self.assertEqual(credential_location(image_text(key_header, 'PNG'), set()), ('Private key', 'content'))

    def test_times_out_without_disclosing_processor_output(self):
        image = screenshot('Private example')
        with patch.dict(os.environ, NEXOVIA_OCR_BINARY='ocr-fixture', SECRET_KEY='server-secret'), patch(
            'portfolio_hub.features.image_ocr.subprocess.run',
            side_effect=subprocess.TimeoutExpired('fixture', 10, output=b'Private example'),
        ) as process:
            with self.assertRaises(OCRUnavailable) as error:
                image_text(image, 'PNG')
            self.assertNotIn('Private example', str(error.exception))
            self.assertNotIn('SECRET_KEY', process.call_args.kwargs['env'])
        self.assertEqual(image.tell(), 0)
