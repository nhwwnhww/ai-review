"""Create a local account and a small synthetic review without resetting work."""

import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from account.models import User
from ai_review.llm import DEFAULT_LLM_MODEL
from review.models import Corpus, Review, MasterPromptConfig


class Command(BaseCommand):
    help = 'Create the local development account and a two-page synthetic review.'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG or os.environ.get('LOCAL_EMAIL_MODE') != 'console':
            raise CommandError('Demo seeding is only enabled in the local development setup.')
        username = os.environ['LOCAL_DEMO_USERNAME']
        password = os.environ['LOCAL_DEMO_PASSWORD']
        user, created = User.objects.get_or_create(
            username=username, defaults={'email': 'localdemo@example.test'},
        )
        if created:
            user.set_password(password)
            user.save(update_fields=['password'])
        if Review.objects.filter(user=user, name='Local demo - synthetic studies').exists():
            self.stdout.write('Local demo already exists; saved decisions were preserved.')
            return

        studies = [
            {'pmid': str(99000001 + index),
             'title': f'Local demo study {index + 1}: ' + title,
             'abstract': abstract,
             'authors': 'AiReview local demonstration',
             'user_feedback': None, 'pre_response': None, 'post_response': None,
             'co_rating': None}
            for index, (title, abstract) in enumerate([
                ('Exercise intervention', 'Synthetic example: a randomized exercise intervention in adults. This is not a real publication.'),
                ('Editorial commentary', 'Synthetic example: an editorial with no trial participants. This is not a real publication.'),
                ('Remote follow-up', 'Synthetic example: a randomized trial with remote outcome assessment in adults. This is not a real publication.'),
                ('Laboratory experiment', 'Synthetic example: a laboratory study without human participants. This is not a real publication.'),
            ])
        ]
        corpus = Corpus.objects.create(user=user, status='active', pmids=[s['pmid'] for s in studies])
        root = Path(settings.MOUNT_CORPUS_PATH) / f'u{user.id:05d}' / 'corpus' / f'c{corpus.id:05d}'
        upload = root / 'upload'
        upload.mkdir(parents=True, exist_ok=True)
        (upload / 'local-demo.nbib').write_text(''.join(
            f"PMID- {s['pmid']}\nTI  - {s['title']}\nAB  - {s['abstract']}\n\n" for s in studies
        ))
        (root / 'corpus.json').write_text(json.dumps(studies))
        corpus.real_corpus_path = str(root)
        corpus.save(update_fields=['real_corpus_path'])
        review = Review.objects.create(
            user=user, corpus=corpus, name='Local demo - synthetic studies',
            screening_status='not_start', structure_type='page_based',
            show_docs_per_page=2, current_screening_page=1,
            pipeline_type='co-only', llm_interaction_level=False,
            inclusion_criteria='Include randomized trials in adults; exclude editorials and laboratory-only studies.',
            screening_pages={'pages': [
                {'page_index': 0, 'studies': studies[:2]},
                {'page_index': 1, 'studies': studies[2:]},
            ]}, include_docs=[], exclude_docs=[], pos_at_waiting_queue=0,
            llm_parameters={'model_name': DEFAULT_LLM_MODEL, 'temperature': 0,
                            'max_tokens': 512, 'streaming': False, 'response_format': 'text'},
        )
        MasterPromptConfig.ensure_prompts_exist(user, review)
        self.stdout.write(f'Created synthetic local demo review {review.id} for {username}.')
