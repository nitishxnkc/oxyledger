"""Automated checks for OxyLedger contact storage and search behavior.

Run from the project folder:
python3 -m unittest discover -s tests -v
"""

import tempfile
import unittest
from pathlib import Path

from src.contact_manager import (
    ContactManager,
    binary_search_name,
    best_name_similarity,
    build_trie,
    cosine_similarity,
    find_possible_duplicates,
    levenshtein_distance,
    merge_sort_contacts,
    normalise_phone,
    phonetic_name_match,
    search_contacts,
    soundex,
)


CONTACTS = [
    {"id": 1, "name": "Alexander Singh", "phone": "+91 98765 43210", "call_count": 2, "last_called": "2026-11-01"},
    {"id": 2, "name": "Alexandra Roy", "phone": "+91 91234 56789", "call_count": 0, "last_called": ""},
    {"id": 3, "name": "Rahul Sharma", "phone": "+91 90000 11223", "call_count": 0, "last_called": ""},
]


class ContactManagerTests(unittest.TestCase):
    def test_edit_distance(self):
        self.assertEqual(levenshtein_distance("aleksandr", "alexander"), 3)

    def test_soundex_groups_similar_sounding_names(self):
        self.assertEqual(soundex("Robert"), soundex("Rupert"))

    def test_phonetic_search_matches_all_words_in_full_name(self):
        self.assertTrue(phonetic_name_match("sneha khna", "Sneha Khanna"))
        self.assertTrue(phonetic_name_match("khna", "Sneha Khanna"))
        self.assertFalse(phonetic_name_match("sneha patel", "Sneha Khanna"))

    def test_phonetic_match_contributes_to_search_results(self):
        contacts = [
            {"id": 1, "name": "Sneha Khanna", "phone": "1", "call_count": 0, "last_called": ""},
            {"id": 2, "name": "Sneha Ghosh", "phone": "2", "call_count": 0, "last_called": ""},
        ]
        results = search_contacts(contacts, "sneha khna")
        self.assertEqual(results[0]["contact"]["name"], "Sneha Khanna")
        self.assertIn("similar pronunciation", results[0]["reasons"])

    def test_cosine_similarity(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)

    def test_merge_sort_and_binary_search(self):
        sorted_contacts = merge_sort_contacts(CONTACTS)
        found, comparisons = binary_search_name(sorted_contacts, "Alexander Singh")
        self.assertEqual(found["id"], 1)
        self.assertGreater(comparisons, 0)

    def test_trie_returns_prefix_suggestions(self):
        trie = build_trie(CONTACTS)
        self.assertEqual(trie.suggest("ale"), [1, 2])
        self.assertEqual(trie.suggest("x"), [])

    def test_fuzzy_search_finds_misspelling(self):
        results = search_contacts(CONTACTS, "aleksandr")
        self.assertEqual(results[0]["contact"]["name"], "Alexander Singh")
        self.assertGreater(best_name_similarity("aleksandr", "Alexander Singh"), 0.6)

    def test_vowelless_typo_keeps_same_initial_contact_first(self):
        contacts = [
            {"id": 1, "name": "Alexander Singh", "phone": "1", "call_count": 13, "last_called": "2026-11-04"},
            {"id": 2, "name": "Shashank Kumar", "phone": "2", "call_count": 0, "last_called": ""},
        ]
        results = search_contacts(contacts, "shnsj")
        self.assertEqual(results[0]["contact"]["name"], "Shashank Kumar")

    def test_duplicate_check_uses_normalised_phone(self):
        duplicates = find_possible_duplicates(CONTACTS, "Alex Singh", "+91-98765-43210")
        self.assertEqual(duplicates[0]["contact"]["id"], 1)
        self.assertEqual(normalise_phone("+91 98765 43210"), "919876543210")

    def test_add_call_and_delete_are_saved(self):
        with tempfile.TemporaryDirectory() as temporary_folder:
            folder = Path(temporary_folder)
            manager = ContactManager(folder / "contacts.json", folder / "settings.json")
            new_contact = manager.add_contact("Test Person", "12345")
            self.assertTrue(manager.record_call(new_contact["id"]))
            self.assertEqual(manager.find_by_id(new_contact["id"])["call_count"], 1)
            self.assertTrue(manager.delete_contact(new_contact["id"]))
            self.assertIsNone(manager.find_by_id(new_contact["id"]))


if __name__ == "__main__":
    unittest.main()
