# ============================================
# MIGRADOR DE UNIFICACIÓN DE APUs Y PRECIOS COMPARTIDOS
# Unifica APUs y precios compartidos de múltiples presupuestos
# Carga datos del monolito y regenera todo para el presupuesto destino unificado
# Basado en apus_precios_generar_json.py pero para unificación
# ============================================

from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Set
from urllib.parse import urlparse
from collections import defaultdict, Counter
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


#MICROSERVICIO_URI = "mongodb://localhost:27017/presupuestotest"
#MICROSERVICIO_URI="mongodb+srv://rolandoramos2013:2BE9k3fVdQGWS3c5@cluster0.7r1n9nb.mongodb.net/presupuesto_test?retryWrites=true&w=majority"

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

# Contadores globales para IDs
contador_apu = 0
contador_precio_recurso = 0

print(f"📊 Base de datos monolito: {MONOLITO_DB}")
print(f"📊 Base de datos microservicio: {MICROSERVICIO_DB}")
print(f"📁 Directorio de salida: {DIRECTORIO_JSON}\n")

# ============================================
# CONEXIONES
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

def inicializar_contadores_ids():
    """Inicializa los contadores consultando la BD una sola vez"""
    global contador_apu, contador_precio_recurso
    
    try:
        # Obtener último ID de APU en BD
        ultimo_apu = db_microservicio["apus"].find_one(
            {"id_apu": {"$regex": "^APU"}},
            sort=[("id_apu", -1)]
        )
        if ultimo_apu:
            contador_apu = int(ultimo_apu["id_apu"].replace("APU", ""))
        else:
            contador_apu = 0
        
        # Obtener último ID de precio recurso en BD
        ultimo_precio = db_microservicio["precios_recurso_presupuesto"].find_one(
            {"id_precio_recurso": {"$regex": "^PRP"}},
            sort=[("id_precio_recurso", -1)]
        )
        if ultimo_precio:
            contador_precio_recurso = int(ultimo_precio["id_precio_recurso"].replace("PRP", ""))
        else:
            contador_precio_recurso = 0
        
        print(f"✅ Contadores inicializados: APU={contador_apu}, PRP={contador_precio_recurso}")
    except Exception as e:
        print(f"⚠️ Error inicializando contadores: {e}")
        contador_apu = 0
        contador_precio_recurso = 0

def generar_siguiente_id_apu() -> str:
    """Genera el siguiente ID para APU usando contador en memoria"""
    global contador_apu
    contador_apu += 1
    return f"APU{contador_apu:010d}"

def generar_siguiente_id_precio_recurso() -> str:
    """Genera el siguiente ID para precio recurso usando contador en memoria"""
    global contador_precio_recurso
    contador_precio_recurso += 1
    return f"PRP{contador_precio_recurso:010d}"

def obtener_todos_los_presupuestos_hijos(presupuestos_base: List[str]) -> Dict[str, str]:
    """Obtiene todos los presupuestos hijos v1 de los presupuestos base"""
    mapa = {}
    for id_presupuesto_base in presupuestos_base:
        try:
            presupuesto_hijo = db_microservicio["presupuestos"].find_one({
                "es_padre": False,
                "version": 1,
                "id_presupuesto_base": id_presupuesto_base
            }, {"id_presupuesto": 1})
            
            if presupuesto_hijo:
                id_presupuesto_hijo = presupuesto_hijo.get("id_presupuesto")
                mapa[id_presupuesto_base] = id_presupuesto_hijo
                print(f"   ✅ {id_presupuesto_base} -> {id_presupuesto_hijo}")
            else:
                print(f"   ⚠️  No se encontró hijo v1 para {id_presupuesto_base}")
        except Exception as e:
            print(f"   ⚠️  Error obteniendo hijo de {id_presupuesto_base}: {e}")
    return mapa

