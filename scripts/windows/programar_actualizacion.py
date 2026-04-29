"""
programar_actualizacion.py — Configura una tarea automática cada 3 días
para mantener los datos siempre actualizados.

Crea una tarea en el Programador de Tareas de Windows que ejecuta
scripts/datos/actualizar_datos.py cada 3 días a las 6:00 AM (hora Perú).

Uso:
    python scripts/windows/programar_actualizacion.py --instalar
    python scripts/windows/programar_actualizacion.py --desinstalar
    python scripts/windows/programar_actualizacion.py --estado
    python scripts/windows/programar_actualizacion.py --ejecutar-ahora
"""

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ══════════════════════════════════════════════
# CONFIGURACIÓN
# ══════════════════════════════════════════════

NOMBRE_TAREA  = "FutbolIA_Actualizacion"

DIR_BASE   = Path(__file__).resolve().parents[2]
PYTHON_EXE = sys.executable
SCRIPT     = DIR_BASE / "scripts" / "datos" / "actualizar_datos.py"
LOG_FILE   = DIR_BASE / "logs" / "actualizacion.log"


def sep(titulo):
    print(f"\n{'═'*55}\n  {titulo}\n{'═'*55}")


# ══════════════════════════════════════════════
# INSTALAR TAREA
# ══════════════════════════════════════════════

# 3 tareas con sus horarios exactos
TAREAS = [
    {"nombre": f"{NOMBRE_TAREA}_Lunes",     "dia": "MON", "hora": "06:00"},
    {"nombre": f"{NOMBRE_TAREA}_Miercoles", "dia": "WED", "hora": "23:00"},
    {"nombre": f"{NOMBRE_TAREA}_Viernes",   "dia": "FRI", "hora": "23:00"},
]


