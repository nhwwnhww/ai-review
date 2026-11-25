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
