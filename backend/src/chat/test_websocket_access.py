from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings
from rest_framework.authtoken.models import Token

from account.models import User
from ai_review.asgi import application
from review.models import Corpus, Review


@override_settings(CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}})
class ChatAccessTests(TransactionTestCase):
    def test_chat_requires_token_and_review_owner(self):
        owner = User.objects.create_user('owner', 'owner@example.test')
        other = User.objects.create_user('other', 'other@example.test')
        owner_token = Token.objects.create(user=owner)
        other_token = Token.objects.create(user=other)
        corpus = Corpus.objects.create(user=owner, status='active')
        review = Review.objects.create(user=owner, corpus=corpus, name='Test', pos_at_waiting_queue=0)

        async def connect(user_id, token=None):
            protocols = ['aireview.chat', f'auth.{token}'] if token else []
            url = f'/ws/chat/{user_id}/{review.id}/'
            socket = WebsocketCommunicator(application, url, subprotocols=protocols)
            connected, protocol = await socket.connect()
            await socket.disconnect()
            return connected, protocol

        with (
            patch('chat.views.ChatConsumer.get_study_context', return_value=({}, {}, None)),
            patch('chat.views.ChatConsumer.get_or_create_session', return_value=None),
            patch('chat.views.create_chat_model'),
        ):
            self.assertFalse(async_to_sync(connect)(owner.id)[0])
            self.assertFalse(async_to_sync(connect)(owner.id, 'invalid')[0])
            self.assertFalse(async_to_sync(connect)(owner.id, other_token.key)[0])
            self.assertFalse(async_to_sync(connect)(other.id, other_token.key)[0])
            self.assertEqual(async_to_sync(connect)(owner.id, owner_token.key), (True, 'aireview.chat'))


class ChatStudyContextTests(TransactionTestCase):
    def _make_study_centric_review(self):
        from types import SimpleNamespace
        return SimpleNamespace(
            id=1,
            structure_type='study_centric',
            show_docs_per_page=2,
            ranking_method='alphabetic',
            sorting_config={'sort_direction': 'asc'},
            inclusion_criteria='Adults only',
            llm_parameters={'model_name': 'gpt-4o'},
            screening_pages={
                'studies': [
                    {'pmid': '100', 'title': 'Delta', 'abstract': 'Abs D', 'authors': 'D'},
                    {'pmid': '101', 'title': 'Alpha', 'abstract': 'Abs A', 'authors': 'A'},
                    {'pmid': '102', 'title': 'Charlie', 'abstract': 'Abs C', 'authors': 'C'},
                    {'pmid': '103', 'title': 'Bravo', 'abstract': 'Abs B', 'authors': 'B'},
                ]
            },
        )

    def test_study_centric_resolves_by_pmid(self):
        from chat.views import ChatConsumer
        consumer = ChatConsumer()
        review = self._make_study_centric_review()

        with patch('review.models.Review.objects.get', return_value=review):
            context, llm_config, pmid = async_to_sync(consumer.get_study_context)(
                review_id=1, user_id=1, page_index=1, study_index=1, pmid='100'
            )

        self.assertEqual(pmid, '100')
        self.assertEqual(context['title'], 'Delta')
        self.assertEqual(llm_config, {'model_name': 'gpt-4o'})

    def test_study_centric_falls_back_to_paginated_page_and_study_index(self):
        from chat.views import ChatConsumer
        consumer = ChatConsumer()
        review = self._make_study_centric_review()

        # Sorted alphabetically with page_size=2:
        # page 0 -> [Alpha (101), Bravo (103)]
        # page 1 -> [Charlie (102), Delta (100)]
        with patch('review.models.Review.objects.get', return_value=review):
            context, _, pmid = async_to_sync(consumer.get_study_context)(
                review_id=1, user_id=1, page_index=1, study_index=1
            )

        self.assertEqual(pmid, '100')
        self.assertEqual(context['title'], 'Delta')

    def test_study_centric_post_review_falls_back_to_stored_order_index(self):
        from chat.views import ChatConsumer
        consumer = ChatConsumer()
        review = self._make_study_centric_review()
        review.screening_status = 'post-review'

        with patch('review.models.Review.objects.get', return_value=review):
            context_0, _, pmid_0 = async_to_sync(consumer.get_study_context)(
                review_id=1, user_id=1, page_index=0, study_index=0
            )
            context_2, _, pmid_2 = async_to_sync(consumer.get_study_context)(
                review_id=1, user_id=1, page_index=0, study_index=2
            )

        self.assertEqual(pmid_0, '100')
        self.assertEqual(context_0['title'], 'Delta')
        self.assertEqual(pmid_2, '102')
        self.assertEqual(context_2['title'], 'Charlie')

    def test_page_based_resolves_by_pmid_and_post_review_flat_index(self):
        from types import SimpleNamespace
        from chat.views import ChatConsumer
        consumer = ChatConsumer()
        review = SimpleNamespace(
            id=2,
            structure_type='page_based',
            screening_status='screening',
            inclusion_criteria='Adults only',
            llm_parameters={'model_name': 'gpt-4o'},
            screening_pages={
                'pages': [
                    {
                        'studies': [
                            {'pmid': '200', 'title': 'Page 0 Study 0', 'abstract': 'A0', 'authors': 'A'},
                            {'pmid': '201', 'title': 'Page 0 Study 1', 'abstract': 'A1', 'authors': 'B'},
                        ]
                    },
                    {
                        'studies': [
                            {'pmid': '202', 'title': 'Page 1 Study 0', 'abstract': 'A2', 'authors': 'C'},
                            {'pmid': '203', 'title': 'Page 1 Study 1', 'abstract': 'A3', 'authors': 'D'},
                        ]
                    },
                ]
            },
        )

        with patch('review.models.Review.objects.get', return_value=review):
            ctx_pmid, _, pmid_res = async_to_sync(consumer.get_study_context)(
                review_id=2, user_id=1, page_index=0, study_index=0, pmid='203'
            )
            ctx_screen, _, pmid_screen = async_to_sync(consumer.get_study_context)(
                review_id=2, user_id=1, page_index=1, study_index=0
            )
            review.screening_status = 'post-review'
            ctx_flat, _, pmid_flat = async_to_sync(consumer.get_study_context)(
                review_id=2, user_id=1, page_index=0, study_index=2
            )

        self.assertEqual(pmid_res, '203')
        self.assertEqual(ctx_pmid['title'], 'Page 1 Study 1')
        self.assertEqual(pmid_screen, '202')
        self.assertEqual(ctx_screen['title'], 'Page 1 Study 0')
        self.assertEqual(pmid_flat, '202')
        self.assertEqual(ctx_flat['title'], 'Page 1 Study 0')
