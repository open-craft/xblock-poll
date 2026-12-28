
import json
import sys
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from xblock.field_data import DictFieldData

from poll.poll import ListOrString, PollBase, PollBlock, SurveyBlock
from ..utils import MockRuntime, make_request


def _lms_import_patches(student_module_model, user_by_anonymous_id, usage_key=None, course_key=None):
    """Provide fake LMS modules so clear_student_state imports succeed outside edx-platform."""
    usage_key = usage_key or Mock(name='usage_key')
    course_key = course_key or Mock(name='course_key')
    courseware_models = Mock(StudentModule=student_module_model)
    student_models = Mock(user_by_anonymous_id=user_by_anonymous_id)
    opaque_keys = Mock(
        CourseKey=Mock(from_string=Mock(return_value=course_key)),
        UsageKey=Mock(from_string=Mock(return_value=usage_key)),
    )
    return patch.dict(sys.modules, {
        'courseware': Mock(models=courseware_models),
        'courseware.models': courseware_models,
        'student': Mock(models=student_models),
        'student.models': student_models,
        'opaque_keys': Mock(edx=Mock(keys=opaque_keys)),
        'opaque_keys.edx': Mock(keys=opaque_keys),
        'opaque_keys.edx.keys': opaque_keys,
    })


class TestPollBlock(unittest.TestCase):
    """
    Tests for XBlock Poll.
    """
    def setUp(self):
        """
        Test case setup
        """
        super(TestPollBlock, self).setUp()
        self.runtime = MockRuntime()
        self.runtime.publish = Mock()
        self.poll_data = {
            'display_name': 'My Poll',
            'question': 'What is your favorite color?',
            'answers': [
                ['R', {'label': 'Red', 'img': None}],
                ['B', {'label': 'Blue', 'img': None}],
                ['G', {'label': 'Green', 'img': None}],
                ['O', {'label': 'Other', 'img': None}],
            ],
            'submissions_count': 5,
            'max_submissions': 1,
            'private_results': False,
            'feedback': 'My Feedback',
        }
        self.poll_block = PollBlock(
            self.runtime,
            DictFieldData(self.poll_data),
            Mock(usage_id='block-v1:org+course+run+type@poll+block@poll1'),
        )

    def test_get_results_strips_stored_xss(self):
        self.poll_block.question = '<script>alert("q")</script>'
        self.poll_block.feedback = '[x](javascript:alert(1))'
        self.poll_data['answers'] = [
            ['R', {'label': '<img src=x onerror=alert(1)>', 'img': None}],
        ]
        self.poll_block.answers = self.poll_data['answers']
        self.poll_block.private_results = False
        self.poll_block.choice = ['R']

        response = self.poll_block.get_results({})

        self.assertNotIn('script', response['question'].lower())
        self.assertNotIn('javascript:', response['feedback'].lower())
        self.assertNotIn('onerror', response['tally'][0]['answer'].lower())

    def test_student_view_data(self):
        """
        Test the student_view_data results.
        """
        expected_poll_data = {
            'question': self.poll_data['question'],
            'answers': self.poll_data['answers'],
            'max_submissions': self.poll_data['max_submissions'],
            'private_results': self.poll_data['private_results'],
            'multiple_choices': False,
            'feedback': self.poll_data['feedback'],
        }

        student_view_data = self.poll_block.student_view_data()
        self.assertEqual(student_view_data, expected_poll_data)

    def test_student_view_user_state_handler(self):
        """
        Test the student_view_user_state handler results.
        """
        response = json.loads(
            self.poll_block.handle(
                'student_view_user_state',
                make_request('', method='GET')
            ).body.decode('utf-8')
        )
        self.assertEqual(response, {u'choice': [], u'submissions_count': 5})

    def _get_user_state(self):
        return json.loads(
            self.poll_block.handle(
                'student_view_user_state',
                make_request('', method='GET')
            ).body.decode('utf-8')
        )

    def test_student_view_user_state_hides_tally_from_unauthorized(self):
        self.poll_block.tally = {'R': 2, 'B': 0, 'G': 0, 'O': 0}
        self.poll_block.tally_count = 2
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            self.poll_block.private_results = True
            self.poll_block.choice = ['R']
            self.assertNotIn('tally', self._get_user_state())
            self.assertNotIn('tally_count', self._get_user_state())
            self.poll_block.private_results = False
            self.poll_block.choice = []
            self.assertNotIn('tally', self._get_user_state())

    def test_student_view_user_state_includes_tally_when_authorized(self):
        self.poll_block.tally = {'R': 2, 'B': 0, 'G': 0, 'O': 0}
        self.poll_block.tally_count = 2
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            self.poll_block.private_results = False
            self.poll_block.choice = ['R']
            state = self._get_user_state()
        self.assertEqual(state['tally'], {'R': 2, 'B': 0, 'G': 0, 'O': 0})
        self.assertEqual(state['tally_count'], 2)
        with patch.object(self.poll_block, 'can_view_private_results', return_value=True):
            self.poll_block.private_results = True
            self.poll_block.choice = []
            self.assertIn('tally', self._get_user_state())

    def _vote(self, payload):
        return json.loads(
            self.poll_block.handle('vote', make_request(json.dumps(payload))).body.decode('utf-8')
        )

    def test_vote_error_reports_can_vote_false_for_public_revote(self):
        self.poll_block.private_results = False
        self.poll_block.choice = ['R']
        result = self._vote({'choice': 'B'})
        self.assertFalse(result['success'])
        self.assertIs(result['can_vote'], False)

    def test_vote_error_reports_can_vote_false_when_exhausted(self):
        self.poll_block.private_results = True
        self.poll_block.max_submissions = 2
        self.poll_block.choice = ['R']
        self.poll_block.submissions_count = 2
        result = self._vote({'choice': 'B'})
        self.assertFalse(result['success'])
        self.assertIs(result['can_vote'], False)

    def test_vote_validation_errors_report_can_vote_true_when_not_exhausted(self):
        self.poll_block.submissions_count = 0
        for payload in ({}, {'choice': 'nope'}):
            result = self._vote(payload)
            self.assertFalse(result['success'])
            self.assertIs(result['can_vote'], True)

    def test_list_or_string_accepts_text(self):
        """Legacy scalar choices remain readable on Python 2 and Python 3."""
        self.assertEqual(['R'], ListOrString().from_json('R'))

    def test_clean_tally_removes_unknown_answers(self):
        """Cleaning a tally may delete keys while iterating on Python 3."""
        self.poll_block.tally = {'R': 1, 'removed': 2}
        self.poll_block.clean_tally()
        self.assertEqual({'R': 1, 'B': 0, 'G': 0, 'O': 0}, self.poll_block.tally)

    def test_prepare_data_returns_list(self):
        """CSV export rows are a concrete list rather than a Python 3 view."""
        student = Mock(id=1, username='student', email='student@example.com')
        state = Mock(
            student=student,
            state='{"choice": ["R"]}',
            modified=datetime(2020, 1, 2, 3, 4, 5),
        )
        with patch.object(self.poll_block, 'student_module_queryset', return_value=[state]):
            rows = self.poll_block.prepare_data()

        self.assertIsInstance(rows, list)
        self.assertEqual(rows[1][-1], 'Red')

    def test_clear_student_state_rebuilds_tally_excluding_user(self):
        """Staff delete recounts remaining StudentModules into the shared tally."""
        cleared_user = Mock(id=7)
        remaining = Mock(state=json.dumps({'choice': ['B']}))
        modules = Mock()
        modules.exclude.return_value = modules
        modules.iterator.return_value = [remaining]
        student_module_model = Mock()
        student_module_model.objects.filter.return_value = modules

        with _lms_import_patches(
            student_module_model,
            Mock(return_value=cleared_user),
        ), patch.object(PollBase, '_update_user_state_summary') as mock_update_summary:
            self.poll_block.clear_student_state(
                user_id='anon-7',
                course_id='course-v1:org+course+run',
                item_id='block-v1:org+course+run+type@poll+block@poll1',
                requesting_user_id='anon-staff',
            )

        modules.exclude.assert_called_once_with(student_id=cleared_user.id)
        saved = {
            call.args[1]: call.args[2](None)
            for call in mock_update_summary.call_args_list
        }
        self.assertEqual(saved['tally'], {'R': 0, 'B': 1, 'G': 0, 'O': 0})
        self.assertEqual(saved['tally_count'], 1)

    def _get_results(self):
        return json.loads(
            self.poll_block.handle('get_results', make_request('{}')).body.decode('utf-8')
        )

    def test_get_results_private_learner_denied(self):
        """Private learners never receive tallies, even after voting."""
        self.poll_block.private_results = True
        self.poll_block.choice = ['R']
        self.poll_block.submissions_count = 1
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            response = self._get_results()
        self.assertFalse(response['authorized'])
        self.assertFalse(response['show_hide_results'])
        self.assertEqual(response['tally'], {})
        self.assertIsNone(response['total'])
        self.assertFalse(response['plural'])

    def test_get_results_public_learner_before_vote_denied(self):
        """Public tallies must not be available before the learner votes."""
        self.poll_block.private_results = False
        self.poll_block.choice = []
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            response = self._get_results()
        self.assertFalse(response['authorized'])
        self.assertFalse(response['show_hide_results'])
        self.assertEqual(response['tally'], {})

    def test_get_results_public_learner_after_vote_allowed(self):
        self.poll_block.private_results = False
        self.poll_block.choice = ['R']
        self.poll_block.submissions_count = 1
        self.poll_block.tally = {'R': 1, 'B': 0, 'G': 0, 'O': 0}
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            response = self._get_results()
        self.assertTrue(response['authorized'])
        self.assertTrue(response['show_hide_results'])
        self.assertIsNotNone(response['total'])
        self.assertTrue(response['tally'])

    def test_get_results_staff_private_allowed(self):
        self.poll_block.private_results = True
        self.poll_block.choice = []
        self.poll_block.tally = {'R': 2, 'B': 0, 'G': 0, 'O': 0}
        with patch.object(self.poll_block, 'can_view_private_results', return_value=True):
            response = self._get_results()
        self.assertTrue(response['authorized'])
        self.assertTrue(response['show_hide_results'])
        self.assertEqual(response['total'], 2)

    def test_get_results_staff_public_before_vote_allowed(self):
        self.poll_block.private_results = False
        self.poll_block.choice = []
        self.poll_block.tally = {'R': 3, 'B': 0, 'G': 0, 'O': 0}
        with patch.object(self.poll_block, 'can_view_private_results', return_value=True):
            response = self._get_results()
        self.assertTrue(response['authorized'])
        self.assertTrue(response['show_hide_results'])

    def test_show_view_results_button_rules(self):
        self.poll_block.private_results = True
        self.poll_block.choice = ['R']
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            self.assertFalse(self.poll_block.show_view_results_button())
        with patch.object(self.poll_block, 'can_view_private_results', return_value=True):
            self.assertTrue(self.poll_block.show_view_results_button())

        self.poll_block.private_results = False
        self.poll_block.choice = []
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            self.assertFalse(self.poll_block.show_view_results_button())
        self.poll_block.choice = ['B']
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            self.assertTrue(self.poll_block.show_view_results_button())

    def test_get_translation_content_skips_identity_catalog(self):
        """Identity tip catalogs must not overwrite platform djangojs gettext."""
        with patch('poll.poll.utils.translation.get_language', return_value='en'), patch.object(
            self.poll_block,
            'resource_string',
            return_value='/* gettext identity library */\n',
        ) as mock_resource:
            self.assertEqual(self.poll_block.get_translation_content(), '')
            mock_resource.assert_called_once_with('public/js/translations/en/textjs.js')

    def test_get_translation_content_returns_real_catalog(self):
        catalog = '(function(global){ global.PollXBlockI18N = {}; }(this));'
        with patch('poll.poll.utils.translation.get_language', return_value='fr'), patch.object(
            self.poll_block,
            'resource_string',
            return_value=catalog,
        ):
            self.assertEqual(self.poll_block.get_translation_content(), catalog)

    def test_csv_download_forbidden_for_non_staff(self):
        with patch.object(self.poll_block, 'can_view_private_results', return_value=False):
            response = self.poll_block.handle('csv_download', make_request('', method='GET'))
        self.assertEqual(response.status_code, 403)

    def test_csv_download_not_found_without_filename(self):
        self.poll_block.last_export_result = {'error': None}
        with patch.object(self.poll_block, 'can_view_private_results', return_value=True), patch.object(
            self.poll_block, 'check_pending_export'
        ):
            response = self.poll_block.handle('csv_download', make_request('', method='GET'))
        self.assertEqual(response.status_code, 404)

    def test_csv_download_streams_report(self):
        self.poll_block.last_export_result = {'report_filename': 'poll.csv'}
        self.poll_block.scope_ids = Mock(usage_id=Mock(course_key='course-v1:org+course+run'))
        report_file = Mock()
        report_file.__enter__ = Mock(return_value=report_file)
        report_file.__exit__ = Mock(return_value=False)
        report_file.read.return_value = b'user,answer\n'
        storage = Mock()
        storage.exists.return_value = True
        storage.open.return_value = report_file
        report_store = Mock(storage=storage, path_to=Mock(return_value='path/poll.csv'))
        report_store_cls = Mock(from_config=Mock(return_value=report_store))
        instructor_task_models = Mock(ReportStore=report_store_cls)

        with patch.object(self.poll_block, 'can_view_private_results', return_value=True), patch.object(
            self.poll_block, 'check_pending_export'
        ), patch.dict(sys.modules, {
            'lms': Mock(),
            'lms.djangoapps': Mock(),
            'lms.djangoapps.instructor_task': Mock(models=instructor_task_models),
            'lms.djangoapps.instructor_task.models': instructor_task_models,
        }):
            response = self.poll_block.handle('csv_download', make_request('', method='GET'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.body, b'user,answer\n')
        self.assertIn('poll.csv', response.content_disposition)


class TestSurveyBlock(unittest.TestCase):
    """
    Tests for XBlock Survey.
    """
    def setUp(self):
        """
        Test case setup
        """
        super(TestSurveyBlock, self).setUp()
        self.runtime = MockRuntime()
        self.runtime.publish = Mock()
        self.survery_data = {
            'display_name': 'My Survey',
            'questions': [
                ['enjoy', {'label': 'Are you enjoying the course?', 'img': None}],
                ['recommend', {'label': 'Would you recommend this course to your friends?', 'img': None}],
                ['learn', {'label': 'Do you think you will learn a lot?', 'img': None}]
            ],
            'answers': [
                ['Y', 'Yes'],
                ['N', 'No'],
                ['M', 'Maybe']
            ],
            'submissions_count': 5,
            'max_submissions': 1,
            'private_results': False,
            'feedback': 'My Feedback',
            'block_name': 'My Block Name',
        }
        self.survey_block = SurveyBlock(
            self.runtime,
            DictFieldData(self.survery_data),
            Mock(usage_id='block-v1:org+course+run+type@survey+block@survey1'),
        )

    def test_student_view_data(self):
        """
        Test the student_view_data results.
        """
        expected_survery_data = {
            'questions': self.survery_data['questions'],
            'answers': self.survery_data['answers'],
            'max_submissions': self.survery_data['max_submissions'],
            'private_results': self.survery_data['private_results'],
            'feedback': self.survery_data['feedback'],
            'block_name': self.survery_data['block_name'],
        }

        student_view_data = self.survey_block.student_view_data()
        self.assertEqual(student_view_data, expected_survery_data)

    def test_student_view_user_state_handler(self):
        """
        Test the student_view_user_state handler results.
        """
        response = json.loads(
            self.survey_block.handle(
                'student_view_user_state',
                make_request('', method='GET')
            ).body
        )
        self.assertEqual(response, {u'choices': None, u'submissions_count': 5})

    def _get_user_state(self):
        return json.loads(
            self.survey_block.handle(
                'student_view_user_state',
                make_request('', method='GET')
            ).body.decode('utf-8')
        )

    def test_student_view_user_state_hides_tally_from_unauthorized(self):
        with patch.object(self.survey_block, 'can_view_private_results', return_value=False):
            self.survey_block.private_results = True
            self.assertNotIn('tally', self._get_user_state())
            self.survey_block.private_results = False
            self.assertNotIn('tally', self._get_user_state())

    def test_student_view_user_state_includes_tally_when_authorized(self):
        answers = {'enjoy': 'Y', 'recommend': 'N', 'learn': 'M'}
        with patch.object(self.survey_block, 'can_view_private_results', return_value=False):
            self.survey_block.private_results = False
            self.survey_block.choices = answers
            self.assertIn('tally', self._get_user_state())
        with patch.object(self.survey_block, 'can_view_private_results', return_value=True):
            self.survey_block.private_results = True
            self.survey_block.choices = {}
            self.assertIn('tally', self._get_user_state())

    def _vote(self, payload):
        return json.loads(
            self.survey_block.handle('vote', make_request(json.dumps(payload))).body.decode('utf-8')
        )

    def test_vote_error_reports_can_vote_false_for_public_revote(self):
        self.survey_block.private_results = False
        self.survey_block.choices = {'enjoy': 'Y', 'recommend': 'N', 'learn': 'M'}
        self.survey_block.submissions_count = 0
        result = self._vote({'enjoy': 'N', 'recommend': 'N', 'learn': 'N'})
        self.assertFalse(result['success'])
        self.assertIs(result['can_vote'], False)

    def test_vote_validation_error_reports_can_vote_true_when_not_exhausted(self):
        self.survey_block.submissions_count = 0
        result = self._vote({'enjoy': 'Y'})
        self.assertFalse(result['success'])
        self.assertIs(result['can_vote'], True)

    def test_clear_student_state_rebuilds_tally_excluding_user(self):
        """Staff delete recounts remaining survey choices into the shared tally."""
        cleared_user = Mock(id=11)
        remaining = Mock(state=json.dumps({
            'choices': {'enjoy': 'Y', 'recommend': 'N', 'learn': 'M'},
        }))
        modules = Mock()
        modules.exclude.return_value = modules
        modules.iterator.return_value = [remaining]
        student_module_model = Mock()
        student_module_model.objects.filter.return_value = modules

        with _lms_import_patches(
            student_module_model,
            Mock(return_value=cleared_user),
        ), patch.object(PollBase, '_update_user_state_summary') as mock_update_summary:
            self.survey_block.clear_student_state(
                user_id='anon-11',
                course_id='course-v1:org+course+run',
                item_id='block-v1:org+course+run+type@survey+block@survey1',
                requesting_user_id='anon-staff',
            )

        modules.exclude.assert_called_once_with(student_id=cleared_user.id)
        saved_tally = mock_update_summary.call_args.args[2](None)
        self.assertEqual(
            saved_tally,
            {
                'enjoy': {'Y': 1, 'N': 0, 'M': 0},
                'recommend': {'Y': 0, 'N': 1, 'M': 0},
                'learn': {'Y': 0, 'N': 0, 'M': 1},
            },
        )

    def _get_results(self):
        return json.loads(
            self.survey_block.handle('get_results', make_request('{}')).body.decode('utf-8')
        )

    def test_get_results_private_learner_denied(self):
        self.survey_block.private_results = True
        self.survey_block.choices = {'enjoy': 'Y', 'recommend': 'N', 'learn': 'M'}
        self.survey_block.submissions_count = 1
        with patch.object(self.survey_block, 'can_view_private_results', return_value=False):
            response = self._get_results()
        self.assertFalse(response['authorized'])
        self.assertFalse(response['show_hide_results'])
        self.assertEqual(response['tally'], {})
        self.assertIsNone(response['total'])

    def test_get_results_public_learner_before_vote_denied(self):
        self.survey_block.private_results = False
        self.survey_block.choices = None
        with patch.object(self.survey_block, 'can_view_private_results', return_value=False):
            response = self._get_results()
        self.assertFalse(response['authorized'])
        self.assertFalse(response['show_hide_results'])

    def test_get_results_public_learner_after_vote_allowed(self):
        self.survey_block.private_results = False
        self.survey_block.choices = {'enjoy': 'Y', 'recommend': 'N', 'learn': 'M'}
        self.survey_block.submissions_count = 1
        with patch.object(self.survey_block, 'can_view_private_results', return_value=False):
            response = self._get_results()
        self.assertTrue(response['authorized'])
        self.assertTrue(response['show_hide_results'])
        self.assertIsNotNone(response['total'])

    def test_get_results_staff_private_allowed(self):
        self.survey_block.private_results = True
        self.survey_block.choices = None
        with patch.object(self.survey_block, 'can_view_private_results', return_value=True):
            response = self._get_results()
        self.assertTrue(response['authorized'])
        self.assertTrue(response['show_hide_results'])
