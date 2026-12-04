import sys
import unittest
from pathlib import Path

SITE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE_ROOT))
sys.path.insert(0, str(SITE_ROOT / "scripts"))

import extract_part5 as ex


class TextCleanupTests(unittest.TestCase):
    def test_dehyphenates_wrapped_words(self):
        self.assertEqual(ex.dehyphenate("mis-\ndiagnosed"), "misdiagnosed")

    def test_dehyphenation_preserves_compound_suffixes(self):
        self.assertEqual(ex.dehyphenate("ventilator-\nassociated"), "ventilator-associated")
        self.assertEqual(ex.dehyphenate("arthropod-\nborne"), "arthropod-borne")
        self.assertEqual(ex.dehyphenate("immuno-\ncompromised"), "immunocompromised")

    def test_heading_detection_for_bullet_and_caps(self):
        self.assertTrue(ex.is_heading("■ HISTORIC PERSPECTIVE"))
        self.assertTrue(ex.is_heading("CLINICAL MANIFESTATIONS"))
        self.assertFalse(ex.is_heading("Pneumonia is an infection of the pulmonary parenchyma."))

    def test_split_heading_line(self):
        heading, body = ex.split_leading_heading("DEFINITION\nPneumonia is an infection.")
        self.assertEqual(heading, "DEFINITION")
        self.assertEqual(body, "Pneumonia is an infection.")

    def test_clean_running_headers_removes_page_chrome(self):
        lines = [
            "PART 5Infectious Diseases",
            "Pneumonia",
            "1023CHAPTER 131",
            "DEFINITION",
            "Pneumonia is an infection of the pulmonary parenchyma.",
            "131",
        ]
        cleaned = ex.remove_running_chrome(lines, chapter_number=131, chapter_title="Pneumonia")
        self.assertEqual(cleaned, ["DEFINITION", "Pneumonia is an infection of the pulmonary parenchyma."])

    def test_chapter_toc_parser(self):
        self.assertEqual(
            ex.parse_toc_title("131 Pneumonia"),
            (131, "Pneumonia"),
        )
        self.assertEqual(
            ex.parse_toc_title("205 SARS-CoV-2 and COVID-19"),
            (205, "SARS-CoV-2 and COVID-19"),
        )

    def test_section_title_cleanup(self):
        self.assertEqual(
            ex.clean_section_title("SECTION 1 Basic Considerations in Infectious Diseases"),
            "Basic Considerations in Infectious Diseases",
        )

    def test_chapter_filename(self):
        self.assertEqual(
            ex.chapter_filename(131, "Pneumonia"),
            "131-pneumonia.html",
        )
        self.assertEqual(
            ex.chapter_filename(205, "SARS-CoV-2 and COVID-19"),
            "205-sars-cov-2-and-covid-19.html",
        )


class QuizTests(unittest.TestCase):
    def setUp(self):
        self.sections = [
            {"number": 1, "title": "Basic Considerations in Infectious Diseases"},
            {"number": 2, "title": "Clinical Syndromes: Community-Acquired Infections"},
            {"number": 3, "title": "Clinical Syndromes: Health Care-Associated Infections"},
            {"number": 4, "title": "Therapy for Bacterial Diseases"},
            {"number": 5, "title": "Diseases Caused by Gram-Positive Bacteria"},
        ]
        self.chapters = [
            {"number": 124, "title": "Approach to the Patient with an Infectious Disease", "section_number": 1, "headings": ["HISTORIC PERSPECTIVE", "HOST FACTORS"]},
            {"number": 125, "title": "Molecular Mechanisms of Microbial Pathogenesis", "section_number": 1, "headings": ["ADHERENCE", "INVASION"]},
            {"number": 131, "title": "Pneumonia", "section_number": 2, "headings": ["DEFINITION", "PATHOPHYSIOLOGY"]},
            {"number": 147, "title": "Infections Acquired in Health Care Facilities", "section_number": 3, "headings": ["EPIDEMIOLOGY", "PREVENTION"]},
            {"number": 149, "title": "Treatment and Prophylaxis of Bacterial Infections", "section_number": 4, "headings": ["ANTIBIOTIC SELECTION"]},
            {"number": 151, "title": "Pneumococcal Infections", "section_number": 5, "headings": ["MICROBIOLOGY", "CLINICAL FEATURES"]},
        ]

    def test_build_quiz_returns_grounded_questions(self):
        quiz = ex.build_quiz(self.chapters[0], self.sections, self.chapters)
        self.assertEqual(len(quiz), 3)
        self.assertEqual(quiz[0]["correct"], "Basic Considerations in Infectious Diseases")
        self.assertIn("Basic Considerations in Infectious Diseases", quiz[0]["options"])


class DatasetGuardTests(unittest.TestCase):
    def test_assert_dataset_complete_rejects_short_chapter(self):
        data = {"sections": [{"number": 1, "title": "One"}], "chapters": [{"number": 124, "title": "X", "body": "too short"}]}
        with self.assertRaises(ValueError):
            ex.assert_dataset_complete(data, minimum_chapters=1, minimum_body_chars=1000)


if __name__ == "__main__":
    unittest.main()
