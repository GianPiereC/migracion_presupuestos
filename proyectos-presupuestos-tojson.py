# ============================================
# SCRIPT DE GENERACIÓN DE JSON PARA MIGRACIÓN
# Genera archivos JSON para Proyectos y Presupuestos
# Misma lógica que proyectos,presupuestos.py pero genera JSON en lugar de insertar
# Carga todo en memoria primero
# ============================================

from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Set
from urllib.parse import urlparse
import sys
import json
import os

# ============================================
# CONFIGURACIÓN
# ============================================

MONOLITO_URI = "mongodb+srv://rramos:i6ayjanM0U7KyGwa@cluster0.xinqt.mongodb.net/inacons2?retryWrites=true&w=majority"

#uri actual db cluster propio
MICROSERVICIO_URI="mongodb+srv://piergamer777:Piergamer7.@cluster0.pxshi2d.mongodb.net/presupuestotest"

#uri actual db test 
##MICROSERVICIO_URI="mongodb+srv://rolandoramos2013:2BE9k3fVdQGWS3c5@cluster0.7r1n9nb.mongodb.net/presupuesto_test?retryWrites=true&w=majority"

#MICROSERVICIO_URI = "mongodb+srv://covenderolando_db_user:9GQDM2t066huWgTh@cluster0.fvixtrd.mongodb.net/presupuesto_test?retryWrites=true&w=majority"

def extraer_nombre_db(uri: str) -> str:
    """Extrae el nombre de la base de datos de la URI"""
    try:
        parsed = urlparse(uri)
        path = parsed.path.strip('/')
        if '?' in path:
            path = path.split('?')[0]
        return path if path else 'test'
    except Exception as e:
        print(f"⚠️ Error extrayendo nombre de DB: {e}")
        return 'test'

MONOLITO_DB = extraer_nombre_db(MONOLITO_URI)
MICROSERVICIO_DB = extraer_nombre_db(MICROSERVICIO_URI)

# Directorio donde se guardarán los JSON
DIRECTORIO_JSON = "migrador/json_export"

print(f"📊 Base de datos monolito: {MONOLITO_DB}")
print(f"📊 Base de datos microservicio: {MICROSERVICIO_DB}")
print(f"📁 Directorio de salida: {DIRECTORIO_JSON}\n")

# ============================================
# CONEXIONES CON VALIDACIÓN
# ============================================

print("🔌 Conectando a bases de datos...")
try:
    cliente_monolito = MongoClient(MONOLITO_URI, serverSelectionTimeoutMS=5000)
    db_monolito = cliente_monolito[MONOLITO_DB]
    
    cliente_microservicio = MongoClient(MICROSERVICIO_URI, serverSelectionTimeoutMS=5000)
    db_microservicio = cliente_microservicio[MICROSERVICIO_DB]
    
    # Verificar conexiones
    cliente_monolito.admin.command('ping')
    cliente_microservicio.admin.command('ping')
    print("✅ Conexiones exitosas\n")
except Exception as e:
    print(f"❌ Error de conexión: {e}")
    sys.exit(1)

# ============================================
# FUNCIONES DE UTILIDAD
# ============================================

def obtener_fecha_actual() -> str:
    """Retorna fecha actual en formato ISO"""
    return datetime.now().isoformat()

