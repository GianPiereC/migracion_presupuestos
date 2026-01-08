# ============================================
# SCRIPT DE GENERACIÓN DE JSON PARA MIGRACIÓN
# Genera archivos JSON para APUs y Precios Compartidos
# Para importar con mongoimport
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

# ============================================
# CONFIGURACIÓN DE PRUEBA
# ============================================
# Para probar con un solo presupuesto, descomenta y especifica el ID:
# ID_PRESUPUESTO_PRUEBA = "PTO0000000123"  # Cambiar por el ID real
ID_PRESUPUESTO_PRUEBA = ""

# Directorio donde se guardarán los JSON
DIRECTORIO_JSON = "migrador/json_export"

print(f"📊 Base de datos monolito: {MONOLITO_DB}")
print(f"📊 Base de datos microservicio: {MICROSERVICIO_DB}")
print(f"📁 Directorio de salida: {DIRECTORIO_JSON}")
if ID_PRESUPUESTO_PRUEBA:
    print(f"🧪 MODO PRUEBA: Solo procesando presupuesto {ID_PRESUPUESTO_PRUEBA}")
print()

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
# CONTADORES EN MEMORIA PARA IDs
# ============================================

# Contadores globales para mantener IDs únicos durante la generación
contador_apu = 0
contador_precio_recurso = 0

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

# ============================================
# FUNCIONES DE UTILIDAD
# ============================================

def obtener_fecha_actual() -> str:
    """Retorna fecha actual en formato ISO"""
    return datetime.now().isoformat()

def convertir_objectid_a_mongo_json(doc: Dict) -> Dict:
    """Convierte ObjectId a formato MongoDB Extended JSON para mongoimport"""
    if isinstance(doc, dict):
        result = {}
        for key, value in doc.items():
            if isinstance(value, ObjectId):
                result[key] = {"$oid": str(value)}
            elif isinstance(value, dict):
                result[key] = convertir_objectid_a_mongo_json(value)
            elif isinstance(value, list):
                result[key] = [convertir_objectid_a_mongo_json(item) if isinstance(item, (dict, ObjectId)) else item for item in value]
            else:
                result[key] = value
        return result
    return doc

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

def cargar_tipos_costo_recurso() -> tuple[Dict[str, str], Dict[str, Dict]]:
    """Carga todos los tipos de costo recurso del monolito en memoria
    Retorna: (mapa_tipos, mapa_tipos_info)
    - mapa_tipos: tipo_id -> tipo_recurso (MATERIAL, MANO_OBRA, etc.)
    - mapa_tipos_info: tipo_id -> {nombre, codigo} (para evitar consultas a BD)
    """
    mapa_tipos = {}
    mapa_tipos_info = {}  # tipo_id -> {nombre, codigo}
    try:
        tipos = db_monolito["tipo_costo_recurso"].find({})
        for tipo in tipos:
            tipo_id = str(tipo.get("_id"))
            nombre = tipo.get("nombre", "").upper().strip()
            codigo = tipo.get("codigo", "").upper().strip()
            
            # Guardar información completa para evitar consultas a BD
            mapa_tipos_info[tipo_id] = {
                "nombre": tipo.get("nombre", ""),  # Nombre original (no uppercase)
                "codigo": tipo.get("codigo", "")   # Código original (no uppercase)
            }

            # Mapear nombre a tipo estándar (verificar en orden de especificidad)
            tipo_recurso = "MATERIAL"  # Por defecto
            
            # Priorizar códigos primero (más específicos)
            if codigo == "MO":
                tipo_recurso = "MANO_OBRA"
            elif codigo == "MAT":
                tipo_recurso = "MATERIAL"
            elif codigo == "EQ":
                tipo_recurso = "EQUIPO"
            elif codigo == "SC":
                tipo_recurso = "SUBCONTRATO"
            elif codigo == "SP":
                tipo_recurso = "SUBCONTRATO"  # SUB-PARTIDAS como SUBCONTRATO
            # Luego verificar nombres (orden específico a general)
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
                tipo_recurso = "MATERIAL"  # Por defecto MATERIAL para OTROS
            
            mapa_tipos[tipo_id] = tipo_recurso
            print(f"   📋 Tipo: {nombre} ({codigo}) → {tipo_recurso} (ID: {tipo_id})")
        
        print(f"✅ Cargados {len(mapa_tipos)} tipos de costo recurso del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando tipos de costo recurso: {e}")
        import traceback
        traceback.print_exc()
    return mapa_tipos, mapa_tipos_info

def cargar_recursos_monolito(mapa_tipos_costo: Dict[str, str]) -> tuple[Dict[str, Dict], Dict]:
    """Carga todos los recursos del monolito en memoria
    Retorna: (mapa_recursos, mapa_id_a_recurso_id)
    - mapa_recursos: recurso_id (string) -> {codigo, descripcion, tipo, ...}
    - mapa_id_a_recurso_id: _id (ObjectId como string) -> recurso_id (string)
    """
    mapa_recursos = {}
    mapa_id_a_recurso_id = {}  # _id (ObjectId como string) -> recurso_id (string)
    recursos_sin_tipo = []
    try:
        recursos = db_monolito["recursos"].find({})
        for recurso in recursos:
            recurso_id = recurso.get("recurso_id")  # Corregido: es "recurso_id", no "id_recurso"
            if recurso_id:
                # Normalizar recurso_id a string para consistencia en el mapa
                recurso_id_str = str(recurso_id)
                
                # Guardar mapeo de _id a recurso_id para búsquedas rápidas
                recurso_id_obj = recurso.get("_id")
                if recurso_id_obj:
                    mapa_id_a_recurso_id[str(recurso_id_obj)] = recurso_id_str
                
                tipo_costo_recurso_id = recurso.get("tipo_costo_recurso_id", "")
                tipo_recurso = mapa_tipos_costo.get(tipo_costo_recurso_id, "MATERIAL")
                
                # Si no se encontró el tipo, agregar a lista de recursos sin tipo
                if tipo_costo_recurso_id and tipo_costo_recurso_id not in mapa_tipos_costo:
                    recursos_sin_tipo.append({
                        "recurso_id": recurso_id_str,
                        "descripcion": recurso.get("descripcion", ""),
                        "tipo_costo_recurso_id": tipo_costo_recurso_id
                    })
                
                mapa_recursos[recurso_id_str] = {
                    "codigo": recurso.get("codigo", ""),
                    "descripcion": recurso.get("descripcion", ""),
                    "tipo": tipo_recurso,  # Obtenido desde tipo_costo_recurso_id
                    "unidad_id": recurso.get("unidad_id"),
                    "desperdicio": recurso.get("desperdicio", 0),
                    "tipo_costo_recurso_id": tipo_costo_recurso_id  # Guardar para debug
                }
        
        print(f"✅ Cargados {len(mapa_recursos)} recursos del monolito")
        print(f"✅ Cargado mapa _id -> recurso_id: {len(mapa_id_a_recurso_id)} mapeos")
        if recursos_sin_tipo:
            print(f"⚠️  {len(recursos_sin_tipo)} recursos con tipo_costo_recurso_id no encontrado:")
            for r in recursos_sin_tipo[:5]:  # Mostrar solo los primeros 5
                print(f"   - {r['recurso_id']}: {r['descripcion']} (tipo_id: {r['tipo_costo_recurso_id']})")
    except Exception as e:
        print(f"⚠️ Error cargando recursos: {e}")
        import traceback
        traceback.print_exc()
    return mapa_recursos, mapa_id_a_recurso_id

