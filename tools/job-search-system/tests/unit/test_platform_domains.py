from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from job_search.application.services.candidate_extraction_service import CandidateExtractionService
from job_search.application.services.vacancy_url_enrichment_service import VacancyUrlEnrichmentService
from job_search.application.services import platform_domains
from job_search.infrastructure.board_adapters.linkedin_vacancy_adapter import LinkedInVacancyAdapter
from job_search.infrastructure.board_adapters.hh_ru_vacancy_adapter import HhRuVacancyAdapter


class PlatformDomainTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.config_dir = Path(self.temporary.name)
        self.example = self.config_dir / "platform-domains.example.toml"
        self.local = self.config_dir / "platform-domains.local.toml"
        self.example.write_text(
            (Path(__file__).resolve().parents[2] / "config/platform-domains.example.toml").read_text(),
            encoding="utf-8",
        )
        self.catalog = platform_domains.load_platform_domains(self.config_dir)
        patcher = patch.object(platform_domains, "PLATFORM_DOMAINS", self.catalog)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_local_config_accepts_one_domain_or_several(self):
        self.local.write_text(self.example.read_text().replace(
            'linkedin = ["linkedin.com"]',
            'linkedin = ["linkedin.com", "professional.example"]',
        ))
        catalog = platform_domains.load_platform_domains(self.config_dir)
        self.assertEqual(catalog["linkedin"], ("linkedin.com", "professional.example"))
        with patch.object(platform_domains, "PLATFORM_DOMAINS", catalog):
            url = "https://professional.example/in/person"
            self.assertEqual(VacancyUrlEnrichmentService().infer_platform(url), "linkedin")
            self.assertEqual(CandidateExtractionService()._profile_platform(url), "linkedin")
            self.assertFalse(platform_domains.platform_matches_url(
                "https://professional.example.evil.test/in/person", "linkedin",
                allow_subdomains=True,
            ))

    def test_missing_local_config_uses_example(self):
        self.assertEqual(self.catalog["linkedin"], ("linkedin.com",))
        self.assertEqual(self.catalog["telegram"], ("t.me", "telegram.me"))

    def test_linkedin_alias_preview_remains_importable(self):
        self.catalog["linkedin"] += ("professional.example",)
        service = VacancyUrlEnrichmentService()
        url = "https://professional.example/jobs/view/123"
        preview = service.build_preview(seed={
            "url_seed_id": "seed-1", "candidate_id": "candidate-1",
            "source_url": url, "platform": service.infer_platform(url),
        }, content_text="Title: Platform Engineer\nCompany: Example Cloud",
            source_origin="manual_text")
        self.assertTrue(preview["importable"], preview["warnings"])
        self.assertEqual(preview["items"][0]["external_vacancy_id"], "123")
        self.assertEqual(preview["items"][0]["company_name"], "Example Cloud")

    def test_aliases_work_in_markdown_and_csv_parsers(self):
        self.catalog["linkedin"] += ("professional.example",)
        self.catalog["hh_ru"] += ("headhunter.example",)
        cases = [
            (LinkedInVacancyAdapter, "[Platform Engineer](https://professional.example/comm/jobs/view/123)\nExample Cloud\nRemote Europe"),
            (LinkedInVacancyAdapter, "Job Title,Company,Location,Job URL\nPlatform Engineer,Example Cloud,Remote Europe,https://professional.example/jobs/view/123"),
            (HhRuVacancyAdapter, "[Platform Engineer](https://headhunter.example/vacancy/123)\n[Example Cloud](https://headhunter.example/employer/456)\nМосква"),
        ]
        for adapter, text in cases:
            with self.subTest(adapter=adapter, text=text):
                extraction = adapter().extract_from_text(text, source_origin="manual_text")
                self.assertEqual(len(extraction.items), 1, extraction.warnings)
                self.assertEqual(extraction.items[0].external_vacancy_id, "123")
                self.assertEqual(extraction.items[0].company_name, "Example Cloud")

    def test_hh_alias_preview_remains_importable(self):
        self.catalog["hh_ru"] += ("headhunter.example",)
        service = VacancyUrlEnrichmentService()
        url = "https://spb.headhunter.example:443/vacancy/123"
        preview = service.build_preview(seed={
            "url_seed_id": "seed-1", "candidate_id": "candidate-1",
            "source_url": url, "platform": service.infer_platform(url),
        }, content_text="[Platform Engineer](" + url + ")\n[Example Cloud](https://headhunter.example/employer/456)\nМосква",
            source_origin="manual_text")
        self.assertTrue(preview["importable"], preview["warnings"])
        self.assertEqual(preview["items"][0]["external_vacancy_id"], "123")

    def test_adapters_reject_unconfigured_lookalike_hosts(self):
        for adapter, path in [(LinkedInVacancyAdapter, "jobs/view"),
                              (HhRuVacancyAdapter, "vacancy")]:
            for host in ("notlinkedin.com", "linkedin.com.evil.test", "hh.ru.evil.test"):
                with self.subTest(adapter=adapter, host=host):
                    text = f"[Platform Engineer](https://{host}/{path}/123)\nExample Cloud\nМосква"
                    self.assertEqual(adapter().extract_from_text(
                        text, source_origin="manual_text").items, [])

    def test_configured_primary_domain_controls_normalized_vacancy_urls(self):
        self.catalog["linkedin"] = ("professional.example",)
        self.catalog["hh_ru"] = ("headhunter.example",)
        cases = [
            (LinkedInVacancyAdapter,
             "https://professional.example/jobs/view/123\nTitle: Platform Engineer\nCompany: Example Cloud",
             "https://www.professional.example/jobs/view/123"),
            (HhRuVacancyAdapter,
             "[Platform Engineer](https://headhunter.example/vacancy/123)\n[Example Cloud](https://headhunter.example/employer/456)\nМосква",
             "https://headhunter.example/vacancy/123"),
        ]
        for adapter, text, expected_url in cases:
            with self.subTest(adapter=adapter):
                extraction = adapter().extract_from_text(text, source_origin="manual_text")
                self.assertEqual(extraction.items[0].source_url, expected_url)

    def test_aliases_work_in_manual_page_parsers(self):
        self.catalog["linkedin"] += ("professional.example",)
        self.catalog["hh_ru"] += ("headhunter.example",)
        cases = [
            (LinkedInVacancyAdapter,
             "https://professional.example/jobs/view/123\nPlatform Engineer\nExample Cloud\nRemote Europe\nAbout the job\nBuild software."),
            (HhRuVacancyAdapter,
             "https://headhunter.example/vacancy/123\nPlatform Engineer\nExample Cloud\nExample Cloud\nМосква"),
        ]
        for adapter, text in cases:
            with self.subTest(adapter=adapter):
                extraction = adapter().extract_from_text(text, source_origin="manual_page")
                self.assertEqual(len(extraction.items), 1, extraction.warnings)
                self.assertEqual(extraction.items[0].external_vacancy_id, "123")
                self.assertEqual(extraction.items[0].company_name, "Example Cloud")

    def test_linkedin_aliases_split_multiple_plain_text_vacancies(self):
        self.catalog["linkedin"] += ("professional.example",)
        text = ("https://professional.example/jobs/view/123\nTitle: Platform Engineer\nCompany: Example Cloud\n"
                "https://professional.example/jobs/view/456\nTitle: Engineering Lead\nCompany: Another Cloud")
        extraction = LinkedInVacancyAdapter().extract_from_text(text, source_origin="manual_text")
        self.assertEqual([item.external_vacancy_id for item in extraction.items], ["123", "456"])

    def test_invalid_local_values_raise_without_fallback(self):
        for value in ('[]', '123', '["linkedin.com", 123]', '""',
                      '"https://linkedin.com"', '"*.linkedin.com"',
                      '"linkedin.com:443"', '"linkedin.com/path"',
                      '"linkedin.com@evil.test"', '"-invalid.com"',
                      '"linkedin..com"'):
            with self.subTest(value=value):
                self.local.write_text(self.example.read_text().replace(
                    'linkedin = ["linkedin.com"]', 'linkedin = ' + value,
                ))
                with self.assertRaisesRegex(ValueError, "linkedin"):
                    platform_domains.load_platform_domains(self.config_dir)

    def test_missing_required_platform_is_an_error(self):
        self.local.write_text('[platform_domains]\nlinkedin = "linkedin.com"\n')
        with self.assertRaisesRegex(ValueError, "Missing platform domains"):
            platform_domains.load_platform_domains(self.config_dir)

    def test_invalid_local_toml_does_not_fall_back(self):
        self.local.write_text('[platform_domains\n')
        with self.assertRaises(tomllib.TOMLDecodeError):
            platform_domains.load_platform_domains(self.config_dir)

    def test_candidate_profile_domain_boundaries(self):
        service = CandidateExtractionService()
        cases = [
            ("https://www.linkedin.com:443/in/person", "linkedin"),
            ("https://linkedin.com./in/person", "linkedin"),
            ("https://linkedin.com/company/example", None),
            ("https://notlinkedin.com/in/person", "other"),
            ("https://linkedin.com.evil.test/in/person", "other"),
            ("https://linkedin.com@evil.test/in/person", "other"),
            ("https://habr.com/ru/users/person", "habr"),
            ("https://evilhabr.com/ru/users/person", "other"),
            ("https://person.medium.com/article", "medium"),
            ("https://evilmedium.com/article", "other"),
            ("https://about.me/person", "aboutme"),
            ("https://evilabout.me/person", "other"),
            ("https://github.com:443/person", "github"),
            ("https://gitlab.com/person", "gitlab"),
            ("https://t.me/person", "telegram"),
            ("https://telegram.me/person", "telegram"),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                draft = service.build_draft(candidate_id="candidate-1", sources=[{
                    "artifact_id": "profile-1", "source_kind": "profile",
                    "content_text": url,
                }])
                profiles = draft.draft_payload["external_profiles"]
                self.assertEqual([p["platform"] for p in profiles],
                                 [] if expected is None else [expected])

    def test_vacancy_platform_domain_boundaries(self):
        service = VacancyUrlEnrichmentService()
        cases = [
            ("https://www.linkedin.com:443/jobs/view/123", "linkedin"),
            ("https://linkedin.com./jobs/view/123", "linkedin"),
            ("https://notlinkedin.com/jobs/view/123", "generic"),
            ("https://linkedin.com.evil.test/jobs/view/123", "generic"),
            ("https://linkedin.com@evil.test/jobs/view/123", "generic"),
            ("https://hh.ru:443/vacancy/123", "hh_ru"),
            ("https://spb.hh.ru/vacancy/123", "hh_ru"),
            ("https://nothh.ru/vacancy/123", "generic"),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(service.infer_platform(url), expected)