def convertir_objectid_a_mongo_json(obj):
    """Convierte ObjectId al formato extendido de MongoDB JSON para mongoimport"""
    if isinstance(obj, ObjectId):
        return {"$oid": str(obj)}
    elif isinstance(obj, dict):
        return {k: convertir_objectid_a_mongo_json(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [convertir_objectid_a_mongo_json(item) for item in obj]
    return obj

def validar_proyecto(proyecto: dict, proyectos_existentes: Set[str]) -> Tuple[bool, str]:
    """Valida que un proyecto tenga todos los campos requeridos"""
    campos_requeridos = [
        'id_proyecto', 'id_usuario', 'id_infraestructura', 
        'nombre_proyecto', 'id_departamento', 'id_provincia', 
        'id_distrito', 'estado', 'fecha_creacion', 'cliente', 
        'empresa', 'plazo', 'ppto_base', 'ppto_oferta'
    ]
    
    for campo in campos_requeridos:
        if campo not in proyecto:
            return False, f"Campo faltante: {campo}"
        if proyecto[campo] is None:
            return False, f"Campo nulo: {campo}"
    
    if not proyecto['id_proyecto'].startswith('PRY'):
        return False, f"ID de proyecto inválido: {proyecto['id_proyecto']}"
    
    if proyecto['id_proyecto'] in proyectos_existentes:
        return False, f"Proyecto ya existe: {proyecto['id_proyecto']}"
    
    return True, "OK"

def validar_presupuesto(presupuesto: dict, proyectos_existentes: Set[str]) -> Tuple[bool, str]:
    """Valida que un presupuesto tenga todos los campos requeridos"""
    campos_requeridos = [
        'id_presupuesto', 'id_proyecto', 'nombre_presupuesto', 
        'fecha_creacion'
    ]
    
    for campo in campos_requeridos:
        if campo not in presupuesto:
            return False, f"Campo faltante: {campo}"
        if presupuesto[campo] is None:
            return False, f"Campo nulo: {campo}"
    
    if not presupuesto['id_presupuesto'].startswith('PTO'):
        return False, f"ID de presupuesto inválido: {presupuesto['id_presupuesto']}"
    
    if presupuesto['id_proyecto'] not in proyectos_existentes:
        return False, f"Proyecto no existe: {presupuesto['id_proyecto']}"
    
    return True, "OK"

# ============================================
# CARGAR DATOS EN MEMORIA
# ============================================

def cargar_proyectos_existentes() -> Set[str]:
    """Carga todos los IDs de proyectos existentes en memoria"""
    try:
        proyectos = list(db_microservicio["proyectos"].find({}, {"id_proyecto": 1}))
        ids = {p["id_proyecto"] for p in proyectos}
        print(f"✅ Cargados {len(ids)} proyectos existentes en memoria")
        return ids
    except Exception as e:
        print(f"⚠️ Error cargando proyectos existentes: {e}")
        return set()

def cargar_proyectos_monolito() -> List[Dict]:
    """Carga todos los proyectos del monolito en memoria"""
    try:
        proyectos = list(db_monolito["proyecto"].find({}))
        print(f"✅ Cargados {len(proyectos)} proyectos del monolito en memoria")
        return proyectos
    except Exception as e:
        print(f"⚠️ Error cargando proyectos del monolito: {e}")
        return []

def cargar_presupuestos_monolito() -> List[Dict]:
    """Carga todos los presupuestos del monolito en memoria"""
    try:
        presupuestos = list(db_monolito["presupuesto"].find({}))
        print(f"✅ Cargados {len(presupuestos)} presupuestos del monolito en memoria")
        return presupuestos
    except Exception as e:
        print(f"⚠️ Error cargando presupuestos del monolito: {e}")
        return []

def obtener_max_id_presupuesto(ids_originales_monolito: Set[str]) -> int:
    """Obtiene el máximo ID de presupuesto para generar hijos"""
    max_numero = 0
    for id_presupuesto in ids_originales_monolito:
        if id_presupuesto.startswith("PTO"):
            try:
                numero = int(id_presupuesto.replace("PTO", ""))
                if numero > max_numero:
                    max_numero = numero
            except:
                continue
    return max_numero

# ============================================
# GENERAR JSON DE PROYECTOS
# ============================================

def preparar_proyectos_para_json(proyectos: List[Dict], proyectos_existentes: Set[str]) -> Tuple[List[Dict], List[str]]:
    """Prepara proyectos para exportar a JSON"""
    proyectos_preparados = []
    errores = []
    
    for proyecto in proyectos:
        try:
            id_proyecto = proyecto.get("id_proyecto")
            
            es_valido, mensaje = validar_proyecto(proyecto, proyectos_existentes)
            if not es_valido:
                errores.append(f"Proyecto {id_proyecto}: {mensaje}")
                continue
            
            # Preservar _id original si existe, sino generar uno nuevo
            id_mongo_original = proyecto.get("_id")
            if not id_mongo_original:
                id_mongo_original = ObjectId()
            
            proyecto_destino = {
                "_id": id_mongo_original,
                "id_proyecto": proyecto["id_proyecto"],
                "id_usuario": proyecto["id_usuario"],
                "id_infraestructura": proyecto["id_infraestructura"],
                "nombre_proyecto": proyecto["nombre_proyecto"],
                "id_departamento": proyecto["id_departamento"],
                "id_provincia": proyecto["id_provincia"],
                "id_distrito": proyecto["id_distrito"],
                "id_localidad": proyecto.get("id_localidad"),
                "total_proyecto": proyecto.get("total_proyecto"),
                "estado": proyecto["estado"],
                "fecha_creacion": proyecto["fecha_creacion"],
                "fecha_ultimo_calculo": proyecto.get("fecha_ultimo_calculo"),
                "cliente": proyecto["cliente"],
                "empresa": proyecto["empresa"],
                "plazo": proyecto["plazo"],
                "ppto_base": proyecto["ppto_base"],
                "ppto_oferta": proyecto["ppto_oferta"],
                "jornada": proyecto.get("jornada", 8)
            }
            
            proyectos_preparados.append(proyecto_destino)
            proyectos_existentes.add(id_proyecto)  # Agregar a existentes para evitar duplicados
            
        except Exception as e:
            errores.append(f"Proyecto {proyecto.get('id_proyecto', 'N/A')}: {str(e)}")
    
    return proyectos_preparados, errores

# ============================================
# GENERAR JSON DE PRESUPUESTOS
# ============================================

def preparar_presupuestos_para_json(
    presupuestos: List[Dict], 
    proyectos_existentes: Set[str],
    ids_originales_monolito: Set[str],
    max_id_presupuesto: int
) -> Tuple[List[Dict], List[str]]:
    """Prepara presupuestos (padre e hijo) para exportar a JSON"""
    presupuestos_preparados = []
    errores = []
    contador_id_grupo = 0
    contador_id_hijo = max_id_presupuesto
    
    for presupuesto in presupuestos:
        try:
            id_presupuesto_original = presupuesto.get("id_presupuesto")
            
            es_valido, mensaje = validar_presupuesto(presupuesto, proyectos_existentes)
            if not es_valido:
                errores.append(f"Presupuesto {id_presupuesto_original}: {mensaje}")
                continue
            
            # Generar id_grupo_version
            contador_id_grupo += 1
            id_grupo_version = f"GRP{str(contador_id_grupo).zfill(10)}"
            
            # Preservar _id original del presupuesto padre si existe
            id_mongo_padre_original = presupuesto.get("_id")
            if not id_mongo_padre_original:
                id_mongo_padre_original = ObjectId()
            
            # CREAR PRESUPUESTO PADRE
            presupuesto_padre = {
                "_id": id_mongo_padre_original,
                "id_presupuesto": id_presupuesto_original,
                "id_proyecto": presupuesto["id_proyecto"],
                "nombre_presupuesto": presupuesto["nombre_presupuesto"],
                "fecha_creacion": presupuesto["fecha_creacion"],
                "costo_directo": 0,
                "monto_igv": 0,
                "monto_utilidad": 0,
                "parcial_presupuesto": 0,
                "total_presupuesto": 0,
                "ppto_base": 0,
                "ppto_oferta": 0,
                "plazo": 0,
                "porcentaje_igv": 18,
                "porcentaje_utilidad": 0,
                "observaciones": presupuesto.get("observaciones", ""),
                "numeracion_presupuesto": presupuesto.get("numeracion_presupuesto"),
                "id_grupo_version": id_grupo_version,
                "fase": "BORRADOR",
                "version": None,
                "es_padre": True,
                "es_activo": False,
                "estado": "borrador",
                "es_inmutable": False,
                "id_presupuesto_meta_vigente": None,
                "version_meta_vigente": None
            }
            
            presupuestos_preparados.append(presupuesto_padre)
            
            # CREAR PRESUPUESTO HIJO v1
            contador_id_hijo += 1
            id_presupuesto_hijo = f"PTO{str(contador_id_hijo).zfill(10)}"
            
            # Para el hijo, generar nuevo _id (es un documento nuevo)
            id_mongo_hijo = ObjectId()
            
            presupuesto_hijo = {
                "_id": id_mongo_hijo,
                "id_presupuesto": id_presupuesto_hijo,
                "id_proyecto": presupuesto["id_proyecto"],
                "nombre_presupuesto": presupuesto["nombre_presupuesto"],
                "fecha_creacion": presupuesto["fecha_creacion"],
                "costo_directo": presupuesto.get("costo_directo", 0),
                "monto_igv": presupuesto.get("monto_igv", 0),
                "monto_utilidad": presupuesto.get("monto_utilidad", 0),
                "parcial_presupuesto": presupuesto.get("parcial_presupuesto", 0),
                "total_presupuesto": presupuesto.get("total_presupuesto", 0),
                "ppto_base": presupuesto.get("ppto_base", 0),
                "ppto_oferta": presupuesto.get("ppto_oferta", 0),
                "plazo": presupuesto.get("plazo", 0),
                "porcentaje_igv": presupuesto.get("porcentaje_igv", 18),
                "porcentaje_utilidad": presupuesto.get("porcentaje_utilidad", 0),
                "observaciones": presupuesto.get("observaciones", ""),
                "numeracion_presupuesto": presupuesto.get("numeracion_presupuesto"),
                "id_grupo_version": id_grupo_version,
                "fase": "BORRADOR",
                "version": 1,
                "es_padre": False,
                "es_activo": False,
                "estado": "borrador",
                "es_inmutable": False,
                "id_presupuesto_base": id_presupuesto_original
            }
            
            presupuestos_preparados.append(presupuesto_hijo)
            
        except Exception as e:
            errores.append(f"Presupuesto {presupuesto.get('id_presupuesto', 'N/A')}: {str(e)}")
    
    return presupuestos_preparados, errores

# ============================================
# EJECUCIÓN PRINCIPAL
# ============================================

def main():
    print("\n" + "=" * 60)
    print("🚀 INICIANDO GENERACIÓN DE JSON PARA PROYECTOS Y PRESUPUESTOS")
    print("=" * 60 + "\n")
    
    inicio = datetime.now()
    errores_totales = []
    
    try:
        # Crear directorio si no existe
        os.makedirs(DIRECTORIO_JSON, exist_ok=True)
        
        # 1. Cargar proyectos existentes en memoria
        print("=" * 60)
        print("📦 CARGANDO PROYECTOS EXISTENTES")
        print("=" * 60)
        proyectos_existentes = cargar_proyectos_existentes()
        print()
        
        # 2. Cargar proyectos del monolito en memoria
        print("=" * 60)
        print("📦 CARGANDO PROYECTOS DEL MONOLITO")
        print("=" * 60)
        proyectos_monolito = cargar_proyectos_monolito()
        print()
        
        # 3. Preparar proyectos para JSON
        print("=" * 60)
        print("📦 PREPARANDO PROYECTOS PARA JSON")
        print("=" * 60)
        proyectos_preparados, errores_proyectos = preparar_proyectos_para_json(proyectos_monolito, proyectos_existentes)
        errores_totales.extend(errores_proyectos)
        print(f"✅ Proyectos preparados: {len(proyectos_preparados)}")
        print(f"❌ Errores: {len(errores_proyectos)}\n")
        
        # 4. Cargar presupuestos del monolito en memoria
        print("=" * 60)
        print("💰 CARGANDO PRESUPUESTOS DEL MONOLITO")
        print("=" * 60)
        presupuestos_monolito = cargar_presupuestos_monolito()
        print()
        
        # 5. Obtener IDs originales y máximo ID
        ids_originales_monolito = {p.get("id_presupuesto") for p in presupuestos_monolito if p.get("id_presupuesto")}
        max_id_presupuesto = obtener_max_id_presupuesto(ids_originales_monolito)
        print(f"📋 IDs originales del monolito: {len(ids_originales_monolito)}")
        print(f"📋 Máximo ID original: PTO{str(max_id_presupuesto).zfill(10)}")
        print(f"📋 Los hijos se generarán a partir de: PTO{str(max_id_presupuesto + 1).zfill(10)}\n")
        
        # 6. Preparar presupuestos para JSON
        print("=" * 60)
        print("💰 PREPARANDO PRESUPUESTOS PARA JSON")
        print("=" * 60)
        presupuestos_preparados, errores_presupuestos = preparar_presupuestos_para_json(
            presupuestos_monolito, 
            proyectos_existentes,
            ids_originales_monolito,
            max_id_presupuesto
        )
        errores_totales.extend(errores_presupuestos)
        print(f"✅ Presupuestos preparados: {len(presupuestos_preparados)} (padres + hijos)")
        print(f"❌ Errores: {len(errores_presupuestos)}\n")
        
        # 7. Escribir JSON de proyectos
        print("=" * 60)
        print("💾 ESCRIBIENDO JSON DE PROYECTOS")
        print("=" * 60)
        ruta_proyectos = os.path.join(DIRECTORIO_JSON, "proyectos.json")
        with open(ruta_proyectos, 'w', encoding='utf-8') as f:
            for proyecto in proyectos_preparados:
                proyecto_json = convertir_objectid_a_mongo_json(proyecto)
                f.write(json.dumps(proyecto_json, ensure_ascii=False) + "\n")
        print(f"✅ Archivo generado: {ruta_proyectos} ({len(proyectos_preparados)} proyectos)\n")
        
        # 8. Escribir JSON de presupuestos
        print("=" * 60)
        print("💾 ESCRIBIENDO JSON DE PRESUPUESTOS")
        print("=" * 60)
        ruta_presupuestos = os.path.join(DIRECTORIO_JSON, "presupuestos.json")
        with open(ruta_presupuestos, 'w', encoding='utf-8') as f:
            for presupuesto in presupuestos_preparados:
                presupuesto_json = convertir_objectid_a_mongo_json(presupuesto)
                f.write(json.dumps(presupuesto_json, ensure_ascii=False) + "\n")
        print(f"✅ Archivo generado: {ruta_presupuestos} ({len(presupuestos_preparados)} presupuestos)\n")
        
        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()
        
        # Reporte final
        print("=" * 60)
        print("📊 REPORTE FINAL")
        print("=" * 60)
        print(f"✅ Proyectos preparados: {len(proyectos_preparados)}")
        print(f"✅ Presupuestos preparados: {len(presupuestos_preparados)}")
        print(f"❌ Errores totales: {len(errores_totales)}")
        print(f"⏱️  Tiempo total: {duracion:.2f} segundos")
        
        if errores_totales:
            print(f"\n⚠️  DETALLES DE ERRORES ({len(errores_totales)}):")
            for i, error in enumerate(errores_totales[:20], 1):
                print(f"   {i}. {error}")
            if len(errores_totales) > 20:
                print(f"   ... y {len(errores_totales) - 20} más")
        
        if len(errores_totales) == 0:
            print("\n✅ GENERACIÓN DE JSON COMPLETADA SIN ERRORES")
        else:
            print("\n⚠️  GENERACIÓN DE JSON COMPLETADA CON ADVERTENCIAS")
        
        print("=" * 60)
        print(f"\n📝 Para importar los JSON, ejecuta:")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=proyectos --file=\"{ruta_proyectos}\"")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=presupuestos --file=\"{ruta_presupuestos}\"")
        print()
        
    except Exception as e:
        print(f"\n❌ ERROR CRÍTICO: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cliente_monolito.close()
        cliente_microservicio.close()
        print("\n✅ Conexiones cerradas\n")

# Ejecutar
if __name__ == "__main__":
    main()
