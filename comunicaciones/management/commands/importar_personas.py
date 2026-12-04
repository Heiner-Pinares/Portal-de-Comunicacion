"""
Importa las personas de la gerencia desde el Excel de puestos.

    python manage.py importar_personas "..\\Puestos Claro_Diciembre 2026.xlsx"

Sin ruta, busca un archivo «Puestos*.xlsx» en la carpeta del proyecto o en la carpeta de arriba.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from comunicaciones.importar_personas import importar_personas


def buscar_puestos():
    base = Path(settings.BASE_DIR)
    candidatos = list(base.glob("Puestos*.xlsx")) + list(base.parent.glob("Puestos*.xlsx"))
    candidatos = [c for c in candidatos if not c.name.startswith("~$")]  # archivos temporales de Excel abierto
    return max(candidatos, key=lambda p: p.stat().st_mtime) if candidatos else None


class Command(BaseCommand):
    help = "Importa las personas de la gerencia desde el Excel de puestos."

    def add_arguments(self, parser):
        parser.add_argument("ruta", nargs="?", help="Ruta del Excel de puestos")
        parser.add_argument("--no-desactivar", action="store_true",
                            help="No desactiva a quienes ya no aparecen en el Excel")

    def handle(self, *args, **opts):
        ruta = Path(opts["ruta"]) if opts["ruta"] else buscar_puestos()
        if not ruta or not ruta.exists():
            raise CommandError("No encontré el Excel de puestos. Indica la ruta: importar_personas \"archivo.xlsx\"")
        r = importar_personas(ruta, desactivar_ausentes=not opts["no_desactivar"])
        self.stdout.write(self.style.SUCCESS(
            f"Personas importadas desde «{ruta.name}»: {r['total']} en total ({r['nuevos']} nuevas, "
            f"{r['actualizados']} actualizadas, {r['desactivados']} desactivadas)."))
        self.stdout.write(f"Jefaturas ({len(r['jefaturas'])}): " + "; ".join(r["jefaturas"]))
        self.stdout.write("Administran el portal: " + ("; ".join(r["administradoras"]) or "nadie"))
        if settings.AD_ENABLED:
            self.stdout.write(f"Cuentas nuevas: {r['cuentas_nuevas']} (código corporativo; contraseña validada por AD)")
        else:
            self.stdout.write(f"Cuentas nuevas: {r['cuentas_nuevas']} (usuario nombre.apellido, contraseña su código C)")
