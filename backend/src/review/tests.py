import json
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from .utils import (
    corpus_converter,
    parse_corpus,
    preview_corpus,
    validate_unique_pmid,
)
from .views import (
    FileUploadView,
    LlmProcessView,
    ResultsCheckingFinalView,
    ResultsCheckingPauseView,
    ReviewProgressView,
    StudyCardView,
    UserFeedbackView,
)


class ScreeningFlowTests(SimpleTestCase):
    def make_review(self, structure='page_based', feedback=('include', None)):
        studies = [dict(pmid=str(index), user_feedback=value)
                   for index, value in enumerate(feedback)]
        return SimpleNamespace(
            id=1, name='Pilot', structure_type=structure,
            screening_pages=({'pages': [{'studies': [study]} for study in studies]}
                             if structure == 'page_based' else {'studies': studies}),
            current_screening_page=2, show_docs_per_page=1,
            ranking_method='original', sorting_config={}, screening_status='screening',
            pipeline_type='none', include_docs=['0'], exclude_docs=[], save=Mock(),
        )

    def request(self, view, data):
        request = APIRequestFactory().post('/', data, format='json')
        force_authenticate(request, user=SimpleNamespace(id=1, is_authenticated=True))
        return view.as_view()(request)

    def test_cards_resume_saved_page_and_count_the_whole_review(self):
        for structure in ('page_based', 'study_centric'):
            with self.subTest(structure=structure):
                review = self.make_review(structure)
                with patch('review.views.Review.objects.get', return_value=review):
                    response = self.request(StudyCardView, {'review_id': 1})
                self.assertEqual(response.status_code, 200)
                data = json.loads(response.content)['data']
                self.assertEqual(data['studies'][0]['pmid'], '1')
                self.assertEqual(data['pagination']['current_page'], 1)
                self.assertEqual(data['pagination']['total_pages'], 2)
                self.assertEqual(data['feedback_counts'], {'total': 2, 'screened': 1})

    def test_finish_and_post_review_reject_unscreened_other_pages(self):
        for structure in ('page_based', 'study_centric'):
            for action in ('finish', 'post_review'):
                with self.subTest(structure=structure, action=action):
                    review = self.make_review(structure)
                    with patch('review.views.Review.objects.filter') as query:
                        query.return_value.first.return_value = review
                        response = self.request(ReviewProgressView, {'review_id': 1, 'action': action})
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(review.screening_status, 'screening')
                    review.save.assert_not_called()

    def test_finish_accepts_complete_review_and_preserves_page(self):
        for structure in ('page_based', 'study_centric'):
            with self.subTest(structure=structure):
                review = self.make_review(structure, ('include', 'exclude'))
                with patch('review.views.Review.objects.filter') as query:
                    query.return_value.first.return_value = review
                    response = self.request(ReviewProgressView, {'review_id': 1, 'action': 'finish', 'page_index': 1})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(review.screening_status, 'finished')
                self.assertEqual(review.current_screening_page, 2)
                review.save.assert_called_once()

    def test_feedback_targets_second_page_and_changes_membership(self):
        for structure in ('page_based', 'study_centric'):
            with self.subTest(structure=structure):
                review = self.make_review(structure, ('exclude', 'include'))
                review.include_docs, review.exclude_docs = ['1'], ['0']
                with patch('review.views.Review.objects.get', return_value=review):
                    for decision in ('exclude', 'include', 'exclude'):
                        response = self.request(UserFeedbackView, {
                            'review_id': 1, 'page_index': 1, 'study_index': 0,
                            'pmid': '1', 'feedback': decision,
                        })
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual('1' in review.include_docs, decision == 'include')
                        self.assertEqual('1' in review.exclude_docs, decision == 'exclude')
                self.assertIn('0', review.exclude_docs)

    def test_single_ai_request_targets_study_centric_pmid(self):
        review = self.make_review('study_centric')
        review.pipeline_type = 'co-only'
        review.llm_interaction_level = True
        with patch('review.views.Review.objects.get', return_value=review), patch.object(
            LlmProcessView, '_process_study_with_tracking',
            return_value=({}, SimpleNamespace(content='Include')),
        ) as process:
            response = self.request(LlmProcessView, {
                'review_id': 1, 'pmid': '1', 'task': 'ask_ai',
                'processing_mode': 'single',
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(process.call_args.args[1]['pmid'], '1')

    def test_study_centric_string_pmid_matches_numeric_nbib_pmid(self):
        review = self.make_review('study_centric', (None, 'include'))
        review.screening_pages['studies'][0]['pmid'] = 22911810
        review.screening_pages['studies'][1]['pmid'] = 22911811
        review.pipeline_type = 'co-only'
        review.llm_interaction_level = True
        review.llm_parameters = {}
        review.include_docs = [22911811]
        review.exclude_docs = []

        # Single-study AI request with string PMID matches numeric PMID and persists response
        with patch('review.views.Review.objects.get', return_value=review), patch.object(
            LlmProcessView, '_get_llm_response_with_tracking',
            return_value=({}, SimpleNamespace(content='Rated 4/4')),
        ):
            ai_resp = self.request(LlmProcessView, {
                'review_id': 1, 'pmid': '22911810', 'task': 'ask_ai',
                'processing_mode': 'single',
            })
        self.assertEqual(ai_resp.status_code, 200)
        self.assertEqual(review.screening_pages['studies'][0]['ask_ai_response'], 'Rated 4/4')

        # Feedback request with string PMID matches numeric PMID and updates inclusion lists cleanly
        with patch('review.views.Review.objects.get', return_value=review):
            fb_resp = self.request(UserFeedbackView, {
                'review_id': 1, 'pmid': '22911811', 'feedback': 'exclude',
            })
        self.assertEqual(fb_resp.status_code, 200)
        self.assertEqual(review.screening_pages['studies'][1]['user_feedback'], 'exclude')
        self.assertEqual(review.include_docs, [])
        self.assertEqual(review.exclude_docs, [22911811])

    def test_progress_without_page_preserves_pause_resume_and_initializes_start(self):
        for initial_status, action, expected_status, expected_page in (
            ('not_start', 'start', 'screening', 1),
            ('screening', 'pause', 'paused', 2),
            ('paused', 'resume', 'screening', 2),
        ):
            with self.subTest(action=action):
                review = self.make_review()
                review.screening_status = initial_status
                with patch('review.views.Review.objects.filter') as query:
                    query.return_value.first.return_value = review
                    response = self.request(ReviewProgressView, {'review_id': 1, 'action': action})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(review.screening_status, expected_status)
                self.assertEqual(review.current_screening_page, expected_page)

    def test_cards_with_no_saved_page_start_on_first_page(self):
        review = self.make_review()
        review.current_screening_page = None
        with patch('review.views.Review.objects.get', return_value=review):
            response = self.request(StudyCardView, {'review_id': 1})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)['data']
        self.assertEqual(data['pagination']['current_page'], 0)
        self.assertEqual(data['studies'][0]['pmid'], '0')

    def test_results_normalize_unscreened_studies_and_export_unjudged_filter(self):
        for view, screening_status in (
            (ResultsCheckingPauseView, 'paused'),
            (ResultsCheckingFinalView, 'finished'),
        ):
            with self.subTest(status=screening_status), TemporaryDirectory() as corpus_dir:
                review = self.make_review(feedback=('include', 'exclude', None, None))
                studies = [page['studies'][0] for page in review.screening_pages['pages']]
                del studies[3]['user_feedback']
                review.screening_pages['pages'] = [
                    {'studies': studies[:2]}, {'studies': studies[2:]},
                ]
                review.screening_status = screening_status
                review.corpus = SimpleNamespace(id=1)
                source = Path(corpus_dir) / 'source.nbib'
                source.write_text(''.join(f"PMID- {i}\nTI  - Study {i}\n\n" for i in range(4)))
                with override_settings(MOUNT_CORPUS_PATH=corpus_dir), patch(
                    'review.views.Review.objects.get', return_value=review,
                ), patch('review.views.get_uploaded_file_path', return_value=str(source)):
                    response = self.request(view, {
                        'review_id': 1, 'export': True, 'filter_type': 'unjudged',
                    })
                self.assertEqual(response.status_code, 200)
                data = json.loads(response.content)['data']
                self.assertEqual([study['assessment'] for study in data['studies']],
                                 ['include', 'exclude', 'unjudged', 'unjudged'])
                self.assertEqual(data['filter_counts'], {
                    'all': 4, 'include': 1, 'exclude': 1, 'unjudged': 2,
                })
                self.assertEqual(data['export_format'], 'nbib')
                self.assertEqual(data['export_mime_type'], 'application/nbib')
                self.assertTrue(data['export_filename'].endswith('.nbib'))
                self.assertIn('PMID- 2', data['export_content'])
                self.assertIn('PMID- 3', data['export_content'])
                self.assertNotIn('PMID- 0', data['export_content'])
                self.assertNotIn('PMID- 1', data['export_content'])

    def test_results_without_export_return_assessments(self):
        for structure in ('page_based', 'study_centric'):
            for view, screening_status in (
                (ResultsCheckingPauseView, 'paused'),
                (ResultsCheckingFinalView, 'finished'),
            ):
                with self.subTest(structure=structure, status=screening_status):
                    review = self.make_review(structure)
                    review.screening_status = screening_status
                    with patch('review.views.Review.objects.get', return_value=review):
                        response = self.request(view, {'review_id': 1, 'export': False})
                    self.assertEqual(response.status_code, 200)
                    data = json.loads(response.content)['data']
                    self.assertEqual(len(data['studies']), 2)
                    self.assertEqual(data['studies'][0]['assessment'], 'include')
                    self.assertEqual(data['studies'][1]['assessment'], 'unjudged')
                    self.assertNotIn('export_content', data)

    def test_study_centric_results_and_export_respect_pagination_and_sorting(self):
        with TemporaryDirectory() as corpus_dir:
            source = Path(corpus_dir) / 'source.nbib'
            source.write_text(''.join(f"PMID- {i}\nTI  - Study {i}\n\n" for i in range(4)))

            # Paused at page 1 with 2 studies per page and alphabetic sorting
            paused_review = self.make_review('study_centric', ('include', 'exclude', 'include', None))
            titles = ['Delta', 'Alpha', 'Charlie', 'Bravo']
            for study, title in zip(paused_review.screening_pages['studies'], titles):
                study['title'] = title
            paused_review.screening_status = 'paused'
            paused_review.current_screening_page = 1
            paused_review.show_docs_per_page = 2
            paused_review.ranking_method = 'alphabetic'
            paused_review.sorting_config = {'sort_direction': 'asc'}
            paused_review.corpus = SimpleNamespace(id=1)

            with override_settings(MOUNT_CORPUS_PATH=corpus_dir), patch(
                'review.views.Review.objects.get', return_value=paused_review,
            ), patch('review.views.get_uploaded_file_path', return_value=str(source)):
                pause_resp = self.request(ResultsCheckingPauseView, {
                    'review_id': 1, 'export': True, 'filter_type': 'all',
                })

            self.assertEqual(pause_resp.status_code, 200)
            pause_data = json.loads(pause_resp.content)['data']
            # Sorted alphabetically: Alpha (pmid 1, exclude), Bravo (pmid 3, unjudged)
            self.assertEqual([s['pmid'] for s in pause_data['studies']], ['1', '3'])
            self.assertEqual([s['assessment'] for s in pause_data['studies']], ['exclude', 'unjudged'])
            self.assertEqual(pause_data['filter_counts'], {
                'all': 2, 'include': 0, 'exclude': 1, 'unjudged': 1,
            })
            self.assertIn('PMID- 1', pause_data['export_content'])
            self.assertIn('PMID- 3', pause_data['export_content'])
            self.assertNotIn('PMID- 0', pause_data['export_content'])
            self.assertNotIn('PMID- 2', pause_data['export_content'])

            # Finished returns all 4 studies and exports matching records
            final_review = self.make_review('study_centric', ('include', 'exclude', 'include', 'exclude'))
            final_review.screening_status = 'finished'
            final_review.show_docs_per_page = 2
            final_review.corpus = SimpleNamespace(id=1)

            with override_settings(MOUNT_CORPUS_PATH=corpus_dir), patch(
                'review.views.Review.objects.get', return_value=final_review,
            ), patch('review.views.get_uploaded_file_path', return_value=str(source)):
                final_resp = self.request(ResultsCheckingFinalView, {
                    'review_id': 1, 'export': True, 'filter_type': 'include',
                })

            self.assertEqual(final_resp.status_code, 200)
            final_data = json.loads(final_resp.content)['data']
            self.assertEqual([s['pmid'] for s in final_data['studies']], ['0', '1', '2', '3'])
            self.assertEqual(final_data['filter_counts'], {
                'all': 4, 'include': 2, 'exclude': 2, 'unjudged': 0,
            })
            self.assertEqual(final_data['statistics']['total_studies'], 4)
            self.assertEqual(final_data['statistics']['included'], 2)
            self.assertEqual(final_data['statistics']['inclusion_rate'], '50.0%')
            self.assertIn('PMID- 0', final_data['export_content'])
            self.assertIn('PMID- 2', final_data['export_content'])
            self.assertNotIn('PMID- 1', final_data['export_content'])
            self.assertNotIn('PMID- 3', final_data['export_content'])


class CorpusUploadAndRisParsingTests(SimpleTestCase):
    def upload_request(self, uploaded_file):
        request = APIRequestFactory().post('/', {'nbib_file': uploaded_file}, format='multipart')
        force_authenticate(request, user=SimpleNamespace(id=1, username='localdemo', is_authenticated=True))
        return FileUploadView.as_view()(request)

    def test_standard_ris_parsing_with_continuations_and_converter(self):
        ris_content = (
            "TY  - JOUR\n"
            "ID  - 101\n"
            "TI  - First Line Title\n"
            "      Continued Title\n"
            "AB  - Abstract line one.\n"
            "      Abstract line two.\n"
            "AU  - Smith, Jane\n"
            "AU  - Doe, John\n"
            "ER  - \n"
            "TY  - JOUR\n"
            "ID  - 102\n"
            "TI  - Second Study\n"
            "AB  - Second abstract.\n"
            "ER  - \n\n"
        )
        with TemporaryDirectory() as tmpdir:
            ris_path = Path(tmpdir) / 'sample.ris'
            corpus_json = Path(tmpdir) / 'corpus.json'
            ris_path.write_text(ris_content, encoding='utf-8')

            parse_corpus(str(ris_path), str(corpus_json))
            validate_unique_pmid(str(corpus_json))
            converted = corpus_converter(str(corpus_json))

            parsed = json.loads(corpus_json.read_text(encoding='utf-8'))
            self.assertEqual(len(parsed), 2)
            self.assertEqual(parsed[0]['pmid'], '101')
            self.assertEqual(parsed[0]['title'], 'First Line Title Continued Title')
            self.assertEqual(parsed[0]['abstract'], 'Abstract line one. Abstract line two.')
            self.assertEqual(parsed[0]['authors'], [
                {'author_abbreviated': 'Smith, Jane', 'name': 'Smith, Jane'},
                {'author_abbreviated': 'Doe, John', 'name': 'Doe, John'},
            ])
            self.assertEqual(parsed[1]['pmid'], '102')
            self.assertEqual(parsed[1]['authors'], [])
            self.assertEqual(set(converted.keys()), {'101', '102'})

    def test_ris_id_fallbacks_and_duplicate_id_rejection(self):
        fallback_ris = (
            "TY  - JOUR\nAN  - AN-1\nTI  - Using AN\nER  - \n\n"
            "TY  - JOUR\nDO  - 10.1000/xyz\nTI  - Using DO\nER  - \n\n"
            "TY  - JOUR\nTI  - Missing ID\nER  - \n"
        )
        duplicate_ris = (
            "TY  - JOUR\nID  - 77\nTI  - First\nER  - \n"
            "TY  - JOUR\nID  - 77\nTI  - Duplicate\nER  - \n"
        )
        with TemporaryDirectory() as tmpdir:
            fallback_path = Path(tmpdir) / 'fallback.ris'
            fallback_json = Path(tmpdir) / 'fallback.json'
            fallback_path.write_text(fallback_ris, encoding='utf-8')
            parse_corpus(str(fallback_path), str(fallback_json))
            validate_unique_pmid(str(fallback_json))
            parsed = json.loads(fallback_json.read_text(encoding='utf-8'))
            self.assertEqual([entry['pmid'] for entry in parsed], ['AN-1', '10.1000/xyz', 'ris_3'])

            dup_path = Path(tmpdir) / 'dup.ris'
            dup_json = Path(tmpdir) / 'dup.json'
            dup_path.write_text(duplicate_ris, encoding='utf-8')
            parse_corpus(str(dup_path), str(dup_json))
            with self.assertRaisesRegex(ValueError, 'Uploaded file has duplicated pmid: 77'):
                validate_unique_pmid(str(dup_json))

    def test_ris_long_doi_and_overlong_identifier_stay_within_chat_column_limit(self):
        from chat.models import ChatSession
        from .utils import extract_corpus_records

        max_len = ChatSession._meta.get_field('study_pmid').max_length
        self.assertGreaterEqual(max_len, 255)

        long_doi = "10.1016/j.jpsychires.2023.104512.extended-suffix"
        overlong_doi = "10.1000/" + ("a" * 300)
        ris_content = (
            f"TY  - JOUR\nDO  - {long_doi}\nTI  - Standard Long DOI\nER  - \n\n"
            f"TY  - JOUR\nDO  - {overlong_doi}\nTI  - Abnormally Long DOI\nER  - \n"
        )
        with TemporaryDirectory() as tmpdir:
            ris_path = Path(tmpdir) / 'long_ids.ris'
            corpus_json = Path(tmpdir) / 'corpus.json'
            export_path = Path(tmpdir) / 'export.ris'
            ris_path.write_text(ris_content, encoding='utf-8')

            parse_corpus(str(ris_path), str(corpus_json))
            validate_unique_pmid(str(corpus_json))
            parsed = json.loads(corpus_json.read_text(encoding='utf-8'))

            self.assertEqual(parsed[0]['pmid'], long_doi)
            self.assertLessEqual(len(parsed[0]['pmid']), max_len)
            self.assertTrue(parsed[1]['pmid'].startswith('ris_'))
            self.assertLessEqual(len(parsed[1]['pmid']), max_len)

            # Export filtering still matches the hashed overlong identifier deterministically
            extract_corpus_records(str(ris_path), {parsed[1]['pmid']}, str(export_path))
            exported = export_path.read_text(encoding='utf-8')
            self.assertIn('Abnormally Long DOI', exported)
            self.assertNotIn('Standard Long DOI', exported)

    def test_nbib_content_inside_ris_filename_still_parses_via_nbib(self):
        nbib_content = (
            "PMID- 22911810\n"
            "TI  - Posttraumatic stress symptoms.\n"
            "AB  - Study abstract.\n"
            "FAU - Van Loey, Nancy E\n"
            "AU  - Van Loey NE\n\n"
        )
        with TemporaryDirectory() as tmpdir:
            demo_ris_path = Path(tmpdir) / 'aireview_demo.ris'
            corpus_json = Path(tmpdir) / 'corpus.json'
            demo_ris_path.write_text(nbib_content, encoding='utf-8')

            parse_corpus(str(demo_ris_path), str(corpus_json))
            validate_unique_pmid(str(corpus_json))
            parsed = json.loads(corpus_json.read_text(encoding='utf-8'))
            self.assertEqual(len(parsed), 1)
            self.assertEqual(parsed[0]['pmid'], 22911810)
            self.assertEqual(parsed[0]['title'], 'Posttraumatic stress symptoms.')
            self.assertEqual(parsed[0]['abstract'], 'Study abstract.')
            self.assertEqual(parsed[0]['authors'][0]['author_abbreviated'], 'Van Loey NE')

    def test_preview_corpus_handles_single_entry_ris_and_nbib(self):
        with TemporaryDirectory() as tmpdir:
            ris_path = Path(tmpdir) / 'single.ris'
            ris_path.write_text("TY  - JOUR\nID  - 1\nTI  - Single RIS\nER  - \n", encoding='utf-8')
            ris_preview = preview_corpus(str(ris_path), 1)
            self.assertEqual(len(ris_preview), 1)
            self.assertIn('ID  - 1', ris_preview[0])

            nbib_path = Path(tmpdir) / 'single.nbib'
            nbib_path.write_text("PMID- 42\nTI  - Single NBIB\n", encoding='utf-8')
            nbib_preview = preview_corpus(str(nbib_path), 1)
            self.assertEqual(len(nbib_preview), 1)
            self.assertIn('PMID- 42', nbib_preview[0])

    def test_upload_view_succeeds_for_valid_ris_file(self):
        ris_bytes = (
            b"TY  - JOUR\nID  - 1\nTI  - Study One\nAB  - Abstract One\nAU  - Alice\nER  - \n"
            b"TY  - JOUR\nID  - 2\nTI  - Study Two\nAB  - Abstract Two\nER  - \n"
        )
        with TemporaryDirectory() as corpus_dir:
            corpus_obj = SimpleNamespace(id=1, status='active', save=Mock())
            uploaded = SimpleUploadedFile('Hall_2012.ris', ris_bytes, content_type='text/plain')
            with override_settings(MOUNT_CORPUS_PATH=corpus_dir, BYPASS_EXTERNAL_SERVICE=True), patch(
                'review.views.Corpus.objects.create', return_value=corpus_obj,
            ):
                response = self.upload_request(uploaded)

            self.assertEqual(response.status_code, 200)
            payload = json.loads(response.content)['data']
            self.assertEqual(payload['total_documents'], 2)
            self.assertEqual(payload['preview_uploaded_corpus']['id'], 1)
            self.assertFalse((Path(corpus_dir) / 'u00001' / 'temp' / 'Hall_2012.ris').exists())
            self.assertTrue((Path(corpus_dir) / 'u00001' / 'corpus' / 'c00001' / 'upload' / 'Hall_2012.ris').exists())
            self.assertTrue((Path(corpus_dir) / 'u00001' / 'corpus' / 'c00001' / 'corpus.json').exists())

    def test_upload_view_cleans_temp_file_on_failure_and_allows_reupload(self):
        dup_ris = (
            b"TY  - JOUR\nID  - 5\nTI  - First\nER  - \n"
            b"TY  - JOUR\nID  - 5\nTI  - Second\nER  - \n"
        )
        valid_ris = (
            b"TY  - JOUR\nID  - 5\nTI  - First\nER  - \n"
            b"TY  - JOUR\nID  - 6\nTI  - Second\nER  - \n"
        )
        with TemporaryDirectory() as corpus_dir:
            failed_corpus = SimpleNamespace(id=1, status='active', save=Mock())
            valid_corpus = SimpleNamespace(id=2, status='active', save=Mock())
            with override_settings(MOUNT_CORPUS_PATH=corpus_dir, BYPASS_EXTERNAL_SERVICE=True), patch(
                'review.views.Corpus.objects.create', side_effect=[failed_corpus, valid_corpus],
            ):
                bad_resp = self.upload_request(SimpleUploadedFile('Hall_2012.ris', dup_ris))
                self.assertEqual(bad_resp.status_code, 400)
                self.assertEqual(failed_corpus.status, 'upload_failed')
                self.assertFalse((Path(corpus_dir) / 'u00001' / 'temp' / 'Hall_2012.ris').exists())
                self.assertFalse((Path(corpus_dir) / 'u00001' / 'corpus' / 'c00001').exists())

                good_resp = self.upload_request(SimpleUploadedFile('Hall_2012.ris', valid_ris))
                self.assertEqual(good_resp.status_code, 200)
                self.assertEqual(valid_corpus.status, 'active')
                self.assertTrue((Path(corpus_dir) / 'u00001' / 'corpus' / 'c00002' / 'upload' / 'Hall_2012.ris').exists())

    def test_upload_view_preserves_existing_temp_file_on_file_exists_error(self):
        with TemporaryDirectory() as corpus_dir:
            temp_file = Path(corpus_dir) / 'u00001' / 'temp' / 'existing.ris'
            temp_file.parent.mkdir(parents=True, exist_ok=True)
            temp_file.write_text('existing content', encoding='utf-8')

            with override_settings(MOUNT_CORPUS_PATH=corpus_dir, BYPASS_EXTERNAL_SERVICE=True):
                response = self.upload_request(SimpleUploadedFile('existing.ris', b'new content'))

            self.assertEqual(response.status_code, 400)
            self.assertIn('already exists', json.loads(response.content)['error'])
            self.assertTrue(temp_file.exists())
            self.assertEqual(temp_file.read_text(encoding='utf-8'), 'existing content')

    def test_results_export_filters_ris_records_by_id(self):
        ris_source = (
            "TY  - JOUR\nID  - 1\nTI  - Include Me\nER  - \n"
            "TY  - JOUR\nID  - 2\nTI  - Exclude Me\nER  - \n"
        )
        for view, screening_status in (
            (ResultsCheckingPauseView, 'paused'),
            (ResultsCheckingFinalView, 'finished'),
        ):
            with self.subTest(status=screening_status), TemporaryDirectory() as corpus_dir:
                review = SimpleNamespace(
                    id=1, name='RISPilot', structure_type='page_based',
                    screening_pages={'pages': [{'studies': [
                        {'pmid': '1', 'user_feedback': 'include'},
                        {'pmid': '2', 'user_feedback': 'exclude'},
                    ]}]},
                    current_screening_page=1,
                    screening_status=screening_status, pipeline_type='none',
                    corpus=SimpleNamespace(id=1),
                )
                source = Path(corpus_dir) / 'source.ris'
                source.write_text(ris_source, encoding='utf-8')
                request = APIRequestFactory().post('/', {
                    'review_id': 1, 'export': True, 'filter_type': 'include',
                }, format='json')
                force_authenticate(request, user=SimpleNamespace(id=1, is_authenticated=True))

                with override_settings(MOUNT_CORPUS_PATH=corpus_dir), patch(
                    'review.views.Review.objects.get', return_value=review,
                ), patch('review.views.get_uploaded_file_path', return_value=str(source)):
                    response = view.as_view()(request)

                self.assertEqual(response.status_code, 200)
                data = json.loads(response.content)['data']
                self.assertEqual(data['export_format'], 'ris')
                self.assertEqual(data['export_mime_type'], 'application/x-research-info-systems')
                self.assertTrue(data['export_filename'].endswith('.ris'))
                export_content = data['export_content']
                self.assertIn('ID  - 1', export_content)
                self.assertNotIn('ID  - 2', export_content)
