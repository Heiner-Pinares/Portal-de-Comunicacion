"""
Importa la Matriz de Comunicación oficial desde su Excel.

    python manage.py importar_matriz "GFAC-MAT-003 Matriz de Comunicación v2.xlsx"

Sin ruta, busca un archivo GFAC-MAT-*.xlsx en la carpeta del proyecto.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from comunicaciones.importar import importar_matriz


def buscar_excel():
    candidatos = sorted(Path(settings.BASE_DIR).glob("GFAC-MAT-*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    return candidatos[0] if candidatos else None


class Command(BaseCommand):
    help = "Importa la Matriz de Comunicación GFAC-MAT-003 desde el Excel oficial."

    def add_arguments(self, parser):
        parser.add_argument("ruta", nargs="?", help="Ruta del Excel de la matriz")

    def handle(self, *args, **opts):
        ruta = Path(opts["ruta"]) if opts["ruta"] else buscar_excel()
        if not ruta or not ruta.exists():
            raise CommandError("No encontré el Excel de la matriz. Indica la ruta: importar_matriz \"archivo.xlsx\"")
        r = importar_matriz(ruta)
        d = r["datos"]
        self.stdout.write(self.style.SUCCESS(
            f"{d.codigo} versión {d.version} importada desde «{ruta.name}»: "
            f"{r['actualizados']} temas actualizados, {r['nuevos']} nuevos, {len(d.medios)} medios en la leyenda."))