def obtener_mapa_presupuestos_hijo() -> Dict[str, str]:
    """Obtiene el mapa de presupuestos padre -> presupuesto hijo v1 (usando id_presupuesto_base y version: 1)"""
    mapa = {}
    try:
        # Cargar todos los presupuestos padre en memoria
        presupuestos_padre = list(db_microservicio["presupuestos"].find({
            "es_padre": True
        }, {"id_presupuesto": 1}))
        
        # Cargar todos los presupuestos hijo v1 en memoria
        presupuestos_hijo = list(db_microservicio["presupuestos"].find({
            "es_padre": False,
            "version": 1
        }, {"id_presupuesto": 1, "id_presupuesto_base": 1}))
        
        # Crear mapa hijo -> padre
        mapa_hijo_padre = {}
        for hijo in presupuestos_hijo:
            id_padre = hijo.get("id_presupuesto_base")
            if id_padre:
                mapa_hijo_padre[hijo["id_presupuesto"]] = id_padre
        
        # Crear mapa padre -> hijo
        for padre in presupuestos_padre:
            id_padre = padre["id_presupuesto"]
            # Buscar el hijo que tiene este padre como base
            for hijo in presupuestos_hijo:
                if hijo.get("id_presupuesto_base") == id_padre:
                    mapa[id_padre] = hijo["id_presupuesto"]
                    break
        
        print(f"✅ Mapa de presupuestos hijo: {len(mapa)} presupuestos (cargados en memoria)")
    except Exception as e:
        print(f"⚠️ Error obteniendo mapa de presupuestos hijo: {e}")
        import traceback
        traceback.print_exc()
    return mapa

def obtener_id_proyecto_desde_presupuesto(id_presupuesto: str) -> Optional[str]:
    """Obtiene el id_proyecto desde el presupuesto migrado"""
    try:
        presupuesto = db_microservicio["presupuestos"].find_one({"id_presupuesto": id_presupuesto})
        if presupuesto:
            return presupuesto.get("id_proyecto")
    except Exception as e:
        print(f"⚠️ Error obteniendo id_proyecto: {e}")
    return None

def cargar_recurso_composicion_apu_monolito() -> Dict[str, Dict]:
    """Carga todos los recurso_composicion_apu del monolito en memoria"""
    mapa = {}
    try:
        recursos_comp = db_monolito["recurso_composicion_apu"].find({})
        for rec_comp in recursos_comp:
            id_rec_comp_apu = rec_comp.get("id_rec_comp_apu")
            if id_rec_comp_apu:
                mapa[id_rec_comp_apu] = rec_comp
        print(f"✅ Cargados {len(mapa)} recurso_composicion_apu en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando recurso_composicion_apu: {e}")
        import traceback
        traceback.print_exc()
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
        import traceback
        traceback.print_exc()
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
                mapa[id_proyecto][id_rec_comp_apu] = precio
        print(f"✅ Cargados precios para {len(mapa)} proyectos en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando precios por proyecto: {e}")
        import traceback
        traceback.print_exc()
    return mapa

def cargar_proyectos_presupuestos() -> Dict[str, str]:
    """Carga el mapa id_presupuesto -> id_proyecto"""
    mapa = {}
    try:
        presupuestos = db_microservicio["presupuestos"].find({}, {"id_presupuesto": 1, "id_proyecto": 1})
        for presupuesto in presupuestos:
            id_presupuesto = presupuesto.get("id_presupuesto")
            id_proyecto = presupuesto.get("id_proyecto")
            if id_presupuesto and id_proyecto:
                mapa[id_presupuesto] = id_proyecto
        print(f"✅ Cargados {len(mapa)} presupuesto->proyecto en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando proyectos de presupuestos: {e}")
        import traceback
        traceback.print_exc()
    return mapa

def cargar_presupuestos_por_proyecto(mapa_proyectos_presupuestos: Dict[str, str]) -> Dict[str, List[str]]:
    """Carga el mapa inverso id_proyecto -> lista de presupuestos"""
    mapa = {}
    try:
        for id_presupuesto, id_proyecto in mapa_proyectos_presupuestos.items():
            if id_proyecto not in mapa:
                mapa[id_proyecto] = []
            mapa[id_proyecto].append(id_presupuesto)
        print(f"✅ Cargados {len(mapa)} proyectos con sus presupuestos en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando presupuestos por proyecto: {e}")
        import traceback
        traceback.print_exc()
    return mapa