def _xml_tarea(dia: str, hora: str) -> str:
    """Genera el XML para una tarea semanal en un día y hora específicos."""
    dias_completos = {"MON":"Monday","WED":"Wednesday","FRI":"Friday"}
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>FutbolIA - Actualización automática datos fútbol</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{datetime.now().strftime('%Y-%m-%d')}T{hora}:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByWeek>
        <WeeksInterval>1</WeeksInterval>
        <DaysOfWeek>
          <{dias_completos[dia]}/>
        </DaysOfWeek>
      </ScheduleByWeek>
    </CalendarTrigger>
  </Triggers>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{PYTHON_EXE}</Command>
      <Arguments>"{SCRIPT}"</Arguments>
      <WorkingDirectory>{DIR_BASE}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>"""


def instalar():
    sep("INSTALANDO TAREAS AUTOMÁTICAS")
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    exito = 0
    for t in TAREAS:
        xml_path = DIR_BASE / f"tarea_{t['dia']}_temp.xml"
        xml_path.write_text(_xml_tarea(t["dia"], t["hora"]), encoding="utf-16")
        try:
            result = subprocess.run(
                ["schtasks", "/Create", "/TN", t["nombre"],
                 "/XML", str(xml_path), "/F"],
                capture_output=True, text=True
            )
            xml_path.unlink(missing_ok=True)
            if result.returncode == 0:
                dia_es = {"MON":"Lunes","WED":"Miércoles","FRI":"Viernes"}[t["dia"]]
                print(f"  ✅ {dia_es} {t['hora']} → tarea '{t['nombre']}' creada")
                exito += 1
            else:
                print(f"  ❌ Error en {t['nombre']}: {result.stderr.strip()}")
        except FileNotFoundError:
            xml_path.unlink(missing_ok=True)
            print("  ❌ 'schtasks' no encontrado. ¿Estás en Windows?")
            return

    if exito == len(TAREAS):
        print(f"\n  ✅ {exito}/3 tareas instaladas correctamente")
        print(f"  📋 Logs: {LOG_FILE}")
        print(f"  📁 Script: {SCRIPT}")
    else:
        print(f"\n  ⚠️  Solo {exito}/3 tareas instaladas. Ejecuta como Administrador.")


# ══════════════════════════════════════════════
# DESINSTALAR TAREA
# ══════════════════════════════════════════════

def desinstalar():
    sep("DESINSTALANDO TAREAS AUTOMÁTICAS")
    for t in TAREAS:
        try:
            result = subprocess.run(
                ["schtasks", "/Delete", "/TN", t["nombre"], "/F"],
                capture_output=True, text=True
            )
            dia_es = {"MON":"Lunes","WED":"Miércoles","FRI":"Viernes"}[t["dia"]]
            if result.returncode == 0:
                print(f"  ✅ Tarea {dia_es} eliminada")
            else:
                print(f"  ⚠️  Tarea {dia_es} no encontrada")
        except Exception as e:
            print(f"  ❌ Error: {e}")


# ══════════════════════════════════════════════
# VER ESTADO
# ══════════════════════════════════════════════

def estado():
    sep("ESTADO DE LAS TAREAS")
    dias_es = {"MON":"Lunes 06:00","WED":"Miércoles 23:00","FRI":"Viernes 23:00"}
    for t in TAREAS:
        try:
            result = subprocess.run(
                ["schtasks", "/Query", "/TN", t["nombre"], "/FO", "LIST"],
                capture_output=True, text=True
            )
            print(f"\n  📅 {dias_es[t['dia']]}")
            if result.returncode == 0:
                for linea in result.stdout.splitlines():
                    if any(k in linea for k in ("Estado","Próxima","Última","Next","Last","Status")):
                        print(f"     {linea.strip()}")
            else:
                print("     ⚠️  No instalada")
        except Exception as e:
            print(f"  ❌ Error: {e}")

        # Mostrar últimas líneas del log
    try:
        if LOG_FILE.exists():
            print(f"\n  📋 Últimas entradas del log ({LOG_FILE.name}):")
            lineas = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
            for linea in lineas[-15:]:
                if linea.strip():
                    print(f"     {linea}")
        else:
            print("\n  📋 Sin log todavía (aún no se ha ejecutado)")

    except Exception as e:
        print(f"  ❌ Error: {e}")


# ══════════════════════════════════════════════
# EJECUTAR AHORA (manual)
# ══════════════════════════════════════════════

def ejecutar_ahora():
    sep("EJECUTANDO ACTUALIZACIÓN AHORA")
    print("  🚀 Iniciando scripts/datos/actualizar_datos.py...\n")
    try:
        result = subprocess.run(
            [PYTHON_EXE, str(SCRIPT)],
            cwd=str(DIR_BASE)
        )
        if result.returncode == 0:
            print("\n  ✅ Actualización completada")
        else:
            print("\n  ❌ Actualización terminó con errores")
    except Exception as e:
        print(f"  ❌ Error: {e}")


# ══════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Programa la actualización automática de FutbolIA cada 3 días"
    )
    parser.add_argument("--instalar",      action="store_true", help="Instalar tarea automática")
    parser.add_argument("--desinstalar",   action="store_true", help="Eliminar tarea automática")
    parser.add_argument("--estado",        action="store_true", help="Ver estado y últimos logs")
    parser.add_argument("--ejecutar-ahora",action="store_true", help="Ejecutar actualización ahora mismo")
    args = parser.parse_args()

    print("\n⚽ FutbolIA — Programador de Actualizaciones")
    print("   Horario: lunes 06:00, miercoles 23:00 y viernes 23:00 (hora Peru)\n")

    if args.instalar:
        instalar()
    elif args.desinstalar:
        desinstalar()
    elif args.estado:
        estado()
    elif args.ejecutar_ahora:
        ejecutar_ahora()
    else:
        parser.print_help()
        print("""
  Ejemplos:
    python scripts/windows/programar_actualizacion.py --instalar       → activa las 3 tareas
    python scripts/windows/programar_actualizacion.py --estado         → ver próximas ejecuciones
    python scripts/windows/programar_actualizacion.py --ejecutar-ahora → actualizar datos ya
    python scripts/windows/programar_actualizacion.py --desinstalar    → eliminar las 3 tareas

  Horario configurado:
    ✅ Lunes     06:00 AM  (partidos del domingo/lunes)
    ✅ Miércoles 11:00 PM  (partidos de martes/miércoles)
    ✅ Viernes   11:00 PM  (partidos de jueves/viernes)
        """)


if __name__ == "__main__":
    main()
