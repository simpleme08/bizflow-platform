from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.attendance.storage import AttendanceProofStorage


class AttendanceProofStorageCollisionTests(SimpleTestCase):
    def test_same_original_filename_is_saved_as_distinct_objects(self):
        with TemporaryDirectory() as directory:
            storage = AttendanceProofStorage(location=directory)
            first_content = b'first clock proof'
            second_content = b'second clock proof'

            first_name = storage.save(
                'clock-proof.jpg',
                SimpleUploadedFile('clock-proof.jpg', first_content),
            )
            second_name = storage.save(
                'clock-proof.jpg',
                SimpleUploadedFile('clock-proof.jpg', second_content),
            )

            self.assertNotEqual(first_name, second_name)
            with storage.open(first_name, 'rb') as first_file:
                self.assertEqual(first_file.read(), first_content)
            with storage.open(second_name, 'rb') as second_file:
                self.assertEqual(second_file.read(), second_content)
