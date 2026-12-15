import tempfile
import unittest
from pathlib import Path

from assistant_store import get_index, has_index, initialize_store, replace_index
from maintenance_assistant import DocumentChunk


class AssistantStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "assistant.sqlite3"
        initialize_store(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_index_persists_and_can_be_reloaded(self) -> None:
        chunks = [DocumentChunk("manual.pdf", 2, "Check the motor fan.")]
        vectors = [[0.25, 0.75]]

        replace_index(self.database_path, chunks, vectors)

        self.assertTrue(has_index(self.database_path))
        loaded_chunks, loaded_vectors = get_index(self.database_path)
        self.assertEqual(loaded_chunks, chunks)
        self.assertEqual(loaded_vectors, vectors)

    def test_replace_rejects_mismatched_vectors_without_deleting_existing_index(self):
        chunks = [DocumentChunk("manual.md", None, "Keep guards in place.")]
        replace_index(self.database_path, chunks, [[1.0, 0.0]])

        with self.assertRaises(ValueError):
            replace_index(self.database_path, chunks, [])

        loaded_chunks, loaded_vectors = get_index(self.database_path)
        self.assertEqual(loaded_chunks, chunks)
        self.assertEqual(loaded_vectors, [[1.0, 0.0]])


if __name__ == "__main__":
    unittest.main()
