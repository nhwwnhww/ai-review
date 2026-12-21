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
