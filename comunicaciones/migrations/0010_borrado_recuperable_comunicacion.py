from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("comunicaciones", "0009_microsoft_teams"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="comunicacion",
            name="borrada_en",
            field=models.DateTimeField("borrada el", blank=True, null=True),
        ),
        migrations.AddField(
            model_name="comunicacion",
            name="borrada_por",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                to=settings.AUTH_USER_MODEL, verbose_name="borrada por",
            ),
        ),
    ]