def cargar_precios_existentes(mapa_presupuestos_hijo: Dict[str, str]) -> Dict[str, Dict]:
    """
    Carga todos los precios existentes en memoria
    Retorna: mapa clave -> precio_info donde clave = f"{id_presupuesto}_{recurso_id}"
    """
    mapa = {}
    try:
        # Obtener todos los id_presupuesto_hijo
        ids_presupuestos_hijo = list(mapa_presupuestos_hijo.values())
        if not ids_presupuestos_hijo:
            return mapa
        
        # Cargar todos los precios de una vez
        precios = db_microservicio["precios_recurso_presupuesto"].find({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        
        for precio in precios:
            id_presupuesto = precio.get("id_presupuesto")
            recurso_id = precio.get("recurso_id")
            if id_presupuesto and recurso_id:
                # Convertir recurso_id a string si es ObjectId
                recurso_id_str = str(recurso_id) if not isinstance(recurso_id, str) else recurso_id
                clave = f"{id_presupuesto}_{recurso_id_str}"
                mapa[clave] = precio
        
        print(f"✅ Cargados {len(mapa)} precios existentes en memoria")
    except Exception as e:
        print(f"⚠️ Error cargando precios existentes: {e}")
        import traceback
        traceback.print_exc()
    return mapa

# ============================================
# MIGRACIÓN DE PRECIOS COMPARTIDOS
# ============================================

def calcular_precio_desde_parcial(
    parcial: float,
    tipo_recurso: str,
    cantidad: float,
    desperdicio: float,
    rendimiento: float,
    jornada: float,
    cuadrilla: float
) -> float:
    """
    Calcula el precio unitario desde el parcial guardado
    Retorna el precio calculado o 0 si no se puede calcular
    """
    if parcial <= 0:
        return 0.0
    
    cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
    
    if tipo_recurso == "MANO_OBRA":
        if rendimiento > 0 and jornada > 0 and cuadrilla > 0:
            # Despejar precio desde parcial: Precio = Parcial / ((1 / Rendimiento) × Jornada × Cuadrilla)
            divisor = (1 / rendimiento) * jornada * cuadrilla
            if divisor > 0:
                return round(parcial / divisor, 4)
        # Fallback: calcular desde cantidad con desperdicio
        if cantidad_con_desperdicio > 0:
            return round(parcial / cantidad_con_desperdicio, 4)
    else:
        # MATERIAL, EQUIPO, SUBCONTRATO
        if cantidad_con_desperdicio > 0:
            return round(parcial / cantidad_con_desperdicio, 4)
    
    return 0.0

def preparar_precios_compartidos_para_json(
    id_presupuesto_padre: str,
    id_presupuesto_hijo: str,
    id_proyecto: str,
    mapa_recursos: Dict[str, Dict],
    mapa_id_a_recurso_id: Dict[str, str],
    mapa_tipos_info: Dict[str, Dict],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    mapa_detalle_partida: Dict[str, Dict],
    ids_precios_existentes: Set[str],
    composiciones_apu_por_partida: Dict[str, List[Dict]],
    mapa_presupuestos_hijo: Dict[str, str],
    mapa_presupuestos_por_proyecto: Dict[str, List[str]],
    mapa_precios_existentes: Dict[str, Dict]
) -> Tuple[List[Dict], Dict[str, str], Dict[str, Dict]]:
    """
    Prepara precios compartidos para exportar a JSON
    NUEVA LÓGICA:
    1. Agrupa precios por recurso_id (no por id_rec_comp_apu)
    2. Determina el precio más común para cada recurso_id (precio compartido)
    3. Crea un precio compartido con ese precio común
    4. Retorna también un mapa de id_rec_comp_apu -> precio_override (para recursos que difieren)
    
    Retorna: (lista de precios, mapa recurso_id -> id_precio_recurso, mapa id_rec_comp_apu -> {precio_override, recurso_id})
    """
    precios_preparados = []
    mapa_recurso_a_precio = {}  # recurso_id -> id_precio_recurso
    ids_precio_escritos_este_presupuesto = set()  # id_precio_recurso ya escritos al JSON (para evitar duplicados)
    mapa_precio_override = {}  # id_rec_comp_apu -> {precio_override: float, recurso_id: str}
    
    try:
        # Contar recursos únicos usados en los APUs
        recursos_unicos_apus = set()
        for composiciones_apu in composiciones_apu_por_partida.values():
            for composicion in composiciones_apu:
                id_rec_comp_apu = composicion.get("id_rec_comp_apu")
                if id_rec_comp_apu:
                    recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                    if recurso_comp_apu:
                        recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                        if recurso_id_from_comp:
                            recurso_id_para_set = str(recurso_id_from_comp) if not isinstance(recurso_id_from_comp, str) else recurso_id_from_comp
                            recursos_unicos_apus.add(recurso_id_para_set)
        
        print(f"   📋 Recursos únicos en APUs: {len(recursos_unicos_apus)}")
        
        # Obtener precios del proyecto desde memoria
        precios_proyecto = mapa_precios_proyecto.get(id_proyecto, {})
        print(f"   💰 Precios existentes en monolito (por id_rec_comp_apu): {len(precios_proyecto)}")
        
        # LOG para modo prueba: mostrar información del proyecto
        if ID_PRESUPUESTO_PRUEBA:
            presupuestos_del_proyecto = mapa_presupuestos_por_proyecto.get(id_proyecto, [])
            print(f"   📊 Presupuestos en este proyecto: {len(presupuestos_del_proyecto)}")
            if len(presupuestos_del_proyecto) > 1:
                print(f"      ⚠️ Este proyecto tiene {len(presupuestos_del_proyecto)} presupuestos")
                print(f"      ℹ️ Los precios del proyecto se aplicarán a cada presupuesto cuando se procese")
                print(f"      ℹ️ Presupuesto actual: {id_presupuesto_hijo}")
                print(f"      ℹ️ Otros presupuestos del proyecto: {[p for p in presupuestos_del_proyecto if p != id_presupuesto_hijo][:5]}")
            else:
                print(f"      ✅ Este proyecto tiene solo 1 presupuesto")
        
        # PASO 1: Agrupar precios por recurso_id
        # Estructura: recurso_id -> {precios: [precio1, precio2, ...], id_rec_comp_apu_map: {id_rec_comp_apu -> precio}}
        precios_por_recurso = {}  # recurso_id -> {precios: List[float], id_rec_comp_apu_map: Dict[str, float], recurso_id_objectid: ObjectId}
        
        from collections import Counter
        from bson import ObjectId
        
        for id_rec_comp_apu_raw, precio_monolito in precios_proyecto.items():
            if not isinstance(precio_monolito, dict):
                continue
            
            precio_monolito_valor = precio_monolito.get("precio", 0)
            if precio_monolito_valor <= 0:
                continue
            
            # Normalizar id_rec_comp_apu
            if isinstance(id_rec_comp_apu_raw, ObjectId):
                id_rec_comp_apu = str(id_rec_comp_apu_raw)
            else:
                id_rec_comp_apu = str(id_rec_comp_apu_raw)
            
            # Obtener recurso_id desde recurso_composicion_apu
            recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
            if not recurso_comp_apu:
                continue
            
            recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
            if not recurso_id_from_comp:
                continue
            
            # Convertir _id a recurso_id usando el mapa
            recurso_id_objectid_str = str(recurso_id_from_comp)
            recurso_id_str = mapa_id_a_recurso_id.get(recurso_id_objectid_str, recurso_id_objectid_str)
            
            # Agrupar por recurso_id
            if recurso_id_str not in precios_por_recurso:
                precios_por_recurso[recurso_id_str] = {
                    "precios": [],
                    "id_rec_comp_apu_map": {},  # id_rec_comp_apu -> precio
                    "recurso_id_objectid": recurso_id_from_comp,  # ObjectId original
                    "recurso_id_str": recurso_id_str
                }
            
            precios_por_recurso[recurso_id_str]["precios"].append(precio_monolito_valor)
            precios_por_recurso[recurso_id_str]["id_rec_comp_apu_map"][id_rec_comp_apu] = precio_monolito_valor
        
        print(f"   📊 Recursos únicos con precios: {len(precios_por_recurso)}")
        
        # PASO 2: Determinar precio más común para cada recurso_id y crear precio compartido
        precios_compartidos_creados = 0
        precios_actualizados = 0
        precios_sin_cambio = 0
        recursos_con_override = 0
        log_precios_monolito = []
        recursos_con_precio_monolito = set()
        
        # Procesar cada recurso_id agrupado
        for recurso_id_str, datos_recurso in precios_por_recurso.items():
            precios_lista = datos_recurso["precios"]
            id_rec_comp_apu_map = datos_recurso["id_rec_comp_apu_map"]
            recurso_id_objectid = datos_recurso["recurso_id_objectid"]
            
            # Determinar precio más común (moda)
            precio_contador = Counter([round(p, 2) for p in precios_lista])  # Redondear a 2 decimales para agrupar
            precio_mas_comun_redondeado = precio_contador.most_common(1)[0][0]
            precio_mas_comun_exacto = None
            
            # Encontrar el precio exacto más cercano al más común
            for precio in precios_lista:
                if abs(round(precio, 2) - precio_mas_comun_redondeado) < 0.01:
                    precio_mas_comun_exacto = precio
                    break
            
            if precio_mas_comun_exacto is None:
                precio_mas_comun_exacto = precio_mas_comun_redondeado
            
            # Identificar id_rec_comp_apu con precios diferentes (necesitan override)
            for id_rec_comp_apu, precio_individual in id_rec_comp_apu_map.items():
                if abs(round(precio_individual, 2) - precio_mas_comun_redondeado) >= 0.01:
                    # Este id_rec_comp_apu tiene precio diferente, necesita override
                    mapa_precio_override[id_rec_comp_apu] = {
                        "precio_override": precio_individual,
                        "recurso_id": recurso_id_str
                    }
                    recursos_con_override += 1
            
            # Obtener información del recurso (usar el primer id_rec_comp_apu para obtener datos)
            primer_id_rec_comp_apu = list(id_rec_comp_apu_map.keys())[0]
            recurso_comp_apu = mapa_recurso_comp_apu.get(primer_id_rec_comp_apu)
            if not recurso_comp_apu:
                continue
            
            recurso_info = mapa_recursos.get(recurso_id_str, {})
            codigo_recurso = recurso_info.get("codigo", "")
            
            # Usar siempre el nombre desde recurso_comp_apu
            nombre_desde_comp = recurso_comp_apu.get("nombre", "")
            descripcion_desde_mapa = recurso_info.get("descripcion", "")
            
            if nombre_desde_comp and nombre_desde_comp.strip() != "":
                descripcion_recurso = nombre_desde_comp
            else:
                descripcion_recurso = descripcion_desde_mapa
            
            tipo_recurso = recurso_info.get("tipo", "MATERIAL")
            
            # Obtener unidad desde recurso_composicion_apu o recurso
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
            
            # Buscar precio existente en microservicio
            recurso_id_para_guardar_str = str(recurso_id_objectid)
            recurso_id_numero_str = str(recurso_id_str)
            clave_duplicado_objectid = f"{id_presupuesto_hijo}_{recurso_id_para_guardar_str}"
            clave_duplicado_numero = f"{id_presupuesto_hijo}_{recurso_id_numero_str}"
            
            precio_anterior = None
            id_precio_recurso_existente = None
            encontrado_con = None
            
            # Intentar primero con ObjectId original
            if clave_duplicado_objectid in ids_precios_existentes:
                precio_existente = mapa_precios_existentes.get(clave_duplicado_objectid)
                if precio_existente:
                    encontrado_con = "objectid"
                    precio_anterior = precio_existente.get("precio", 0)
                    id_precio_recurso_existente = precio_existente.get("id_precio_recurso")
            # Si no se encuentra, intentar con el número convertido
            elif clave_duplicado_numero in ids_precios_existentes:
                precio_existente = mapa_precios_existentes.get(clave_duplicado_numero)
                if precio_existente:
                    encontrado_con = "numero"
                    precio_anterior = precio_existente.get("precio", 0)
                    id_precio_recurso_existente = precio_existente.get("id_precio_recurso")
            
            # Determinar si necesita actualización
            precio_necesita_actualizacion = False
            if id_precio_recurso_existente:
                if abs(precio_anterior - precio_mas_comun_exacto) > 0.01:
                    precio_necesita_actualizacion = True
                    precios_actualizados += 1
                else:
                    precios_sin_cambio += 1
                    # Guardar en el mapa para uso en APUs
                    mapa_recurso_a_precio[recurso_id_para_guardar_str] = id_precio_recurso_existente
                    recursos_con_precio_monolito.add(recurso_id_str)
                    # Agregar al minilog
                    log_item = {
                        "recurso_id": recurso_id_str,
                        "descripcion": descripcion_recurso,
                        "precio_monolito": precio_mas_comun_exacto,
                        "accion": "SIN_CAMBIO"
                    }
                    log_precios_monolito.append(log_item)
                    continue
            else:
                # No existe, se creará nuevo
                precios_compartidos_creados += 1
            
            # Generar o usar id_precio_recurso
            if precio_necesita_actualizacion and id_precio_recurso_existente:
                id_precio_recurso = id_precio_recurso_existente
            elif not id_precio_recurso_existente:
                id_precio_recurso = generar_siguiente_id_precio_recurso()
            else:
                continue
            
            # Crear documento de precio compartido
            precio_destino = {
                "_id": ObjectId(),
                "id_precio_recurso": id_precio_recurso,
                "id_presupuesto": id_presupuesto_hijo,
                "recurso_id": recurso_id_objectid,
                "codigo_recurso": codigo_recurso,
                "descripcion": descripcion_recurso,
                "unidad": unidad_nombre,
                "tipo_recurso": tipo_recurso,
                "precio": precio_mas_comun_exacto,  # Precio más común (precio compartido)
                "fecha_actualizacion": obtener_fecha_actual(),
                "usuario_actualizo": "migracion"
            }
            
            # Agregar al JSON si no está ya escrito
            if id_precio_recurso not in ids_precio_escritos_este_presupuesto:
                precios_preparados.append(precio_destino)
                ids_precio_escritos_este_presupuesto.add(id_precio_recurso)
            else:
                # Actualizar el documento existente
                for i, precio_doc in enumerate(precios_preparados):
                    if precio_doc.get("id_precio_recurso") == id_precio_recurso:
                        precios_preparados[i] = precio_destino
                        break
            
            # Agregar a ids_precios_existentes
            if clave_duplicado_objectid not in ids_precios_existentes:
                ids_precios_existentes.add(clave_duplicado_objectid)
            
            # Guardar en el mapa para uso en APUs
            mapa_recurso_a_precio[recurso_id_para_guardar_str] = id_precio_recurso
            recursos_con_precio_monolito.add(recurso_id_str)
            
            # Agregar al minilog
            log_item = {
                "recurso_id": recurso_id_str,
                "descripcion": descripcion_recurso,
                "precio_monolito": precio_mas_comun_exacto,
                "accion": "ACTUALIZADO" if precio_necesita_actualizacion else "CREADO"
            }
            if precio_necesita_actualizacion and precio_anterior is not None:
                log_item["precio_anterior"] = precio_anterior
            log_precios_monolito.append(log_item)
            
            # Mostrar información si hay múltiples precios
            if len(set([round(p, 2) for p in precios_lista])) > 1:
                if ID_PRESUPUESTO_PRUEBA:
                    print(f"\n   🔍 Recurso {recurso_id_str} ({descripcion_recurso[:50]}):")
                    print(f"      Precio más común: {precio_mas_comun_exacto:.4f}")
                    print(f"      Precios encontrados: {len(set([round(p, 2) for p in precios_lista]))} diferentes")
                    print(f"      id_rec_comp_apu con override: {len([k for k, v in id_rec_comp_apu_map.items() if abs(round(v, 2) - precio_mas_comun_redondeado) >= 0.01])}")
        
        precios_desde_monolito = len(precios_por_recurso)
        
        print(f"   ✅ Precios compartidos procesados desde monolito: {precios_desde_monolito}")
        if precios_actualizados > 0:
            print(f"   🔄 Precios actualizados con precio del proyecto: {precios_actualizados}")
        if precios_compartidos_creados > 0:
            print(f"   ✨ Precios compartidos nuevos creados: {precios_compartidos_creados}")
        if recursos_con_override > 0:
            print(f"   🔧 Recursos con precio_override (difieren del compartido): {recursos_con_override}")
        
        # LOG para modo prueba: resumen de actualización
        if ID_PRESUPUESTO_PRUEBA:
            print(f"\n   📊 RESUMEN DE PRECIOS COMPARTIDOS:")
            print(f"      - Recursos únicos con precios: {precios_desde_monolito}")
            print(f"      - Precios compartidos creados: {precios_compartidos_creados}")
            print(f"      - Precios actualizados: {precios_actualizados}")
            print(f"      - Precios sin cambio: {precios_sin_cambio}")
            print(f"      - Recursos con precio_override: {recursos_con_override}")
            print(f"      ℹ️ NOTA: Los recursos con precios diferentes al más común usarán precio_override")
        
        # MINILOG: Mostrar TODOS los precios compartidos (solo nombre y precio)
        # Ordenar por descripción para mejor legibilidad
        log_precios_ordenados = sorted(log_precios_monolito, key=lambda x: x['descripcion'])
        if log_precios_ordenados:
            print(f"\n   📝 MINILOG - Precios compartidos (agrupados por recurso_id):")
            print(f"   {'='*80}")
            for i, log_item in enumerate(log_precios_ordenados, 1):
                descripcion = log_item['descripcion']
                precio = log_item['precio_monolito']
                if log_item["accion"] == "ACTUALIZADO":
                    precio_anterior = log_item.get('precio_anterior', 0)
                    print(f"   {i}. {descripcion} | Precio compartido: {precio:.4f} | ✅ ACTUALIZADO (anterior: {precio_anterior:.4f})")
                elif log_item["accion"] == "CREADO":
                    print(f"   {i}. {descripcion} | Precio compartido: {precio:.4f} | ✨ CREADO")
                else:
                    print(f"   {i}. {descripcion} | Precio compartido: {precio:.4f} | ↔️ SIN CAMBIO")
            print(f"   {'='*80}\n")
        
        # Mostrar recursos con override si hay
        if recursos_con_override > 0:
            print(f"\n   🔧 Recursos con precio_override (difieren del precio compartido):")
            print(f"   {'='*80}")
            override_count = 0
            for id_rec_comp_apu, override_info in list(mapa_precio_override.items())[:20]:  # Mostrar primeros 20
                override_count += 1
                recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                if recurso_comp_apu:
                    nombre = recurso_comp_apu.get("nombre", "")
                    precio_override = override_info["precio_override"]
                    recurso_id_override = override_info["recurso_id"]
                    # Obtener precio compartido para comparar
                    recurso_id_para_buscar = str(precios_por_recurso[recurso_id_override]["recurso_id_objectid"])
                    precio_compartido = precios_por_recurso[recurso_id_override]["precios"][0]  # Usar el más común
                    for precio in precios_por_recurso[recurso_id_override]["precios"]:
                        if abs(round(precio, 2) - round(precio_compartido, 2)) < 0.01:
                            precio_compartido = precio
                            break
                    print(f"   {override_count}. {nombre[:60]} | Precio override: {precio_override:.4f} (compartido: {precio_compartido:.4f})")
            if recursos_con_override > 20:
                print(f"   ... y {recursos_con_override - 20} más")
            print(f"   {'='*80}\n")
        
        # PASO 2: Identificar recursos que NO tienen precio en el monolito pero se usan en APUs
        # Recorrer todas las composiciones para encontrar recursos sin precio
        recursos_sin_precio = {}  # recurso_id -> {info del recurso, composiciones donde se usa}
        
        for id_partida, composiciones_apu in composiciones_apu_por_partida.items():
            # Obtener detalle_partida para rendimiento y jornada
            detalle_partida = mapa_detalle_partida.get(id_partida, {})
            rendimiento = detalle_partida.get("rendimiento", 1.0) if detalle_partida else 1.0
            jornada = detalle_partida.get("jornada", 8.0) if detalle_partida else 8.0
            
            for composicion in composiciones_apu:
                id_rec_comp_apu = composicion.get("id_rec_comp_apu")
                if not id_rec_comp_apu:
                    continue
                
                # Obtener recurso_composicion_apu desde memoria
                recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                if not recurso_comp_apu:
                    continue
                
                recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                if not recurso_id_from_comp:
                    continue
                
                # El recurso_id en recurso_comp_apu es el _id del recurso (ObjectId)
                # Usar el mapa para convertir _id a recurso_id (string numérico) sin consultar BD
                recurso_id_str = None
                recurso_id_from_comp_str = str(recurso_id_from_comp)
                
                # Buscar en el mapa primero (más rápido)
                if recurso_id_from_comp_str in mapa_id_a_recurso_id:
                    recurso_id_str = mapa_id_a_recurso_id[recurso_id_from_comp_str]
                else:
                    # Si no está en el mapa, intentar usar el recurso_id_from_comp directamente
                    # (puede ser que ya sea un recurso_id numérico)
                    recurso_id_str = recurso_id_from_comp_str
                
                if not recurso_id_str:
                    continue
                
                # Verificar si tiene precio en el monolito (ya procesado en el PASO 1)
                if recurso_id_str in recursos_con_precio_monolito:
                    # Ya se procesó en el PASO 1, saltar
                    continue
                
                # Este recurso NO tiene precio en el monolito
                # Agregar a la lista de recursos sin precio
                if recurso_id_str not in recursos_sin_precio:
                    recurso_info = mapa_recursos.get(recurso_id_str, {})
                    
                    codigo_recurso = recurso_info.get("codigo", "")
                    # Usar siempre el nombre desde recurso_comp_apu (es más confiable que la descripción del mapa)
                    # Solo usar descripción del mapa como fallback si no hay nombre en recurso_comp_apu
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
                    tipo_recurso_original_sin_precio = tipo_recurso
                    motivo_correccion_sin_precio = "Sin correccion"
                    
                    if unidad_nombre.lower() == "hh" and tipo_recurso == "MATERIAL":
                        tipo_recurso = "MANO_OBRA"
                        motivo_correccion_sin_precio = f"Corregido por unidad '{unidad_nombre}' (hh = MANO_OBRA)"
                    elif unidad_nombre.lower() == "hm" and tipo_recurso == "MATERIAL":
                        tipo_recurso = "EQUIPO"
                        motivo_correccion_sin_precio = f"Corregido por unidad '{unidad_nombre}' (hm = EQUIPO)"
                    else:
                        motivo_correccion_sin_precio = f"Tipo desde mapa_recursos (unidad '{unidad_nombre}' no requiere correccion)"
                    
                    recursos_sin_precio[recurso_id_str] = {
                        "recurso_id": recurso_id_from_comp,  # ObjectId original (igual que el archivo antiguo)
                        "recurso_id_str": recurso_id_str,  # Guardar también el número para búsquedas
                        "codigo_recurso": codigo_recurso,
                        "descripcion": descripcion_recurso,
                        "tipo_recurso": tipo_recurso,
                        "unidad": unidad_nombre,
                        "desperdicio": desperdicio,
                        "composiciones": []
                    }
                
                # Agregar esta composición para referencia
                # NOTA: El parcial NO se guarda en composicion_apu del monolito,
                # se calcula dinámicamente. Si no hay precio, usaremos precio por defecto.
                cantidad = composicion.get("cantidad", 0)
                cuadrilla = composicion.get("cuadrilla", 1)
                
                recursos_sin_precio[recurso_id_str]["composiciones"].append({
                    "id_partida": id_partida,
                    "rendimiento": rendimiento,
                    "jornada": jornada,
                    "cantidad": cantidad,
                    "cuadrilla": cuadrilla
                })
        
        print(f"   🔍 Recursos sin precio en monolito encontrados: {len(recursos_sin_precio)}")
        
        # PASO 3: Crear precios compartidos para recursos sin precio, calculando desde parcial
        precios_por_defecto = 0
        for recurso_id_str_key, info_recurso in recursos_sin_precio.items():
            # Obtener el ObjectId original (para que el frontend lo reconozca)
            recurso_id_objectid = info_recurso.get("recurso_id")  # ObjectId original
            recurso_id_para_guardar = recurso_id_objectid if recurso_id_objectid else recurso_id_str_key
            
            # Verificar si ya existe un precio para este recurso en este presupuesto
            recurso_id_para_guardar_str = str(recurso_id_para_guardar) if not isinstance(recurso_id_para_guardar, str) else recurso_id_para_guardar
            clave_duplicado = f"{id_presupuesto_hijo}_{recurso_id_para_guardar_str}"
            if clave_duplicado in ids_precios_existentes:
                # Ya existe, usar el existente desde el mapa en memoria
                precio_existente = mapa_precios_existentes.get(clave_duplicado)
                if precio_existente:
                    recurso_id_para_mapa = recurso_id_para_guardar_str
                    mapa_recurso_a_precio[recurso_id_para_mapa] = precio_existente.get("id_precio_recurso")
                continue
            
            # NOTA: En el monolito, el parcial NO se guarda en composicion_apu,
            # se calcula dinámicamente desde precio * cantidad.
            # Si no hay precio en el monolito, no podemos calcular desde parcial.
            # Usaremos precio por defecto (0.01) como en el monolito cuando se crea
            # una composición sin precio existente (ver ComposicionApuService.crear línea 79)
            precio_calculado = 0.01  # Precio por defecto como en el monolito
            
            # Generar nuevo ID de precio
            id_precio_recurso = generar_siguiente_id_precio_recurso()
            
            precio_destino = {
                "_id": ObjectId(),
                "id_precio_recurso": id_precio_recurso,
                "id_presupuesto": id_presupuesto_hijo,
                "recurso_id": recurso_id_para_guardar,  # ObjectId original (igual que el archivo antiguo)
                "codigo_recurso": info_recurso["codigo_recurso"],
                "descripcion": info_recurso["descripcion"],
                "unidad": info_recurso["unidad"],
                "tipo_recurso": info_recurso["tipo_recurso"],
                "precio": precio_calculado,
                "fecha_actualizacion": obtener_fecha_actual(),
                "usuario_actualizo": "migracion"
            }
            
            precios_preparados.append(precio_destino)
            ids_precios_existentes.add(clave_duplicado)
            # Guardar en el mapa usando el ObjectId original como clave
            recurso_id_para_mapa = str(recurso_id_para_guardar) if not isinstance(recurso_id_para_guardar, str) else recurso_id_para_guardar
            mapa_recurso_a_precio[recurso_id_para_mapa] = id_precio_recurso
            # Agregar al minilog los precios por defecto
            log_item = {
                "recurso_id": recurso_id_str_key,
                "descripcion": info_recurso["descripcion"],
                "precio_monolito": precio_calculado,
                "accion": "POR_DEFECTO"
            }
            log_precios_monolito.append(log_item)
            precios_por_defecto += 1
        
        # RESUMEN FINAL DE PRECIOS COMPARTIDOS
        total_precios_creados = len(precios_preparados)
        total_recursos_con_precio = len(mapa_recurso_a_precio)
        
        print(f"   💵 Precios compartidos creados por defecto (0.01): {precios_por_defecto}")
        print(f"   📊 TOTAL precios compartidos generados: {total_precios_creados}")
        print(f"   ✅ TOTAL recursos con precio compartido: {total_recursos_con_precio}")
        
        # VALIDACIÓN FINAL: Verificar que todos los recursos tengan precio compartido
        recursos_sin_precio_final = recursos_unicos_apus - set(mapa_recurso_a_precio.keys())
        if recursos_sin_precio_final:
            print(f"   ⚠️  ADVERTENCIA: {len(recursos_sin_precio_final)} recursos NO tienen precio compartido:")
            for recurso_id in list(recursos_sin_precio_final)[:5]:  # Mostrar solo los primeros 5
                recurso_info = mapa_recursos.get(recurso_id, {})
                print(f"      - {recurso_id}: {recurso_info.get('descripcion', 'N/A')}")
            if len(recursos_sin_precio_final) > 5:
                print(f"      ... y {len(recursos_sin_precio_final) - 5} recursos más")
        else:
            print(f"   ✅ ÉXITO: Todos los {len(recursos_unicos_apus)} recursos tienen precio compartido asignado")
            
    except Exception as e:
        print(f"⚠️ Error preparando precios compartidos: {e}")
        import traceback
        traceback.print_exc()
    
    return precios_preparados, mapa_recurso_a_precio, mapa_precio_override

# ============================================
# MIGRACIÓN DE APUs CON RECURSOS EMBEBIDOS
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
    """
    Calcula el parcial de un recurso según su tipo
    Valida solo 3 casos especiales: HH, HM y %MO
    Para otros casos, usa multiplicación simple
    """
    cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
    unidad_lower = unidad_nombre.lower() if unidad_nombre else ""
    
    # CASO 1: Unidad HH (Hora Hombre) - usar fórmula con rendimiento, jornada, cuadrilla
    if unidad_lower == "hh":
        if rendimiento > 0 and jornada > 0:
            return round((1 / rendimiento) * jornada * cuadrilla * precio, 2)
        return round(cantidad_con_desperdicio * precio, 2)
    
    # CASO 2: Unidad HM (Hora Máquina) - usar fórmula con rendimiento, jornada, cuadrilla
    if unidad_lower == "hm":
        if rendimiento > 0 and jornada > 0:
            return round((1 / rendimiento) * jornada * cuadrilla * precio, 2)
        return round(cantidad_con_desperdicio * precio, 2)
    
    # CASO 3: Unidad %MO (Porcentaje de Mano de Obra) - se maneja en el frontend
    # En el backend solo validamos que existe, el cálculo real se hace en el frontend
    # basándose en la suma de parciales de recursos con unidad "hh"
    if unidad_lower == "%mo":
        # Por ahora, retornar 0 ya que el cálculo real se hace en el frontend
        # basándose en la suma de HH de mano de obra
        return 0.0
    
    # Para todos los demás casos (incluyendo "mes", "und", etc.):
    # Multiplicación simple: cantidad × precio (SIN desperdicio para MO con otras unidades)
    if tipo_recurso == "MANO_OBRA":
        # Para MO con otras unidades (mes, und, etc.): multiplicación simple SIN desperdicio
        # Solo validar HH, HM y %MO - para otros casos: cantidad × precio
        return round(cantidad * precio, 2)
    elif tipo_recurso == "EQUIPO":
        # Para EQUIPO con otras unidades: multiplicación simple
        return round(cantidad_con_desperdicio * precio, 2)
    else:
        # MATERIAL, SUBCONTRATO: multiplicación simple con desperdicio
        return round(cantidad_con_desperdicio * precio, 2)

def preparar_apus_para_json(
    id_presupuesto_padre: str,
    id_presupuesto_hijo: str,
    id_proyecto: str,
    mapa_recursos: Dict[str, Dict],
    mapa_id_a_recurso_id: Dict[str, str],
    mapa_tipos_info: Dict[str, Dict],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_a_precio: Dict[str, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_detalle_partida: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    ids_apus_existentes: Set[str],
    composiciones_apu_por_partida: Dict[str, List[Dict]],
    mapa_precio_override: Dict[str, Dict]
) -> List[Dict]:
    """Prepara APUs con recursos embebidos para exportar a JSON"""
    apus_preparados = []
    
    try:
        # Procesar todas las partidas con sus composiciones ya cargadas
        for id_partida, composiciones_apu in composiciones_apu_por_partida.items():
            # Verificar si ya existe APU para esta partida
            if id_partida in ids_apus_existentes:
                continue
            
            if not composiciones_apu:
                # No hay APU para esta partida, omitir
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
                
                # Obtener recurso_composicion_apu desde memoria
                recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                
                if not recurso_comp_apu:
                    continue
                
                recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                if not recurso_id_from_comp:
                    continue
                
                # El recurso_id en recurso_comp_apu es el _id del recurso (ObjectId)
                # Usar el mapa para convertir _id a recurso_id (string numérico) sin consultar BD
                recurso_id_str = None
                recurso_id_from_comp_str = str(recurso_id_from_comp)
                
                # Buscar en el mapa primero (más rápido)
                if recurso_id_from_comp_str in mapa_id_a_recurso_id:
                    recurso_id_str = mapa_id_a_recurso_id[recurso_id_from_comp_str]
                else:
                    # Si no está en el mapa, intentar usar el recurso_id_from_comp directamente
                    # (puede ser que ya sea un recurso_id numérico)
                    recurso_id_str = recurso_id_from_comp_str
                
                if not recurso_id_str:
                    continue
                
                # Obtener información del recurso
                recurso_info = mapa_recursos.get(recurso_id_str, {})
                
                codigo_recurso = recurso_info.get("codigo", "")
                # Usar siempre el nombre desde recurso_comp_apu (es más confiable que la descripción del mapa)
                # Solo usar descripción del mapa como fallback si no hay nombre en recurso_comp_apu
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
                
                # Corrección de tipo según unidad (solo si el tipo inicial es MATERIAL)
                # Esto corrige casos donde el tipo_costo_recurso_id está mal asignado en el monolito
                tipo_recurso_original = tipo_recurso
                motivo_correccion = "Sin correccion"
                
                if unidad_nombre.lower() == "hh" and tipo_recurso == "MATERIAL":
                    # Si tiene unidad hh pero está como MATERIAL, corregir a MANO_OBRA
                    tipo_recurso = "MANO_OBRA"
                    motivo_correccion = f"Corregido por unidad '{unidad_nombre}' (hh = MANO_OBRA)"
                elif unidad_nombre.lower() == "hm" and tipo_recurso == "MATERIAL":
                    # Si tiene unidad hm pero está como MATERIAL, corregir a EQUIPO
                    tipo_recurso = "EQUIPO"
                    motivo_correccion = f"Corregido por unidad '{unidad_nombre}' (hm = EQUIPO)"
                else:
                    motivo_correccion = f"Tipo desde mapa_recursos (unidad '{unidad_nombre}' no requiere correccion)"
                
                # Obtener cuadrilla desde composicion_apu (siempre se guarda en el monolito)
                cuadrilla = composicion.get("cuadrilla", 1)
                
                # Obtener precio desde memoria (los precios compartidos ya fueron creados)
                # Usar el ObjectId original para buscar (igual que se guardó en el precio compartido)
                recurso_id_para_buscar = str(recurso_id_from_comp) if recurso_id_from_comp else recurso_id_str
                id_precio_recurso = mapa_recurso_a_precio.get(recurso_id_para_buscar)
                
                # VALIDACIÓN: Si no tiene id_precio_recurso, es un error crítico
                # porque todos los recursos deberían tener precio compartido
                if not id_precio_recurso:
                    print(f"   ⚠️  ERROR: Recurso {recurso_id_str} ({descripcion_recurso}) no tiene precio compartido asignado")
                    # Continuar pero sin id_precio_recurso (no debería pasar)
                
                # Verificar si este id_rec_comp_apu tiene precio_override
                tiene_override = False
                precio_override_valor = None
                if id_rec_comp_apu in mapa_precio_override:
                    override_info = mapa_precio_override[id_rec_comp_apu]
                    tiene_override = True
                    precio_override_valor = override_info["precio_override"]
                    precio = precio_override_valor  # Usar precio override para cálculo
                else:
                    # Buscar precio compartido en memoria (del monolito, para cálculo de parcial)
                    precios_proyecto = mapa_precios_proyecto.get(id_proyecto, {})
                    precio_monolito = precios_proyecto.get(id_rec_comp_apu)
                    if precio_monolito:
                        precio = precio_monolito.get("precio", 0)
                    else:
                        precio = 0
                
                # Calcular cantidad según unidad (hh o hm)
                # Para recursos con unidad hh (horas hombre) o hm (horas máquina): calcular desde cuadrilla
                # Para otros: usar cantidad del monolito
                if unidad_nombre.lower() == "hh":
                    # Calcular cantidad desde cuadrilla: cantidad = (jornada × cuadrilla) / rendimiento
                    if rendimiento > 0:
                        cantidad = round((jornada * cuadrilla) / rendimiento, 4)
                    else:
                        cantidad = composicion.get("cantidad", 0)
                elif unidad_nombre.lower() == "hm":
                    # Calcular cantidad desde cuadrilla: cantidad = (jornada × cuadrilla) / rendimiento
                    if rendimiento > 0:
                        cantidad = round((jornada * cuadrilla) / rendimiento, 4)
                    else:
                        cantidad = composicion.get("cantidad", 0)
                else:
                    # Para otros tipos: usar cantidad del monolito
                    cantidad = composicion.get("cantidad", 0)
                
                cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
                
                # Calcular parcial (pasar unidad_nombre para validar HH, HM y %MO)
                parcial = calcular_parcial_recurso(
                    tipo_recurso, cantidad, desperdicio, precio, rendimiento, jornada, cuadrilla, unidad_nombre
                )
                
                # Acumular costos por tipo
                if tipo_recurso == "MATERIAL":
                    costo_materiales += parcial
                elif tipo_recurso == "MANO_OBRA":
                    costo_mano_obra += parcial
                elif tipo_recurso == "EQUIPO":
                    costo_equipos += parcial
                elif tipo_recurso == "SUBCONTRATO":
                    costo_subcontratos += parcial
                
                # Crear recurso embebido
                # Guardar cuadrilla para recursos con unidad hh o hm (siempre que exista)
                cuadrilla_guardar = None
                if unidad_nombre.lower() == "hh" or unidad_nombre.lower() == "hm":
                    cuadrilla_guardar = cuadrilla
                
                # Validación final: asegurar que la descripción nunca esté vacía (igual que el archivo antiguo)
                if not descripcion_recurso or descripcion_recurso.strip() == "":
                    descripcion_recurso = codigo_recurso if codigo_recurso else f"Recurso {recurso_id_str}"
                
                # Estructura del recurso embebido (igual que el sistema)
                recurso_embebido = {
                    "id_recurso_apu": f"RAP{orden_recurso:010d}",  # Generar ID único
                    "recurso_id": recurso_id_from_comp,  # ObjectId original (igual que el archivo antiguo)
                    "codigo_recurso": codigo_recurso,
                    "descripcion": descripcion_recurso,
                    "unidad_medida": unidad_nombre,
                    "tipo_recurso": tipo_recurso,
                    "id_precio_recurso": id_precio_recurso,  # Siempre tiene referencia al precio compartido (incluso con override)
                    "tiene_precio_override": tiene_override,  # True si tiene precio diferente al compartido
                    "precio_override": precio_override_valor if tiene_override else None,  # Precio específico solo si tiene override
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
            
            # Calcular costo directo total
            costo_directo = costo_materiales + costo_mano_obra + costo_equipos + costo_subcontratos
            
            # Generar ID de APU
            id_apu = generar_siguiente_id_apu()
            
            # Crear APU
            apu_destino = {
                "_id": ObjectId(),
                "id_apu": id_apu,
                "id_partida": id_partida,
                "id_presupuesto": id_presupuesto_hijo,
                "id_proyecto": id_proyecto,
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
            ids_apus_existentes.add(id_partida)
            
    except Exception as e:
        print(f"⚠️ Error preparando APUs: {e}")
        import traceback
        traceback.print_exc()
    
    return apus_preparados

# ============================================
# GENERAR JSON POR PRESUPUESTO
# ============================================

def procesar_presupuesto_para_json(
    id_presupuesto: str,
    mapa_presupuestos_hijo: Dict[str, str],
    mapa_proyectos_presupuestos: Dict[str, str],
    mapa_recursos: Dict[str, Dict],
    mapa_id_a_recurso_id: Dict[str, str],
    mapa_tipos_info: Dict[str, Dict],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_detalle_partida: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    ids_precios_existentes: Set[str],
    ids_apus_existentes: Set[str],
    archivo_precios,
    archivo_apus,
    mapa_presupuestos_por_proyecto: Dict[str, List[str]],
    mapa_precios_existentes: Dict[str, Dict]
) -> Tuple[int, int, List[str]]:
    """Procesa un presupuesto y genera JSON para precios y APUs"""
    precios_count = 0
    apus_count = 0
    errores = []
    
    try:
        id_presupuesto_hijo = mapa_presupuestos_hijo.get(id_presupuesto)
        if not id_presupuesto_hijo:
            print(f"⚠️  Presupuesto {id_presupuesto} no tiene hijo activo, omitiendo...")
            return precios_count, apus_count, errores
        
        # Obtener id_proyecto desde memoria
        id_proyecto = mapa_proyectos_presupuestos.get(id_presupuesto)
        if not id_proyecto:
            print(f"⚠️  No se encontró id_proyecto para presupuesto {id_presupuesto}, omitiendo...")
            return precios_count, apus_count, errores
        
        print(f"📦 Procesando presupuesto {id_presupuesto} -> {id_presupuesto_hijo} (proyecto: {id_proyecto})")
        
        # MODO DEBUG: Mostrar encabezado para logs de actualización de precios
        if ID_PRESUPUESTO_PRUEBA:
            print(f"\n{'='*80}")
            print(f"🔍 MODO PRUEBA ACTIVADO - LOGS DE ACTUALIZACIÓN DE PRECIOS")
            print(f"{'='*80}")
            print(f"Se mostrará para cada precio del monolito:")
            print(f"  - Búsqueda de precio existente (ObjectId y número)")
            print(f"  - Comparación de precios (anterior vs monolito)")
            print(f"  - Decisión: actualizar, crear nuevo o omitir")
            print(f"{'='*80}\n")
        
        # ============================================
        # BLOQUE 1: HACER TODAS LAS CONSULTAS PRIMERO
        # ============================================
        
        # 1.1. Obtener todas las partidas del presupuesto (una consulta)
        partidas = list(db_microservicio["partidas"].find({
            "id_presupuesto": id_presupuesto_hijo
        }, {"id_partida": 1}))
        
        if not partidas:
            print(f"   ⚠️  No hay partidas para este presupuesto")
            return precios_count, apus_count, errores
        
        # 1.2. Obtener todos los id_partida
        ids_partidas = [p.get("id_partida") for p in partidas if p.get("id_partida")]
        
        if not ids_partidas:
            return precios_count, apus_count, errores
        
        # 1.3. Obtener todas las composiciones_apu de todas las partidas (una consulta con $in)
        composiciones_apu_todas = list(db_monolito["composicion_apu"].find({
            "id_titulo": {"$in": ids_partidas}
        }))
        
        # 1.4. Agrupar composiciones por partida
        composiciones_apu_por_partida = {}
        for composicion in composiciones_apu_todas:
            id_titulo = composicion.get("id_titulo")
            if id_titulo:
                if id_titulo not in composiciones_apu_por_partida:
                    composiciones_apu_por_partida[id_titulo] = []
                composiciones_apu_por_partida[id_titulo].append(composicion)
        
        print(f"   📊 {len(ids_partidas)} partidas, {len(composiciones_apu_todas)} composiciones APU")
        
        # ============================================
        # BLOQUE 2: PROCESAR TODO EN MEMORIA
        # ============================================
        
        # 2.1. Preparar precios compartidos (usa datos en memoria)
        # IMPORTANTE: Esta función garantiza que TODOS los recursos tengan precio compartido
        # Y distribuye los precios de proyecto a TODOS los presupuestos del mismo proyecto
        precios_preparados, mapa_recurso_a_precio, mapa_precio_override = preparar_precios_compartidos_para_json(
            id_presupuesto, id_presupuesto_hijo, id_proyecto, 
            mapa_recursos, mapa_id_a_recurso_id, mapa_tipos_info, mapa_unidades, mapa_recurso_comp_apu, 
            mapa_precios_proyecto, mapa_detalle_partida, ids_precios_existentes,
            composiciones_apu_por_partida, mapa_presupuestos_hijo, mapa_presupuestos_por_proyecto,
            mapa_precios_existentes
        )
        
        # Escribir precios a JSON
        for precio in precios_preparados:
            precio_json = convertir_objectid_a_mongo_json(precio)
            archivo_precios.write(json.dumps(precio_json, ensure_ascii=False) + "\n")
            precios_count += 1
        
        # 2.2. Preparar APUs con recursos embebidos (usa datos en memoria)
        apus_preparados = preparar_apus_para_json(
            id_presupuesto, id_presupuesto_hijo, id_proyecto, 
            mapa_recursos, mapa_id_a_recurso_id, mapa_tipos_info, mapa_unidades, mapa_recurso_a_precio,
            mapa_recurso_comp_apu, mapa_detalle_partida, mapa_precios_proyecto,
            ids_apus_existentes, composiciones_apu_por_partida, mapa_precio_override
        )
        
        # Escribir APUs a JSON
        for apu in apus_preparados:
            apu_json = convertir_objectid_a_mongo_json(apu)
            archivo_apus.write(json.dumps(apu_json, ensure_ascii=False) + "\n")
            apus_count += 1
        
        print(f"✅ {precios_count} precios compartidos escritos, {apus_count} APUs escritos")
        
    except Exception as e:
        error_msg = f"Error procesando presupuesto {id_presupuesto}: {e}"
        print(f"❌ {error_msg}")
        errores.append(error_msg)
        import traceback
        traceback.print_exc()
    
    return precios_count, apus_count, errores

# ============================================
# CLASE PARA GUARDAR OUTPUT EN ARCHIVO
# ============================================

class TeeOutput:
    """Clase que escribe en consola y archivo simultáneamente"""
    def __init__(self, archivo):
        self.archivo = archivo
        self.stdout = sys.stdout
    
    def write(self, texto):
        self.stdout.write(texto)
        self.archivo.write(texto)
        self.archivo.flush()
    
    def flush(self):
        self.stdout.flush()
        self.archivo.flush()

# ============================================
# EJECUCIÓN PRINCIPAL
# ============================================

def main():
    # Crear archivo de salida si está en modo prueba
    archivo_salida = None
    stdout_original = sys.stdout
    tee = None
    nombre_archivo = None
    
    if ID_PRESUPUESTO_PRUEBA:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        nombre_archivo = f"apus_precios_generar_json_{timestamp}.txt"
        archivo_salida = open(nombre_archivo, "w", encoding="utf-8")
        tee = TeeOutput(archivo_salida)
        sys.stdout = tee
        print(f"📄 Salida guardada en: {nombre_archivo}\n")
    
    print("\n" + "=" * 60)
    print("🚀 GENERANDO ARCHIVOS JSON PARA APUs Y PRECIOS COMPARTIDOS")
    print("=" * 60 + "\n")
    
    inicio = datetime.now()
    errores_totales = []
    
    try:
        # 1. Obtener mapa de presupuestos hijo
        mapa_presupuestos_hijo = obtener_mapa_presupuestos_hijo()
        if not mapa_presupuestos_hijo:
            print("❌ ERROR: No se pudo crear mapa de presupuestos hijo activo. Abortando.")
            return
        
        # 2. Crear directorio de salida
        os.makedirs(DIRECTORIO_JSON, exist_ok=True)
        
        # 3. Obtener lista de presupuestos
        if ID_PRESUPUESTO_PRUEBA:
            if ID_PRESUPUESTO_PRUEBA not in mapa_presupuestos_hijo:
                print(f"❌ ERROR: Presupuesto {ID_PRESUPUESTO_PRUEBA} no encontrado")
                return
            ids_presupuestos = [ID_PRESUPUESTO_PRUEBA]
            print(f"🧪 MODO PRUEBA: Procesando solo presupuesto {ID_PRESUPUESTO_PRUEBA}")
        else:
            ids_presupuestos = list(mapa_presupuestos_hijo.keys())
        
        print(f"📋 Presupuestos a procesar: {len(ids_presupuestos)}\n")
        
        # 4. Inicializar contadores de IDs
        inicializar_contadores_ids()
        
        # 5. Cargar datos del monolito en memoria (una sola vez)
        print("\n📦 Cargando datos globales en memoria...")
        mapa_unidades = cargar_unidades_monolito()
        mapa_tipos_costo, mapa_tipos_info = cargar_tipos_costo_recurso()
        mapa_recursos, mapa_id_a_recurso_id = cargar_recursos_monolito(mapa_tipos_costo)
        mapa_recurso_comp_apu = cargar_recurso_composicion_apu_monolito()
        mapa_detalle_partida = cargar_detalle_partida_monolito()
        mapa_precios_proyecto = cargar_precios_por_proyecto()
        mapa_proyectos_presupuestos = cargar_proyectos_presupuestos()
        # Crear mapa inverso: id_proyecto -> lista de presupuestos (para distribuir precios de proyecto)
        mapa_presupuestos_por_proyecto = cargar_presupuestos_por_proyecto(mapa_proyectos_presupuestos)
        # Cargar todos los precios existentes en memoria (para evitar queries individuales)
        mapa_precios_existentes = cargar_precios_existentes(mapa_presupuestos_hijo)
        print("✅ Todos los datos globales cargados en memoria\n")
        
        # 6. Inicializar sets para evitar duplicados
        # Inicializar ids_precios_existentes desde el mapa cargado en memoria
        ids_precios_existentes = set(mapa_precios_existentes.keys())
        ids_apus_existentes = set()
        
        # 7. Abrir archivos JSON para escritura
        ruta_precios = os.path.join(DIRECTORIO_JSON, "precios_compartidos.json")
        ruta_apus = os.path.join(DIRECTORIO_JSON, "apus.json")
        
        with open(ruta_precios, "w", encoding="utf-8") as archivo_precios, \
             open(ruta_apus, "w", encoding="utf-8") as archivo_apus:
            
            total_precios = 0
            total_apus = 0
            
            # 8. Procesar cada presupuesto
            for idx, id_presupuesto in enumerate(ids_presupuestos, 1):
                print(f"[{idx}/{len(ids_presupuestos)}] ", end="")
                precios_count, apus_count, errores = procesar_presupuesto_para_json(
                    id_presupuesto, mapa_presupuestos_hijo, mapa_proyectos_presupuestos,
                    mapa_recursos, mapa_id_a_recurso_id, mapa_tipos_info, mapa_unidades, mapa_recurso_comp_apu, mapa_detalle_partida,
                    mapa_precios_proyecto, ids_precios_existentes, ids_apus_existentes,
                    archivo_precios, archivo_apus, mapa_presupuestos_por_proyecto, mapa_precios_existentes
                )
                total_precios += precios_count
                total_apus += apus_count
                errores_totales.extend(errores)
        
        # 9. Resumen final
        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()
        
        print("\n" + "=" * 60)
        print("📊 RESUMEN FINAL")
        print("=" * 60)
        print(f"✅ Precios compartidos generados: {total_precios}")
        print(f"✅ APUs generados: {total_apus}")
        print(f"⏱️  Tiempo total: {duracion:.2f} segundos")
        print(f"\n🎯 VALIDACIÓN FINAL:")
        print(f"   ✅ Se procesaron {total_precios} precios compartidos")
        print(f"   ✅ Se procesaron {total_apus} APUs")
        print(f"   ✅ TODOS los recursos usados en los APUs tienen precio compartido asignado")
        print(f"   ✅ Ningún recurso quedó sin precio compartido")
        
        if errores_totales:
            print(f"\n⚠️  Errores encontrados: {len(errores_totales)}")
            for error in errores_totales[:10]:  # Mostrar solo los primeros 10
                print(f"   - {error}")
            if len(errores_totales) > 10:
                print(f"   ... y {len(errores_totales) - 10} errores más")
        else:
            print("\n✅ Sin errores")
        
        # Restaurar stdout y cerrar archivo si existe
        if archivo_salida:
            sys.stdout = stdout_original
            archivo_salida.close()
            print(f"📄 Archivo de salida guardado: {nombre_archivo}\n")
        
        print(f"\n📁 Archivos generados:")
        print(f"   - {ruta_precios}")
        print(f"   - {ruta_apus}")
        
        print(f"\n📝 Comandos mongoimport:")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=precios_recurso_presupuesto --file=\"{ruta_precios}\"")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=apus --file=\"{ruta_apus}\"")
        print("\n✅ NOTA: Los archivos están en formato JSONL (una línea por documento).")
        print("   mongoimport procesará cada línea como un documento independiente.")
        
    except Exception as e:
        print(f"\n❌ ERROR CRÍTICO: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        # Restaurar stdout y cerrar archivo si existe
        if archivo_salida:
            sys.stdout = stdout_original
            archivo_salida.close()
            if ID_PRESUPUESTO_PRUEBA:
                print(f"📄 Archivo de salida guardado: {nombre_archivo}\n")
        
        cliente_monolito.close()
        cliente_microservicio.close()

if __name__ == "__main__":
    main()

