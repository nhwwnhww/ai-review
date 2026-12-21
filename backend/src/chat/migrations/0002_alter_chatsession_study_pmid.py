# Generated manually for Django 4.2.16

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('chat', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='chatsession',
            name='study_pmid',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
