from django.db import migrations, models


def agregar_teams(apps, schema_editor):
    Medio = apps.get_model("comunicaciones", "Medio")
    Medio.objects.using(schema_editor.connection.alias).get_or_create(
        codigo="TEAMS",
        defaults={
            "nombre": "Microsoft Teams",
            "nombre_corto": "Teams",
            "descripcion": "Publica una tarjeta en el canal o chat asignado al grupo.",
            "automatico": True,
            "orden": 4,
        },
    )


class Migration(migrations.Migration):
    dependencies = [("comunicaciones", "0008_alter_comunicacion_audiencia_and_more")]

    operations = [
        migrations.AlterField(
            model_name="medio",
            name="codigo",
            field=models.CharField(choices=[
                ("LANDING", "Landing page (SharePoint)"), ("CORREO", "Correo electrónico"),
                ("WHATSAPP", "WhatsApp corporativo"), ("TEAMS", "Microsoft Teams"),
            ], max_length=20, unique=True),
        ),
        migrations.AlterField(
            model_name="visualizacion",
            name="origen",
            field=models.CharField(choices=[
                ("PORTAL", "Portal"), ("CORREO", "Correo"), ("WHATSAPP", "WhatsApp"), ("LANDING", "Landing"),
                ("TEAMS", "Teams"),
            ], default="PORTAL", help_text="Por dónde llegó la primera vez", max_length=10),
        ),
        # Conservar los envíos históricos al revertir los cambios de esquema.
        migrations.RunPython(agregar_teams, migrations.RunPython.noop),
    ]