def borrar_apus_precios_presupuestos(ids_presupuestos_hijo: List[str]) -> Tuple[int, int]:
    """BORRA todos los APUs y precios compartidos de los presupuestos hijos especificados"""
    if not ids_presupuestos_hijo:
        return 0, 0
    
    print(f"\n🗑️  BORRANDO APUs y precios compartidos de {len(ids_presupuestos_hijo)} presupuestos hijos:")
    for id_presupuesto_hijo in ids_presupuestos_hijo:
        print(f"   - {id_presupuesto_hijo}")
    
    try:
        # Verificar cuántos hay antes de borrar
        conteo_apus_antes = db_microservicio["apus"].count_documents({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        conteo_precios_antes = db_microservicio["precios_recurso_presupuesto"].count_documents({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        
        print(f"   📊 Encontrados: {conteo_apus_antes} APUs, {conteo_precios_antes} precios antes de borrar")
        
        resultado_apus = db_microservicio["apus"].delete_many({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        apus_borrados = resultado_apus.deleted_count
        
        resultado_precios = db_microservicio["precios_recurso_presupuesto"].delete_many({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        precios_borrados = resultado_precios.deleted_count
        
        # Verificar que se borraron todos
        conteo_apus_despues = db_microservicio["apus"].count_documents({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        conteo_precios_despues = db_microservicio["precios_recurso_presupuesto"].count_documents({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        
        print(f"   ✅ Borrados: {apus_borrados} APUs, {precios_borrados} precios compartidos")
        if conteo_apus_despues > 0 or conteo_precios_despues > 0:
            print(f"   ⚠️  ADVERTENCIA: Quedaron {conteo_apus_despues} APUs y {conteo_precios_despues} precios sin borrar")
        
        return apus_borrados, precios_borrados
    except Exception as e:
        print(f"   ⚠️  Error borrando: {e}")
        import traceback
        traceback.print_exc()
        return 0, 0

# ============================================
# FUNCIONES DE CARGA DEL MONOLITO
# (Copiadas de apus_precios_generar_json.py)
# ============================================

def cargar_unidades_monolito() -> Dict[ObjectId, str]:
    """Carga todas las unidades del monolito en memoria"""
    mapa_unidades = {}
    try:
        unidades = db_monolito["unidads"].find({})
        for unidad in unidades:
            unidad_id = unidad.get("_id")
            nombre = unidad.get("nombre", "UND")
            if unidad_id:
                mapa_unidades[unidad_id] = nombre
        print(f"✅ Cargadas {len(mapa_unidades)} unidades del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando unidades: {e}")
    return mapa_unidades

def cargar_tipos_costo_recurso() -> Tuple[Dict[str, str], Dict[str, Dict]]:
    """Carga todos los tipos de costo recurso del monolito en memoria"""
    mapa_tipos = {}
    mapa_tipos_info = {}
    try:
        tipos = db_monolito["tipo_costo_recurso"].find({})
        for tipo in tipos:
            tipo_id = str(tipo.get("_id"))
            nombre = tipo.get("nombre", "").upper().strip()
            codigo = tipo.get("codigo", "").upper().strip()
            
            mapa_tipos_info[tipo_id] = {
                "nombre": tipo.get("nombre", ""),
                "codigo": tipo.get("codigo", "")
            }

            tipo_recurso = "MATERIAL"
            if codigo == "MO":
                tipo_recurso = "MANO_OBRA"
            elif codigo == "MAT":
                tipo_recurso = "MATERIAL"
            elif codigo == "EQ":
                tipo_recurso = "EQUIPO"
            elif codigo == "SC":
                tipo_recurso = "SUBCONTRATO"
            elif codigo == "SP":
                tipo_recurso = "SUBCONTRATO"
            elif "MANO DE OBRA" in nombre or "MANO_DE_OBRA" in nombre:
                tipo_recurso = "MANO_OBRA"
            elif "SUB-CONTRATOS" in nombre or "SUBCONTRATOS" in nombre or "SUBCONTRATO" in nombre:
                tipo_recurso = "SUBCONTRATO"
            elif "SUB-PARTIDAS" in nombre or "SUBPARTIDAS" in nombre:
                tipo_recurso = "SUBCONTRATO"
            elif "EQUIPO" in nombre:
                tipo_recurso = "EQUIPO"
            elif "MATERIALES" in nombre or "MATERIAL" in nombre:
                tipo_recurso = "MATERIAL"
            elif "OTROS" in nombre:
                tipo_recurso = "MATERIAL"
            
            mapa_tipos[tipo_id] = tipo_recurso
        
        print(f"✅ Cargados {len(mapa_tipos)} tipos de costo recurso del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando tipos de costo recurso: {e}")
    return mapa_tipos, mapa_tipos_info

def cargar_recursos_monolito(mapa_tipos_costo: Dict[str, str]) -> Tuple[Dict[str, Dict], Dict]:
    """Carga todos los recursos del monolito en memoria"""
    mapa_recursos = {}
    mapa_id_a_recurso_id = {}
    try:
        recursos = db_monolito["recursos"].find({})
        for recurso in recursos:
            recurso_id = recurso.get("recurso_id")
            if recurso_id:
                recurso_id_str = str(recurso_id)
                recurso_id_obj = recurso.get("_id")
                if recurso_id_obj:
                    mapa_id_a_recurso_id[str(recurso_id_obj)] = recurso_id_str
                
                tipo_costo_recurso_id = recurso.get("tipo_costo_recurso_id", "")
                tipo_recurso = mapa_tipos_costo.get(str(tipo_costo_recurso_id), "MATERIAL")
                
                mapa_recursos[recurso_id_str] = {
                    "codigo": recurso.get("codigo", ""),
                    "descripcion": recurso.get("descripcion", ""),
                    "tipo": tipo_recurso,
                    "unidad_id": recurso.get("unidad_id"),
                    "desperdicio": recurso.get("desperdicio", 0),
                }
        
        print(f"✅ Cargados {len(mapa_recursos)} recursos del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando recursos: {e}")
    return mapa_recursos, mapa_id_a_recurso_id

def cargar_recurso_composicion_apu_monolito() -> Dict[str, Dict]:
    """Carga todos los recurso_composicion_apu del monolito en memoria"""
    mapa = {}
    try:
        recursos_comp = db_monolito["recurso_composicion_apu"].find({})
        for rec_comp in recursos_comp:
            id_rec_comp_apu = rec_comp.get("id_rec_comp_apu")
            if id_rec_comp_apu:
                mapa[str(id_rec_comp_apu)] = rec_comp
        print(f"✅ Cargados {len(mapa)} recurso_composicion_apu en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando recurso_composicion_apu: {e}")
    return mapa

def cargar_detalle_partida_monolito() -> Dict[str, Dict]:
    """Carga todos los detalle_partida del monolito en memoria"""
    mapa = {}
    try:
        detalles = db_monolito["detalle_partida"].find({})
        for detalle in detalles:
            id_titulo = detalle.get("id_titulo")
            if id_titulo:
                mapa[id_titulo] = detalle
        print(f"✅ Cargados {len(mapa)} detalle_partida en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando detalle_partida: {e}")
    return mapa

def cargar_precios_por_proyecto() -> Dict[str, Dict[str, Dict]]:
    """Carga todos los precios agrupados por proyecto y por id_rec_comp_apu"""
    mapa = {}
    try:
        precios = db_monolito["precio_recurso_proyecto"].find({})
        for precio in precios:
            id_proyecto = precio.get("id_proyecto")
            id_rec_comp_apu = precio.get("id_rec_comp_apu")
            if id_proyecto and id_rec_comp_apu:
                if id_proyecto not in mapa:
                    mapa[id_proyecto] = {}
                mapa[id_proyecto][str(id_rec_comp_apu)] = precio
        print(f"✅ Cargados precios para {len(mapa)} proyectos en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando precios por proyecto: {e}")
    return mapa

# ============================================
# FUNCIONES DE CÁLCULO Y PREPARACIÓN
# (Copiadas de apus_precios_generar_json.py y adaptadas para unificación)
# ============================================

def calcular_parcial_recurso(
    tipo_recurso: str,
    cantidad: float,
    desperdicio: float,
    precio: float,
    rendimiento: float,
    jornada: float,
    cuadrilla: float,
    unidad_nombre: str = ""
) -> float:
    """Calcula el parcial de un recurso según su tipo"""
    cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
    unidad_lower = unidad_nombre.lower() if unidad_nombre else ""
    
    if unidad_lower == "hh":
        if rendimiento > 0 and jornada > 0:
            return round((1 / rendimiento) * jornada * cuadrilla * precio, 2)
        return round(cantidad_con_desperdicio * precio, 2)
    
    if unidad_lower == "hm":
        if rendimiento > 0 and jornada > 0:
            return round((1 / rendimiento) * jornada * cuadrilla * precio, 2)
        return round(cantidad_con_desperdicio * precio, 2)
    
    if unidad_lower == "%mo":
        return 0.0
    
    if tipo_recurso == "MANO_OBRA":
        return round(cantidad * precio, 2)
    elif tipo_recurso == "EQUIPO":
        return round(cantidad_con_desperdicio * precio, 2)
    else:
        return round(cantidad_con_desperdicio * precio, 2)

def unificar_precios_compartidos_todos_presupuestos(
    presupuestos_a_unificar: List[str],
    mapa_presupuestos_hijos: Dict[str, str],
    id_presupuesto_hijo_destino: str,
    id_proyecto_destino: str,
    mapa_recursos: Dict[str, Dict],
    mapa_id_a_recurso_id: Dict[str, str],
    mapa_tipos_info: Dict[str, Dict],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    mapa_detalle_partida: Dict[str, Dict],
    composiciones_apu_por_partida_todas: Dict[str, List[Dict]]  # Todas las composiciones de todos los presupuestos
) -> Tuple[List[Dict], Dict[str, str], Dict[str, Dict]]:
    """
    Unifica precios compartidos de TODOS los presupuestos a unificar.
    Agrupa por recurso_id y usa precio más común. Crea override si hay diferencias.
    """
    print(f"\n💰 UNIFICANDO PRECIOS COMPARTIDOS DE TODOS LOS PRESUPUESTOS...")
    
    precios_preparados = []
    mapa_recurso_a_precio = {}  # recurso_id (ObjectId string) -> id_precio_recurso
    mapa_precio_override = {}  # id_rec_comp_apu -> {precio_override: float, recurso_id: str}
    
    # Obtener todos los recursos únicos usados en APUs de todos los presupuestos
    # IMPORTANTE: Usar recurso_id_str (del mapa) para consistencia
    recursos_unicos_apus = set()
    for composiciones_apu in composiciones_apu_por_partida_todas.values():
        for composicion in composiciones_apu:
            id_rec_comp_apu = composicion.get("id_rec_comp_apu")
            if id_rec_comp_apu:
                recurso_comp_apu = mapa_recurso_comp_apu.get(str(id_rec_comp_apu))
                if recurso_comp_apu:
                    recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                    if recurso_id_from_comp:
                        # Convertir usando el mapa para obtener recurso_id_str (consistente)
                        recurso_id_objectid_str = str(recurso_id_from_comp)
                        recurso_id_str = mapa_id_a_recurso_id.get(recurso_id_objectid_str, recurso_id_objectid_str)
                        recursos_unicos_apus.add(recurso_id_str)
    
    print(f"   📋 Recursos únicos en APUs (todos los presupuestos): {len(recursos_unicos_apus)}")
    
    # Obtener precios de TODOS los proyectos relacionados (unificados)
    proyectos_unicos = set()
    for id_presupuesto_base in presupuestos_a_unificar:
        id_presupuesto_hijo = mapa_presupuestos_hijos.get(id_presupuesto_base)
        if id_presupuesto_hijo:
            presupuesto_doc = db_microservicio["presupuestos"].find_one(
                {"id_presupuesto": id_presupuesto_hijo},
                {"id_proyecto": 1}
            )
            if presupuesto_doc:
                proyectos_unicos.add(presupuesto_doc.get("id_proyecto"))
    
    print(f"   📊 Proyectos involucrados: {len(proyectos_unicos)}")
    
    # PASO 1: Agrupar TODOS los precios de TODOS los proyectos por recurso_id (UNIFICADO)
    # Estructura: recurso_id_str -> {precios: List[float], id_rec_comp_apu_map: Dict[str, float], recurso_id_objectid: ObjectId}
    precios_por_recurso_unificado = {}  # recurso_id_str -> {precios: List[float], id_rec_comp_apu_map: Dict, recurso_id_objectid: ObjectId}
    
    for id_proyecto in proyectos_unicos:
        precios_proyecto = mapa_precios_proyecto.get(id_proyecto, {})
        for id_rec_comp_apu_raw, precio_monolito in precios_proyecto.items():
            if not isinstance(precio_monolito, dict):
                continue
            
            precio_monolito_valor = precio_monolito.get("precio", 0)
            if precio_monolito_valor <= 0:
                continue
            
            id_rec_comp_apu = str(id_rec_comp_apu_raw)
            recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
            if not recurso_comp_apu:
                continue
            
            recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
            if not recurso_id_from_comp:
                continue
            
            # Convertir _id a recurso_id usando el mapa
            recurso_id_objectid_str = str(recurso_id_from_comp)
            recurso_id_str = mapa_id_a_recurso_id.get(recurso_id_objectid_str, recurso_id_objectid_str)
            
            # Agrupar por recurso_id (UNIFICADO - sin importar proyecto)
            if recurso_id_str not in precios_por_recurso_unificado:
                precios_por_recurso_unificado[recurso_id_str] = {
                    "precios": [],
                    "id_rec_comp_apu_map": {},  # id_rec_comp_apu -> precio (de TODOS los proyectos)
                    "recurso_id_objectid": recurso_id_from_comp,  # ObjectId original
                    "recurso_id_str": recurso_id_str
                }
            
            # Agregar precio a la lista unificada (puede haber duplicados de diferentes proyectos)
            precios_por_recurso_unificado[recurso_id_str]["precios"].append(precio_monolito_valor)
            # Guardar el precio para este id_rec_comp_apu específico
            precios_por_recurso_unificado[recurso_id_str]["id_rec_comp_apu_map"][id_rec_comp_apu] = precio_monolito_valor
    
    print(f"   📊 Recursos únicos con precios (UNIFICADOS): {len(precios_por_recurso_unificado)}")
    
    # Set para evitar duplicados por recurso_id_objectid (ObjectId)
    recurso_ids_procesados = set()  # Para evitar duplicados
    
    # PASO 2: Determinar precio más común (MODA UNIFICADA) para cada recurso_id
    # La moda se calcula desde TODOS los precios de TODOS los proyectos juntos
    for recurso_id_str, datos_recurso in precios_por_recurso_unificado.items():
        precios_lista = datos_recurso["precios"]
        id_rec_comp_apu_map = datos_recurso["id_rec_comp_apu_map"]
        recurso_id_objectid = datos_recurso["recurso_id_objectid"]
        
        # Verificar que no hayamos procesado ya este recurso_id_objectid
        recurso_id_objectid_str = str(recurso_id_objectid)
        if recurso_id_objectid_str in recurso_ids_procesados:
            print(f"   ⚠️  ADVERTENCIA: Recurso {recurso_id_objectid_str} ya procesado, omitiendo duplicado")
            continue
        
        recurso_ids_procesados.add(recurso_id_objectid_str)
        
        # Determinar precio más común (MODA UNIFICADA) desde TODOS los precios juntos
        precio_contador = Counter([round(p, 2) for p in precios_lista])
        precio_mas_comun_redondeado = precio_contador.most_common(1)[0][0]
        precio_mas_comun_exacto = precio_mas_comun_redondeado
        
        # Encontrar el precio exacto más cercano a la moda
        for precio in precios_lista:
            if abs(round(precio, 2) - precio_mas_comun_redondeado) < 0.01:
                precio_mas_comun_exacto = precio
                break
        
        # PASO 3: Identificar id_rec_comp_apu con precios diferentes a la MODA UNIFICADA
        # Estos necesitan precio_override
        for id_rec_comp_apu, precio_individual in id_rec_comp_apu_map.items():
            if abs(round(precio_individual, 2) - precio_mas_comun_redondeado) >= 0.01:
                # Este id_rec_comp_apu tiene precio diferente a la moda unificada
                mapa_precio_override[id_rec_comp_apu] = {
                    "precio_override": precio_individual,
                    "recurso_id": recurso_id_str
                }
        
        # Obtener información del recurso
        primer_id_rec_comp_apu = list(id_rec_comp_apu_map.keys())[0]
        recurso_comp_apu = mapa_recurso_comp_apu.get(primer_id_rec_comp_apu)
        if not recurso_comp_apu:
            continue
        
        recurso_info = mapa_recursos.get(recurso_id_str, {})
        codigo_recurso = recurso_info.get("codigo", "")
        nombre_desde_comp = recurso_comp_apu.get("nombre", "")
        descripcion_desde_mapa = recurso_info.get("descripcion", "")
        
        if nombre_desde_comp and nombre_desde_comp.strip() != "":
            descripcion_recurso = nombre_desde_comp
        else:
            descripcion_recurso = descripcion_desde_mapa
        
        tipo_recurso = recurso_info.get("tipo", "MATERIAL")
        
        # Obtener unidad
        unidad_nombre = "UND"
        unidad_id = recurso_comp_apu.get("unidad_id") or recurso_info.get("unidad_id")
        if unidad_id:
            try:
                if isinstance(unidad_id, str):
                    unidad_id_obj = ObjectId(unidad_id)
                else:
                    unidad_id_obj = unidad_id
                unidad_nombre = mapa_unidades.get(unidad_id_obj, "UND")
            except:
                unidad_nombre = "UND"
        
        # Generar nuevo ID de precio
        id_precio_recurso = generar_siguiente_id_precio_recurso()
        
        # Crear precio compartido unificado
        precio_destino = {
            "_id": ObjectId(),
            "id_precio_recurso": id_precio_recurso,
            "id_presupuesto": id_presupuesto_hijo_destino,
            "recurso_id": recurso_id_objectid,
            "codigo_recurso": codigo_recurso,
            "descripcion": descripcion_recurso,
            "unidad": unidad_nombre,
            "tipo_recurso": tipo_recurso,
            "precio": precio_mas_comun_exacto,
            "fecha_actualizacion": obtener_fecha_actual(),
            "usuario_actualizo": "migracion_unificacion"
        }
        
        precios_preparados.append(precio_destino)
        recurso_id_para_mapa = str(recurso_id_objectid)
        mapa_recurso_a_precio[recurso_id_para_mapa] = id_precio_recurso
    
    # Procesar recursos sin precio (crear con precio por defecto 0.01)
    recursos_sin_precio = recursos_unicos_apus - set(precios_por_recurso_unificado.keys())
    
    print(f"   📊 Recursos sin precio en monolito: {len(recursos_sin_precio)}")
    
    for recurso_id_str in recursos_sin_precio:
        # Buscar el recurso_id_objectid (ObjectId) desde el mapa inverso
        # Necesitamos encontrar el ObjectId que corresponde a este recurso_id_str
        recurso_id_objectid = None
        
        # Buscar en el mapa inverso: recurso_id_str -> ObjectId
        # El mapa_id_a_recurso_id es: ObjectId_str -> recurso_id_str
        # Necesitamos el inverso: recurso_id_str -> ObjectId
        for objectid_str, recurso_id_mapa in mapa_id_a_recurso_id.items():
            if recurso_id_mapa == recurso_id_str:
                try:
                    recurso_id_objectid = ObjectId(objectid_str)
                    break
                except:
                    continue
        
        # Si no se encuentra en el mapa, buscar en composiciones
        if not recurso_id_objectid:
            for composiciones_apu in composiciones_apu_por_partida_todas.values():
                for composicion in composiciones_apu:
                    id_rec_comp_apu = composicion.get("id_rec_comp_apu")
                    if id_rec_comp_apu:
                        recurso_comp_apu = mapa_recurso_comp_apu.get(str(id_rec_comp_apu))
                        if recurso_comp_apu:
                            recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                            if recurso_id_from_comp:
                                # Convertir usando el mapa para comparar
                                recurso_id_objectid_str_temp = str(recurso_id_from_comp)
                                recurso_id_str_temp = mapa_id_a_recurso_id.get(recurso_id_objectid_str_temp, recurso_id_objectid_str_temp)
                                if recurso_id_str_temp == recurso_id_str:
                                    recurso_id_objectid = recurso_id_from_comp
                                    break
                if recurso_id_objectid:
                    break
        
        if not recurso_id_objectid:
            print(f"   ⚠️  ADVERTENCIA: No se encontró ObjectId para recurso_id_str {recurso_id_str}, omitiendo")
            continue
        
        # Verificar que no hayamos procesado ya este recurso_id_objectid
        recurso_id_objectid_str = str(recurso_id_objectid)
        if recurso_id_objectid_str in recurso_ids_procesados:
            print(f"   ⚠️  ADVERTENCIA: Recurso {recurso_id_objectid_str} ya procesado (sin precio), omitiendo duplicado")
            continue
        
        recurso_ids_procesados.add(recurso_id_objectid_str)
        
        recurso_info = mapa_recursos.get(recurso_id_str, {})
        codigo_recurso = recurso_info.get("codigo", "")
        descripcion_recurso = recurso_info.get("descripcion", "Recurso sin descripción")
        tipo_recurso = recurso_info.get("tipo", "MATERIAL")
        
        unidad_nombre = "UND"
        unidad_id = recurso_info.get("unidad_id")
        if unidad_id:
            try:
                if isinstance(unidad_id, str):
                    unidad_id_obj = ObjectId(unidad_id)
                else:
                    unidad_id_obj = unidad_id
                unidad_nombre = mapa_unidades.get(unidad_id_obj, "UND")
            except:
                unidad_nombre = "UND"
        
        id_precio_recurso = generar_siguiente_id_precio_recurso()
        
        precio_destino = {
            "_id": ObjectId(),
            "id_precio_recurso": id_precio_recurso,
            "id_presupuesto": id_presupuesto_hijo_destino,
            "recurso_id": recurso_id_objectid,
            "codigo_recurso": codigo_recurso,
            "descripcion": descripcion_recurso,
            "unidad": unidad_nombre,
            "tipo_recurso": tipo_recurso,
            "precio": 0.01,
            "fecha_actualizacion": obtener_fecha_actual(),
            "usuario_actualizo": "migracion_unificacion"
        }
        
        precios_preparados.append(precio_destino)
        mapa_recurso_a_precio[str(recurso_id_objectid)] = id_precio_recurso
    
    print(f"   ✅ Precios compartidos unificados: {len(precios_preparados)}")
    print(f"   🔧 Recursos con precio_override: {len(mapa_precio_override)}")
    
    return precios_preparados, mapa_recurso_a_precio, mapa_precio_override

def unificar_apus_todos_presupuestos(
    presupuestos_a_unificar: List[str],
    mapa_presupuestos_hijos: Dict[str, str],
    id_presupuesto_hijo_destino: str,
    id_proyecto_destino: str,
    mapa_recursos: Dict[str, Dict],
    mapa_id_a_recurso_id: Dict[str, str],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_a_precio: Dict[str, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_detalle_partida: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    composiciones_apu_por_partida_todas: Dict[str, List[Dict]],
    mapa_precio_override: Dict[str, Dict]
) -> List[Dict]:
    """
    Unifica APUs de TODOS los presupuestos. Todos apuntan al presupuesto destino.
    Si hay duplicados por id_partida, prioriza el del presupuesto destino.
    """
    print(f"\n📦 UNIFICANDO APUs DE TODOS LOS PRESUPUESTOS...")
    
    apus_preparados = []
    ids_apus_existentes = set()  # Para evitar duplicados por id_partida
    
    # Obtener composiciones de partidas del destino primero (tienen prioridad)
    id_presupuesto_base_destino = presupuestos_a_unificar[0]
    partidas_destino_ids = set()
    
    # Agrupar composiciones por id_partida, dando prioridad al destino
    composiciones_por_partida_ordenadas = {}
    
    # Primero agregar las del destino
    for id_partida, composiciones_apu in composiciones_apu_por_partida_todas.items():
        # Verificar si esta partida pertenece al destino
        partida_doc = db_microservicio["partidas"].find_one(
            {"id_partida": id_partida},
            {"id_presupuesto": 1}
        )
        if partida_doc and partida_doc.get("id_presupuesto") == id_presupuesto_hijo_destino:
            composiciones_por_partida_ordenadas[id_partida] = composiciones_apu
            ids_apus_existentes.add(id_partida)
            partidas_destino_ids.add(id_partida)
    
    # Luego agregar las de otros presupuestos (solo si no están ya en el destino)
    for id_partida, composiciones_apu in composiciones_apu_por_partida_todas.items():
        if id_partida not in composiciones_por_partida_ordenadas:
            composiciones_por_partida_ordenadas[id_partida] = composiciones_apu
            ids_apus_existentes.add(id_partida)
    
    print(f"   📊 Partidas únicas: {len(composiciones_por_partida_ordenadas)}")
    print(f"   ✅ Partidas del destino: {len(partidas_destino_ids)}")
    
    # Procesar cada partida unificada
    for id_partida, composiciones_apu in composiciones_por_partida_ordenadas.items():
        if not composiciones_apu:
            continue
        
        # Obtener detalle_partida desde memoria
        detalle_partida = mapa_detalle_partida.get(id_partida)
        rendimiento = detalle_partida.get("rendimiento", 1.0) if detalle_partida else 1.0
        jornada = detalle_partida.get("jornada", 8.0) if detalle_partida else 8.0
        
        # Preparar recursos embebidos
        recursos_embebidos = []
        costo_materiales = 0
        costo_mano_obra = 0
        costo_equipos = 0
        costo_subcontratos = 0
        orden_recurso = 1
        
        for composicion in composiciones_apu:
            id_rec_comp_apu = composicion.get("id_rec_comp_apu")
            if not id_rec_comp_apu:
                continue
            
            recurso_comp_apu = mapa_recurso_comp_apu.get(str(id_rec_comp_apu))
            if not recurso_comp_apu:
                continue
            
            recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
            if not recurso_id_from_comp:
                continue
            
            recurso_id_from_comp_str = str(recurso_id_from_comp)
            recurso_id_str = mapa_id_a_recurso_id.get(recurso_id_from_comp_str, recurso_id_from_comp_str)
            
            if not recurso_id_str:
                continue
            
            recurso_info = mapa_recursos.get(recurso_id_str, {})
            codigo_recurso = recurso_info.get("codigo", "")
            nombre_desde_comp = recurso_comp_apu.get("nombre", "")
            descripcion_desde_mapa = recurso_info.get("descripcion", "")
            
            if nombre_desde_comp and nombre_desde_comp.strip() != "":
                descripcion_recurso = nombre_desde_comp
            else:
                descripcion_recurso = descripcion_desde_mapa
            
            tipo_recurso = recurso_info.get("tipo", "MATERIAL")
            desperdicio = recurso_info.get("desperdicio", 0)
            
            # Obtener unidad
            unidad_nombre = "UND"
            unidad_id = recurso_comp_apu.get("unidad_id") or recurso_info.get("unidad_id")
            if unidad_id:
                try:
                    if isinstance(unidad_id, str):
                        unidad_id_obj = ObjectId(unidad_id)
                    else:
                        unidad_id_obj = unidad_id
                    unidad_nombre = mapa_unidades.get(unidad_id_obj, "UND")
                except:
                    unidad_nombre = "UND"
            
            # Corrección de tipo según unidad
            if unidad_nombre.lower() == "hh" and tipo_recurso == "MATERIAL":
                tipo_recurso = "MANO_OBRA"
            elif unidad_nombre.lower() == "hm" and tipo_recurso == "MATERIAL":
                tipo_recurso = "EQUIPO"
            
            cuadrilla = composicion.get("cuadrilla", 1)
            
            # Obtener precio
            recurso_id_para_buscar = str(recurso_id_from_comp)
            id_precio_recurso = mapa_recurso_a_precio.get(recurso_id_para_buscar)
            
            tiene_override = False
            precio_override_valor = None
            if str(id_rec_comp_apu) in mapa_precio_override:
                override_info = mapa_precio_override[str(id_rec_comp_apu)]
                tiene_override = True
                precio_override_valor = override_info["precio_override"]
                precio = precio_override_valor
            else:
                precios_proyecto = mapa_precios_proyecto.get(id_proyecto_destino, {})
                precio_monolito = precios_proyecto.get(str(id_rec_comp_apu))
                if precio_monolito:
                    precio = precio_monolito.get("precio", 0)
                else:
                    precio = 0
            
            # Calcular cantidad
            if unidad_nombre.lower() == "hh" or unidad_nombre.lower() == "hm":
                if rendimiento > 0:
                    cantidad = round((jornada * cuadrilla) / rendimiento, 4)
                else:
                    cantidad = composicion.get("cantidad", 0)
            else:
                cantidad = composicion.get("cantidad", 0)
            
            cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
            
            # Calcular parcial
            parcial = calcular_parcial_recurso(
                tipo_recurso, cantidad, desperdicio, precio, rendimiento, jornada, cuadrilla, unidad_nombre
            )
            
            # Acumular costos
            if tipo_recurso == "MATERIAL":
                costo_materiales += parcial
            elif tipo_recurso == "MANO_OBRA":
                costo_mano_obra += parcial
            elif tipo_recurso == "EQUIPO":
                costo_equipos += parcial
            elif tipo_recurso == "SUBCONTRATO":
                costo_subcontratos += parcial
            
            # Crear recurso embebido
            cuadrilla_guardar = None
            if unidad_nombre.lower() in ["hh", "hm"]:
                cuadrilla_guardar = cuadrilla
            
            if not descripcion_recurso or descripcion_recurso.strip() == "":
                descripcion_recurso = codigo_recurso if codigo_recurso else f"Recurso {recurso_id_str}"
            
            recurso_embebido = {
                "id_recurso_apu": f"RAP{orden_recurso:010d}",
                "recurso_id": recurso_id_from_comp,
                "codigo_recurso": codigo_recurso,
                "descripcion": descripcion_recurso,
                "unidad_medida": unidad_nombre,
                "tipo_recurso": tipo_recurso,
                "id_precio_recurso": id_precio_recurso,
                "tiene_precio_override": tiene_override,
                "precio_override": precio_override_valor if tiene_override else None,
                "cuadrilla": cuadrilla_guardar,
                "cantidad": cantidad,
                "desperdicio_porcentaje": desperdicio,
                "cantidad_con_desperdicio": round(cantidad_con_desperdicio, 4),
                "parcial": parcial,
                "orden": orden_recurso,
                "precio_unitario_subpartida": None
            }
            
            recursos_embebidos.append(recurso_embebido)
            orden_recurso += 1
        
        # Calcular costo directo
        costo_directo = costo_materiales + costo_mano_obra + costo_equipos + costo_subcontratos
        
        # Generar ID de APU
        id_apu = generar_siguiente_id_apu()
        
        # Crear APU unificado
        apu_destino = {
            "_id": ObjectId(),
            "id_apu": id_apu,
            "id_partida": id_partida,
            "id_presupuesto": id_presupuesto_hijo_destino,
            "id_proyecto": id_proyecto_destino,
            "rendimiento": rendimiento,
            "jornada": jornada,
            "costo_materiales": round(costo_materiales, 2),
            "costo_mano_obra": round(costo_mano_obra, 2),
            "costo_equipos": round(costo_equipos, 2),
            "costo_subcontratos": round(costo_subcontratos, 2),
            "costo_directo": round(costo_directo, 2),
            "recursos": recursos_embebidos
        }
        
        apus_preparados.append(apu_destino)
    
    print(f"   ✅ APUs unificados: {len(apus_preparados)}")
    
    return apus_preparados

# ============================================
# EJECUCIÓN PRINCIPAL
# ============================================

def main():
    print("\n" + "=" * 100)
    print("🚀 MIGRADOR DE UNIFICACIÓN DE APUs Y PRECIOS COMPARTIDOS")
    print("=" * 100)

    inicio = datetime.now()
    
    try:
        # Crear directorio de salida
        os.makedirs(DIRECTORIO_JSON, exist_ok=True)

        # Configuración: Presupuestos a unificar
        if len(sys.argv) > 1:
            presupuestos_a_unificar = [arg.strip() for arg in sys.argv[1:] if arg.strip().startswith('PTO')]
        else:
            presupuestos_a_unificar = [
            #"PTO0000000110",  # Primer presupuesto (base) - CU_DIV06 ADICIONAL N°01
            #"PTO0000000109" 
            "PTO0000000112",  # segundo presupuesto (base) - CU_DIV06 ADICIONAL N°01
            "PTO0000000113" 
            ]

        if not presupuestos_a_unificar:
            print("❌ ERROR: Debe especificar al menos un presupuesto para unificar")
            print("   Uso: python unificacion_apus_precios-tojson.py PTO0000000110 PTO0000000109")
            return

        # Obtener presupuestos hijos
        print("🔍 Obteniendo presupuestos hijos v1...")
        mapa_presupuestos_hijos = obtener_todos_los_presupuestos_hijos(presupuestos_a_unificar)
        
        if not mapa_presupuestos_hijos:
            print(f"❌ ERROR: No se encontraron presupuestos hijos v1")
            return
        
        # El primer presupuesto será el destino
        id_presupuesto_base_destino = presupuestos_a_unificar[0]
        id_presupuesto_hijo_destino = mapa_presupuestos_hijos.get(id_presupuesto_base_destino)
        
        if not id_presupuesto_hijo_destino:
            print(f"❌ ERROR: No se pudo obtener presupuesto hijo destino")
            return
        
        # Obtener id_proyecto del destino
        id_presupuesto_hijo_doc = db_microservicio["presupuestos"].find_one(
            {"id_presupuesto": id_presupuesto_hijo_destino},
            {"id_proyecto": 1}
        )
        
        if not id_presupuesto_hijo_doc:
            print(f"❌ ERROR: No se encontró el presupuesto hijo destino")
            return
        
        id_proyecto_destino = id_presupuesto_hijo_doc.get("id_proyecto")
        
        print(f"\n📋 Presupuestos a unificar: {presupuestos_a_unificar}")
        print(f"📋 Presupuesto hijo destino: {id_presupuesto_hijo_destino}")
        print(f"📋 Proyecto destino: {id_proyecto_destino}")

        # Borrar APUs y precios de TODOS los presupuestos (origen y destino)
        ids_presupuestos_hijos_todos = list(mapa_presupuestos_hijos.values())
        apus_borrados, precios_borrados = borrar_apus_precios_presupuestos(ids_presupuestos_hijos_todos)

        # Inicializar contadores
        inicializar_contadores_ids()

        # Cargar datos del monolito
        print("\n📦 Cargando datos del monolito en memoria...")
        mapa_unidades = cargar_unidades_monolito()
        mapa_tipos_costo, mapa_tipos_info = cargar_tipos_costo_recurso()
        mapa_recursos, mapa_id_a_recurso_id = cargar_recursos_monolito(mapa_tipos_costo)
        mapa_recurso_comp_apu = cargar_recurso_composicion_apu_monolito()
        mapa_detalle_partida = cargar_detalle_partida_monolito()
        mapa_precios_proyecto = cargar_precios_por_proyecto()
        print("✅ Todos los datos del monolito cargados\n")

        # 1. Obtener todas las partidas del microservicio (ya unificadas en el destino)
        print("\n📦 Obteniendo partidas del presupuesto destino unificado...")
        partidas_destino = list(db_microservicio["partidas"].find({
            "id_presupuesto": id_presupuesto_hijo_destino
        }, {"id_partida": 1}))
        
        ids_partidas = [p.get("id_partida") for p in partidas_destino if p.get("id_partida")]
        print(f"   ✅ {len(ids_partidas)} partidas encontradas en el presupuesto destino")
        
        # 2. Cargar composiciones_apu del monolito usando id_partida (que es id_titulo del monolito)
        print("\n📦 Cargando composiciones_apu del monolito...")
        composiciones_apu_todas = list(db_monolito["composicion_apu"].find({
            "id_titulo": {"$in": ids_partidas}
        }))
        
        # Agrupar composiciones por partida
        composiciones_apu_por_partida_todas = {}
        for composicion in composiciones_apu_todas:
            id_titulo = composicion.get("id_titulo")
            if id_titulo:
                if id_titulo not in composiciones_apu_por_partida_todas:
                    composiciones_apu_por_partida_todas[id_titulo] = []
                composiciones_apu_por_partida_todas[id_titulo].append(composicion)
        
        print(f"   ✅ {len(composiciones_apu_todas)} composiciones cargadas para {len(composiciones_apu_por_partida_todas)} partidas")
        
        # 3. Unificar precios compartidos
        precios_unificados, mapa_recurso_a_precio, mapa_precio_override = unificar_precios_compartidos_todos_presupuestos(
            presupuestos_a_unificar,
            mapa_presupuestos_hijos,
            id_presupuesto_hijo_destino,
            id_proyecto_destino,
            mapa_recursos,
            mapa_id_a_recurso_id,
            mapa_tipos_info,
            mapa_unidades,
            mapa_recurso_comp_apu,
            mapa_precios_proyecto,
            mapa_detalle_partida,
            composiciones_apu_por_partida_todas
        )
        
        # 4. Unificar APUs
        apus_unificados = unificar_apus_todos_presupuestos(
            presupuestos_a_unificar,
            mapa_presupuestos_hijos,
            id_presupuesto_hijo_destino,
            id_proyecto_destino,
            mapa_recursos,
            mapa_id_a_recurso_id,
            mapa_unidades,
            mapa_recurso_a_precio,
            mapa_recurso_comp_apu,
            mapa_detalle_partida,
            mapa_precios_proyecto,
            composiciones_apu_por_partida_todas,
            mapa_precio_override
        )
        
        # 5. Exportar a JSON
        ruta_apus = os.path.join(DIRECTORIO_JSON, "apus_unificados.json")
        ruta_precios = os.path.join(DIRECTORIO_JSON, "precios_unificados.json")

        with open(ruta_apus, 'w', encoding='utf-8') as archivo_apus, \
             open(ruta_precios, 'w', encoding='utf-8') as archivo_precios:

            for apu in apus_unificados:
                apu_json = convertir_objectid_a_mongo_json(apu)
                archivo_apus.write(json.dumps(apu_json, ensure_ascii=False) + "\n")

            for precio in precios_unificados:
                precio_json = convertir_objectid_a_mongo_json(precio)
                archivo_precios.write(json.dumps(precio_json, ensure_ascii=False) + "\n")
        
        print(f"\n✅ Archivos JSON generados:")
        print(f"   - {ruta_apus}")
        print(f"   - {ruta_precios}")

        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()

        # Reporte final
        print("\n" + "=" * 100)
        print("📊 REPORTE FINAL")
        print("=" * 100)
        print(f"Tiempo de procesamiento: {duracion:.2f} segundos")
        print(f"🗑️  Elementos borrados: {apus_borrados} APUs, {precios_borrados} precios")
        print(f"📦 APUs unificados: {len(apus_unificados)}")
        print(f"💰 Precios compartidos unificados: {len(precios_unificados)}")
        print(f"🔧 Recursos con precio_override: {len(mapa_precio_override)}")

        print(f"\n💡 Para importar, usa:")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=precios_recurso_presupuesto --file=\"{ruta_precios}\" --jsonArray --legacy")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=apus --file=\"{ruta_apus}\" --jsonArray --legacy")

        print("\n" + "=" * 100)
        print("✅ UNIFICACIÓN DE APUs Y PRECIOS COMPLETADA")
        print("=" * 100)

    except Exception as e:
        print(f"\n❌ ERROR CRÍTICO: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cliente_monolito.close()
        cliente_microservicio.close()
        print("\n✅ Conexiones cerradas")

if __name__ == "__main__":
    main()
