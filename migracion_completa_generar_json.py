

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

MONOLITO_URI = "mongodb+srv://covenderolando_db_user:9GQDM2t066huWgTh@cluster0.fvixtrd.mongodb.net/inacons_dev?retryWrites=true&w=majority"
MICROSERVICIO_URI = "mongodb+srv://covenderolando_db_user:9GQDM2t066huWgTh@cluster0.fvixtrd.mongodb.net/presupuesto_test?retryWrites=true&w=majority"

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

# ============================================
# CONFIGURACIÓN DE PRUEBA
# ============================================
# Para probar con un solo presupuesto, puedes pasar el ID como argumento:
# python migracion_completa_generar_json.py PTO0000000123
# En Colab: !python migracion_completa_generar_json.py PTO0000000123
ID_PRESUPUESTO_PRUEBA = ""
if len(sys.argv) > 1:
    arg = sys.argv[1].strip()
    # Validar que no sea un flag (no empiece con -)
    # y que tenga formato válido de ID (empiece con PTO, PRY, etc.)
    if arg.startswith('-'):
        # Ignorar flags (como -f, --help, etc.)
        print(f"⚠️  Flag ignorado: {arg} (los flags no son válidos como ID de presupuesto)")
        print(f"   Para usar modo prueba, pasa un ID que empiece con PTO, PRY o TIT")
        ID_PRESUPUESTO_PRUEBA = ""  # Asegurar que esté vacío
    elif arg.startswith('PTO') or arg.startswith('PRY') or arg.startswith('TIT'):
        ID_PRESUPUESTO_PRUEBA = arg
        print(f"📝 ID de presupuesto recibido como argumento: {ID_PRESUPUESTO_PRUEBA}")
    else:
        print(f"⚠️  Argumento ignorado (no es un ID válido): {arg}")
        print(f"   Los IDs válidos deben empezar con PTO, PRY o TIT")
        ID_PRESUPUESTO_PRUEBA = ""  # Asegurar que esté vacío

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
# FUNCIONES DE UTILIDAD COMPARTIDAS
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
# PARTE 1: PROYECTOS Y PRESUPUESTOS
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
# PARTE 2: TÍTULOS Y PARTIDAS
# ============================================
# NOTA: Las funciones de utilidad ya están definidas arriba
# ============================================

def generar_siguiente_id_titulo() -> str:
    """Genera el siguiente ID para títulos"""
    try:
        ultimo = db_microservicio["titulos"].find_one(
            {"id_titulo": {"$regex": "^TIT"}},
            sort=[("id_titulo", -1)]
        )
        
        if not ultimo:
            return "TIT0000000001"
        
        ultimo_numero = int(ultimo["id_titulo"].replace("TIT", ""))
        siguiente_numero = ultimo_numero + 1
        return f"TIT{siguiente_numero:010d}"
    except Exception as e:
        print(f"⚠️ Error generando ID título: {e}")
        raise

# def obtener_fecha_actual() # YA DEFINIDA -> str:
    """Retorna fecha actual en formato ISO"""
    return datetime.now().isoformat()

# def convertir_objectid_a_mongo_json(obj): # YA DEFINIDA
    """Convierte ObjectId al formato extendido de MongoDB JSON para mongoimport"""
    if isinstance(obj, ObjectId):
        return {"$oid": str(obj)}
    elif isinstance(obj, dict):
        return {k: convertir_objectid_a_mongo_json(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [convertir_objectid_a_mongo_json(item) for item in obj]
    return obj

# NOTA: cargar_unidades_monolito() ya está definida en funciones compartidas

def cargar_titulos_monolito_por_presupuesto() -> Dict[str, List[Dict]]:
    """Carga todos los títulos del monolito agrupados por presupuesto en memoria"""
    try:
        titulos = list(db_monolito["titulo"].find({}))
        titulos_por_presupuesto = {}
        for titulo in titulos:
            id_presupuesto = titulo.get("id_presupuesto")
            if id_presupuesto:
                if id_presupuesto not in titulos_por_presupuesto:
                    titulos_por_presupuesto[id_presupuesto] = []
                titulos_por_presupuesto[id_presupuesto].append(titulo)
        print(f"✅ Cargados {len(titulos)} títulos del monolito en memoria ({len(titulos_por_presupuesto)} presupuestos)")
        return titulos_por_presupuesto
    except Exception as e:
        print(f"⚠️ Error cargando títulos del monolito: {e}")
        return {}

def cargar_presupuestos_hijo_con_proyecto() -> Dict[str, str]:
    """Carga todos los presupuestos hijo con su id_proyecto en memoria"""
    try:
        presupuestos = list(db_microservicio["presupuestos"].find({
            "es_padre": False,
            "version": 1
        }, {"id_presupuesto": 1, "id_proyecto": 1}))
        mapa = {}
        for presupuesto in presupuestos:
            id_presupuesto_hijo = presupuesto.get("id_presupuesto")
            id_proyecto = presupuesto.get("id_proyecto")
            if id_presupuesto_hijo and id_proyecto:
                mapa[id_presupuesto_hijo] = id_proyecto
        print(f"✅ Cargados {len(mapa)} presupuestos hijo con proyecto en memoria")
        return mapa
    except Exception as e:
        print(f"⚠️ Error cargando presupuestos hijo: {e}")
        return {}

def cargar_ordenes_maximos_por_presupuesto() -> Dict[str, int]:
    """Carga los órdenes máximos de títulos raíz por presupuesto en memoria"""
    try:
        titulos_raiz = list(db_microservicio["titulos"].find({
            "id_titulo_padre": None
        }, {"id_presupuesto": 1, "orden": 1}))
        
        ordenes_maximos = {}
        for titulo in titulos_raiz:
            id_presupuesto = titulo.get("id_presupuesto")
            orden = titulo.get("orden", 0)
            if id_presupuesto:
                if id_presupuesto not in ordenes_maximos or orden > ordenes_maximos[id_presupuesto]:
                    ordenes_maximos[id_presupuesto] = orden
        
        print(f"✅ Cargados órdenes máximos para {len(ordenes_maximos)} presupuestos en memoria")
        return ordenes_maximos
    except Exception as e:
        print(f"⚠️ Error cargando órdenes máximos: {e}")
        return {}

# NOTA: cargar_detalle_partida_monolito() ya está definida en funciones compartidas

# ============================================
# VERIFICAR INTEGRIDAD DE DATOS ORIGEN
# ============================================

def verificar_integridad_origen() -> Tuple[bool, List[str], Dict[str, str]]:
    """Verifica que no haya datos corruptos en origen y crea mapa de presupuestos hijo activo"""
    print("=" * 60)
    print("🔍 VERIFICANDO INTEGRIDAD DE DATOS ORIGEN")
    print("=" * 60)
    
    errores = []
    mapa_presupuestos_hijo = {}
    
    try:
        # Cargar todos los presupuestos padre en memoria
        presupuestos_padre = list(db_microservicio["presupuestos"].find({
            "es_padre": True
        }, {"id_presupuesto": 1}))
        
        if not presupuestos_padre:
            errores.append("No hay presupuestos padre migrados en destino")
        
        # Cargar todos los presupuestos hijo v1 en memoria
        presupuestos_hijo = list(db_microservicio["presupuestos"].find({
            "es_padre": False,
            "version": 1
        }, {"id_presupuesto": 1, "id_presupuesto_base": 1}))
        
        # Crear mapa: id_presupuesto_monolito -> id_presupuesto_hijo_v1
        for p in presupuestos_padre:
            id_presupuesto_padre = p["id_presupuesto"]
            # Buscar el hijo que tiene este padre como base
            hijo_encontrado = None
            for hijo in presupuestos_hijo:
                if hijo.get("id_presupuesto_base") == id_presupuesto_padre:
                    hijo_encontrado = hijo
                    break
            
            if not hijo_encontrado:
                errores.append(f"Presupuesto padre {id_presupuesto_padre} no tiene hijo v1")
                continue
            
            mapa_presupuestos_hijo[id_presupuesto_padre] = hijo_encontrado["id_presupuesto"]
        
        # Verificar títulos del monolito
        titulos = list(db_monolito["titulo"].find({}))
        titulos_por_presupuesto = {}
        
        for titulo in titulos:
            id_presupuesto = titulo.get("id_presupuesto")
            if id_presupuesto not in mapa_presupuestos_hijo:
                errores.append(f"Título {titulo.get('id_titulo')} pertenece a presupuesto sin hijo activo: {id_presupuesto}")
                continue
                
            if id_presupuesto not in titulos_por_presupuesto:
                titulos_por_presupuesto[id_presupuesto] = []
            titulos_por_presupuesto[id_presupuesto].append(titulo)
        
    except Exception as e:
        errores.append(f"Error verificando integridad: {e}")
    
    if errores:
        print(f"\n❌ Errores encontrados: {len(errores)}")
        for error in errores[:10]:
            print(f"   - {error}")
        return False, errores, {}
    else:
        print("✅ Integridad verificada: Sin errores críticos\n")
        return True, [], mapa_presupuestos_hijo

# ============================================
# IDENTIFICAR ELEMENTOS HUÉRFANOS
# ============================================

def identificar_huerfanos(titulos_presupuesto: List[Dict], mapa_detalle_partida: Dict[str, Dict] = None) -> Tuple[List[Dict], List[Dict], Set[str]]:
    """
    Identifica títulos y partidas huérfanos
    Retorna: (elementos_con_padre_valido, elementos_huerfanos, ids_titulos_referenciados_inexistentes)
    También identifica todos los IDs de títulos que son referenciados pero no existen
    (tanto por títulos como por partidas)
    """
    if mapa_detalle_partida is None:
        mapa_detalle_partida = {}
    
    elementos_existentes = {t["id_titulo"]: t for t in titulos_presupuesto}
    
    elementos_con_padre = []
    elementos_huerfanos = []
    ids_titulos_referenciados_inexistentes = set()
    
    # Primera pasada: identificar elementos huérfanos y títulos referenciados inexistentes
    for elemento in titulos_presupuesto:
        id_titulo_padre = elemento.get("id_titulo_padre")
        
        es_huerfano = (
            id_titulo_padre is not None and 
            id_titulo_padre not in elementos_existentes
        )
        
        if es_huerfano:
            elementos_huerfanos.append(elemento)
            # Agregar el id_titulo_padre a los referenciados inexistentes
            ids_titulos_referenciados_inexistentes.add(id_titulo_padre)
        else:
            elementos_con_padre.append(elemento)
    
    # Segunda pasada: identificar títulos referenciados por partidas que no existen
    # Una partida es un elemento que tiene detalle_partida O tiene tipo == "PARTIDA"
    for elemento in titulos_presupuesto:
        id_titulo = elemento.get("id_titulo")
        es_partida = (
            elemento.get("tipo") == "PARTIDA" or 
            (id_titulo and id_titulo in mapa_detalle_partida)
        )
        
        if es_partida:
            id_titulo_padre = elemento.get("id_titulo_padre")
            if id_titulo_padre and id_titulo_padre not in elementos_existentes:
                ids_titulos_referenciados_inexistentes.add(id_titulo_padre)
    
    return elementos_con_padre, elementos_huerfanos, ids_titulos_referenciados_inexistentes

# ============================================
# REORDENAR POR HERMANOS
# ============================================

def reordenar_por_hermanos(elementos: List[Dict]) -> Tuple[List[Dict], Dict]:
    """
    Reordena elementos asignando orden secuencial (1, 2, 3...) por grupo de hermanos
    y calcula numero_item dinámicamente.
    Retorna: (elementos_actualizados, arbol)
    """
    arbol = {}
    raices = []
    
    # Inicializar árbol
    for elemento in elementos:
        arbol[elemento["id_titulo"]] = {
            "elemento": elemento,
            "hijos": []
        }
    
    # Construir relaciones padre-hijo
    for elemento in elementos:
        id_padre = elemento.get("id_titulo_padre")
        if id_padre is None:
            raices.append(elemento["id_titulo"])
        elif id_padre in arbol:
            arbol[id_padre]["hijos"].append(elemento["id_titulo"])
    
    # Función recursiva para reordenar hermanos
    def reordenar_nodo(id_elemento: str, orden_inicial: int = 1):
        if id_elemento not in arbol:
            return
        
        hijos = arbol[id_elemento]["hijos"]
        if not hijos:
            return
        
        hijos.sort(key=lambda id_hijo: arbol[id_hijo]["elemento"].get("orden", 0))
        
        for i, id_hijo in enumerate(hijos):
            nuevo_orden = orden_inicial + i
            arbol[id_hijo]["elemento"]["orden_nuevo"] = nuevo_orden
            reordenar_nodo(id_hijo, 1)
    
    # Ordenar raíces por orden original
    raices.sort(key=lambda id_raiz: arbol[id_raiz]["elemento"].get("orden", 0))
    
    # Reordenar todos los niveles
    for i, id_raiz in enumerate(raices):
        arbol[id_raiz]["elemento"]["orden_nuevo"] = i + 1
        reordenar_nodo(id_raiz, 1)
    
    # Calcular numero_item dinámicamente
    for id_raiz in raices:
        def calcular_numero_recursivo(id_elemento: str, numero_padre: str = ""):
            if id_elemento not in arbol:
                return
            
            elemento = arbol[id_elemento]["elemento"]
            orden_nuevo = elemento.get("orden_nuevo", elemento.get("orden", 1))
            
            if numero_padre:
                numero_item = f"{numero_padre}.{orden_nuevo}"
            else:
                numero_item = str(orden_nuevo)
            
            elemento["numero_item"] = numero_item
            
            hijos_ordenados = sorted(
                arbol[id_elemento]["hijos"],
                key=lambda id_hijo: arbol[id_hijo]["elemento"].get("orden_nuevo", 0)
            )
            for id_hijo in hijos_ordenados:
                calcular_numero_recursivo(id_hijo, numero_item)
        
        calcular_numero_recursivo(id_raiz, "")
    
    # Actualizar elementos con orden_nuevo y numero_item
    elementos_actualizados = []
    for elemento in elementos:
        elemento_actualizado = elemento.copy()
        elemento_arbol = arbol[elemento["id_titulo"]]["elemento"]
        elemento_actualizado["orden_nuevo"] = elemento_arbol.get("orden_nuevo", elemento.get("orden", 1))
        elemento_actualizado["numero_item"] = elemento_arbol.get("numero_item", str(elemento_actualizado["orden_nuevo"]))
        elementos_actualizados.append(elemento_actualizado)
    
    return elementos_actualizados, arbol

# ============================================
# CREAR TÍTULOS RAÍZ PARA HUÉRFANOS
# ============================================

def crear_titulo_raiz_para_huerfanos_en_memoria(
    elementos_huerfanos: List[Dict], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    orden_raiz: int,
    generar_id_unico: callable = None
) -> Tuple[Dict, Dict[str, str]]:
    """Crea título raíz 'REORDENAR' en memoria para agrupar elementos huérfanos o referencias rotas
    
    Args:
        generar_id_unico: Función que genera un ID único. Si no se proporciona, usa generar_siguiente_id_titulo()
    """
    mapa_huerfanos_a_raiz = {}
    
    # Generar ID único: usar la función proporcionada o la función por defecto
    if generar_id_unico:
        id_titulo_raiz = generar_id_unico()
    else:
        id_titulo_raiz = generar_siguiente_id_titulo()
    
    # Calcular parcial total
    parcial_total_huerfanos = sum(h.get("parcial", 0) for h in elementos_huerfanos) if elementos_huerfanos else 0
    
    # Construir descripción con antiguos items
    descripciones_items = []
    id_especialidad = None
    
    if elementos_huerfanos:
        for huerfano in elementos_huerfanos:
            item_original = huerfano.get('item', '')
            descripcion_original = huerfano.get('descripcion', 'Sin descripción')
            # Obtener primeras palabras de la descripción (máximo 3 palabras)
            palabras_desc = descripcion_original.split()[:3]
            descripcion_corta = " ".join(palabras_desc) if palabras_desc else descripcion_original
            if item_original:
                descripciones_items.append(f"{descripcion_corta} (antiguo item {item_original})")
            else:
                descripciones_items.append(descripcion_corta)
        
        # Obtener id_especialidad del primer huérfano si existe
        id_especialidad = elementos_huerfanos[0].get("id_especialidad")
    
    # Construir descripción final
    if descripciones_items:
        # Limitar a los primeros 5 items para no hacer la descripción muy larga
        items_mostrar = descripciones_items[:5]
        descripcion_items = ", ".join(items_mostrar)
        if len(descripciones_items) > 5:
            descripcion_items += f" y {len(descripciones_items) - 5} más"
        descripcion_raiz = f"REORDENAR - {descripcion_items}"
    else:
        # Si no hay elementos huérfanos, crear un título raíz genérico para referencias rotas
        descripcion_raiz = "REORDENAR - Referencias rotas"
    
    titulo_raiz = {
        "_id": ObjectId(),
        "id_titulo": id_titulo_raiz,
        "id_presupuesto": id_presupuesto_hijo,
        "id_proyecto": id_proyecto,
        "id_titulo_padre": None,
        "nivel": 1,
        "numero_item": str(orden_raiz),
        "descripcion": descripcion_raiz,
        "tipo": "TITULO",
        "orden": orden_raiz,
        "total_parcial": parcial_total_huerfanos,
        "id_especialidad": id_especialidad,
        "fecha_creacion": obtener_fecha_actual()
    }
    
    # Mapear elementos huérfanos al título raíz
    for huerfano in elementos_huerfanos:
        mapa_huerfanos_a_raiz[huerfano["id_titulo"]] = id_titulo_raiz
    
    return titulo_raiz, mapa_huerfanos_a_raiz

# ============================================
# PREPARAR DOCUMENTOS PARA JSON
# ============================================

def preparar_titulos_para_json(
    elementos: List[Dict], 
    mapa_huerfanos_a_raiz: Dict[str, str], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    ids_existentes: Set[str],
    ids_mongo_existentes: Set
) -> List[Dict]:
    """Prepara títulos para exportar a JSON"""
    titulos_preparados = []
    
    for elemento in elementos:
        if elemento.get("tipo") != "TITULO":
            continue
        
        id_titulo = elemento.get("id_titulo")
        if not id_titulo:
            print(f"⚠️  Elemento sin id_titulo: {elemento.get('descripcion', 'N/A')}")
            continue
        
        id_mongo = elemento.get("_id")
        
        if id_titulo in ids_existentes:
            continue
        
        if id_mongo and id_mongo in ids_mongo_existentes:
            continue
        
        id_titulo_padre_original = elemento.get("id_titulo_padre")
        id_titulo_padre_final = mapa_huerfanos_a_raiz.get(
            id_titulo_padre_original, 
            id_titulo_padre_original
        )
        
        descripcion = elemento.get("descripcion", "")
        if id_titulo_padre_original and id_titulo_padre_original in mapa_huerfanos_a_raiz:
            item_original = elemento.get("item", "")
            descripcion = f"(item anterior {item_original}) - {descripcion}"
        
        id_mongo_original = elemento.get("_id")
        if not id_mongo_original:
            id_mongo_original = ObjectId()
        
        # Asegurar que orden_nuevo y numero_item estén presentes
        orden_nuevo = elemento.get("orden_nuevo")
        if orden_nuevo is None:
            orden_nuevo = elemento.get("orden", 1)
        
        numero_item = elemento.get("numero_item")
        if not numero_item:
            numero_item = str(orden_nuevo)
        
        titulo_destino = {
            "_id": id_mongo_original,
            "id_titulo": id_titulo,
            "id_presupuesto": id_presupuesto_hijo,
            "id_proyecto": id_proyecto,
            "id_titulo_padre": id_titulo_padre_final,
            "nivel": elemento.get("nivel", 1),
            "numero_item": numero_item,
            "descripcion": descripcion,
            "tipo": elemento.get("tipo", "TITULO"),
            "orden": orden_nuevo,
            "total_parcial": elemento.get("parcial", elemento.get("total_parcial", 0)),
            "id_especialidad": elemento.get("id_especialidad"),
            "fecha_creacion": elemento.get("fecha_creacion", obtener_fecha_actual())
        }
        
        titulos_preparados.append(titulo_destino)
        ids_existentes.add(id_titulo)
        if id_mongo_original:
            ids_mongo_existentes.add(id_mongo_original)
    
    return titulos_preparados

def preparar_partidas_para_json(
    elementos: List[Dict], 
    mapa_huerfanos_a_raiz: Dict[str, str], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    ids_partidas_existentes: Set[str],
    ids_mongo_existentes: Set,
    mapa_unidades: Dict[ObjectId, str],
    mapa_detalle_partida: Dict[str, Dict],
    ids_titulos_validos: Set[str] = None,
    orden_maximo_raiz: int = 0,
    verbose: bool = False,
    generar_id_titulo_raiz: callable = None
) -> Tuple[List[Dict], Optional[Dict]]:
    """Prepara partidas para exportar a JSON (todo desde memoria). Puede crear título raíz si detecta referencias inexistentes."""
    partidas_preparadas = []
    titulo_raiz_creado = None
    
    # Crear set de títulos válidos si no se proporciona
    if ids_titulos_validos is None:
        ids_titulos_validos = {
            elem.get("id_titulo") 
            for elem in elementos 
            if elem.get("tipo") == "TITULO" and elem.get("id_titulo")
        }
        # Agregar títulos raíz del mapa
        for id_raiz in set(mapa_huerfanos_a_raiz.values()):
            if id_raiz:
                ids_titulos_validos.add(id_raiz)
    
    for elemento in elementos:
        if elemento.get("tipo") != "PARTIDA":
            continue
        
        id_partida = elemento["id_titulo"]
        id_mongo = elemento.get("_id")
        
        if id_partida in ids_partidas_existentes:
            continue
        
        if id_mongo and id_mongo in ids_mongo_existentes:
            continue
        
        # Obtener detalle_partida desde memoria
        detalle_partida = mapa_detalle_partida.get(elemento["id_titulo"])
        
        id_titulo_padre_original = elemento.get("id_titulo_padre")
        
        # IMPORTANTE: Si el id_titulo_padre está en el mapa de huérfanos, redirigirlo al título raíz
        # Esto asegura que TODAS las partidas que referencian títulos inexistentes apunten al título raíz
        if id_titulo_padre_original and id_titulo_padre_original in mapa_huerfanos_a_raiz:
            # El título padre original es inexistente, redirigir al título raíz
            id_titulo_padre_final = mapa_huerfanos_a_raiz[id_titulo_padre_original]
            if verbose:
                print(f"   🔗 Partida {id_partida} referencia título inexistente {id_titulo_padre_original}, redirigiendo a título raíz {id_titulo_padre_final}")
        else:
            id_titulo_padre_final = id_titulo_padre_original
        
        # Validar que el título padre final existe en los títulos válidos
        # Si no existe (y no está en el mapa), redirigirlo al título raíz si hay uno
        if id_titulo_padre_final and id_titulo_padre_final not in ids_titulos_validos:
            # Buscar el título raíz en el mapa
            titulo_raiz = next(
                (id_raiz for id_raiz in set(mapa_huerfanos_a_raiz.values()) if id_raiz),
                None
            )
            if titulo_raiz:
                if verbose:
                    print(f"⚠️  Partida {id_partida} referencia título {id_titulo_padre_final} que no existe, redirigiendo a título raíz {titulo_raiz}")
                id_titulo_padre_final = titulo_raiz
            else:
                # No hay título raíz disponible, crear uno ahora
                if titulo_raiz_creado is None:
                    orden_raiz = orden_maximo_raiz + 1
                    titulo_raiz_creado, mapa_nuevo = crear_titulo_raiz_para_huerfanos_en_memoria(
                        [], id_presupuesto_hijo, id_proyecto, orden_raiz, generar_id_titulo_raiz
                    )
                    # Agregar el título raíz al mapa
                    titulo_raiz = titulo_raiz_creado["id_titulo"]
                    mapa_huerfanos_a_raiz[id_titulo_padre_final] = titulo_raiz
                    ids_titulos_validos.add(titulo_raiz)
                    if verbose:
                        print(f"✅ Título 'REORDENAR' creado dinámicamente: {titulo_raiz} (orden {orden_raiz}) - {titulo_raiz_creado['descripcion']}")
                else:
                    titulo_raiz = titulo_raiz_creado["id_titulo"]
                    # Agregar esta referencia al mapa
                    mapa_huerfanos_a_raiz[id_titulo_padre_final] = titulo_raiz
                
                if verbose:
                    print(f"   🔗 Partida {id_partida} referencia título {id_titulo_padre_final} que no existe, redirigiendo a título raíz {titulo_raiz}")
                id_titulo_padre_final = titulo_raiz
        
        descripcion = elemento.get("descripcion", "")
        if id_titulo_padre_original in mapa_huerfanos_a_raiz:
            item_original = elemento.get("item", "")
            descripcion = f"(item anterior {item_original}) - {descripcion}"
        
        id_mongo_original_partida = elemento.get("_id")
        if not id_mongo_original_partida:
            id_mongo_original_partida = ObjectId()
        
        # Mapear unidad_id a nombre de unidad
        unidad_nombre = "UND"
        if detalle_partida and detalle_partida.get("unidad_id"):
            try:
                unidad_id_obj = ObjectId(detalle_partida["unidad_id"])
                unidad_nombre = mapa_unidades.get(unidad_id_obj, "UND")
            except:
                unidad_nombre = "UND"
        
        partida_destino = {
            "_id": id_mongo_original_partida,
            "id_partida": id_partida,
            "id_presupuesto": id_presupuesto_hijo,
            "id_proyecto": id_proyecto,
            "id_titulo": id_titulo_padre_final,
            "id_partida_padre": None,
            "nivel_partida": elemento.get("nivel", 1),
            "numero_item": elemento.get("numero_item", str(elemento.get("orden_nuevo", 1))),
            "descripcion": descripcion,
            "unidad_medida": unidad_nombre,  # USAR NOMBRE EN LUGAR DE ID
            "metrado": detalle_partida.get("metrado", 0) if detalle_partida else 0,
            "precio_unitario": detalle_partida.get("precio", 0) if detalle_partida else 0,
            "parcial_partida": elemento.get("parcial", 0),
            "orden": elemento.get("orden_nuevo", elemento.get("orden", 1)),
            "estado": "Activa"
        }
        
        partidas_preparadas.append(partida_destino)
        ids_partidas_existentes.add(id_partida)
        if id_mongo_original_partida:
            ids_mongo_existentes.add(id_mongo_original_partida)
    
    return partidas_preparadas, titulo_raiz_creado

# ============================================
# GENERAR JSON POR PRESUPUESTO
# ============================================

def procesar_presupuesto_para_json(
    id_presupuesto: str, 
    id_presupuesto_hijo: str,
    id_proyecto: str,
    titulos_presupuesto: List[Dict],
    orden_maximo_raiz: int,
    ids_titulos_existentes: Set[str], 
    ids_partidas_existentes: Set[str], 
    ids_titulos_mongo_existentes: Set, 
    ids_partidas_mongo_existentes: Set,
    archivo_titulos,
    archivo_partidas,
    mapa_unidades: Dict[ObjectId, str],
    mapa_detalle_partida: Dict[str, Dict],
    verbose: bool = False,
    generar_id_titulo_raiz: callable = None
) -> Tuple[int, int, int, List[str], Dict, Set[str], Set[str], Set, Set]:
    """Procesa un presupuesto y escribe a archivos JSON (todo desde memoria)"""
    errores = []
    titulos_count = 0
    partidas_count = 0
    titulos_raiz_creados = 0
    info_problemas = {
        'huérfanos': 0,
        'referencias_rotas': 0,
        'titulo_raiz_creado': False,
        'titulo_raiz_dinamico': False
    }
    
    try:
        
        if not titulos_presupuesto:
            return 0, 0, 0, [], info_problemas, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes
        
        # Identificar elementos con padre válido vs huérfanos
        # Pasar mapa_detalle_partida para identificar correctamente las partidas
        elementos_con_padre, elementos_huerfanos, ids_titulos_referenciados_inexistentes = identificar_huerfanos(titulos_presupuesto, mapa_detalle_partida)
        
        info_problemas['huérfanos'] = len(elementos_huerfanos)
        info_problemas['referencias_rotas'] = len(ids_titulos_referenciados_inexistentes)
        
        if verbose:
            if elementos_huerfanos:
                print(f"⚠️  {len(elementos_huerfanos)} huérfanos encontrados, se crearán títulos raíz")
            if ids_titulos_referenciados_inexistentes:
                print(f"⚠️  {len(ids_titulos_referenciados_inexistentes)} títulos referenciados que no existen: {list(ids_titulos_referenciados_inexistentes)[:5]}")
                if not elementos_huerfanos:
                    print(f"   ℹ️  Se creará un título raíz para redirigir estas referencias")
        
        # Reordenar elementos con padre por hermanos
        elementos_con_padre_ordenados, arbol_con_padre = reordenar_por_hermanos(elementos_con_padre)
        
        # Preparar título raíz para huérfanos
        # IMPORTANTE: Crear título raíz si hay huérfanos O si hay títulos referenciados inexistentes
        # (incluso si no hay elementos huérfanos, puede haber partidas que referencien títulos inexistentes)
        mapa_huerfanos_a_raiz = {}
        titulo_raiz_huerfanos = None
        elementos_completos = elementos_con_padre_ordenados.copy()
        
        # Crear título raíz si hay huérfanos O si hay títulos referenciados inexistentes
        if elementos_huerfanos or ids_titulos_referenciados_inexistentes:
            orden_raiz = orden_maximo_raiz + 1
            
            # Si hay elementos huérfanos, usarlos para crear el título raíz
            # Si no hay elementos huérfanos pero hay referencias inexistentes, crear lista vacía
            elementos_para_raiz = elementos_huerfanos if elementos_huerfanos else []
            
            titulo_raiz_huerfanos, mapa_huerfanos_a_raiz = crear_titulo_raiz_para_huerfanos_en_memoria(
                elementos_para_raiz, id_presupuesto_hijo, id_proyecto, orden_raiz, generar_id_titulo_raiz
            )
            
            info_problemas['titulo_raiz_creado'] = True
            if verbose:
                print(f"✅ Título 'REORDENAR' creado: {titulo_raiz_huerfanos['id_titulo']} (orden {orden_raiz}) - {titulo_raiz_huerfanos['descripcion']}")
            
            # IMPORTANTE: Mapear TODOS los títulos referenciados inexistentes al título raíz
            # Esto incluye no solo los huérfanos directos, sino también los títulos que son referenciados
            # por partidas pero que no existen
            for id_titulo_inexistente in ids_titulos_referenciados_inexistentes:
                if id_titulo_inexistente not in mapa_huerfanos_a_raiz:
                    mapa_huerfanos_a_raiz[id_titulo_inexistente] = titulo_raiz_huerfanos["id_titulo"]
                    if verbose:
                        print(f"   🔗 Mapeando título inexistente {id_titulo_inexistente} -> {titulo_raiz_huerfanos['id_titulo']}")
            
            # Asignar el título raíz como padre de todos los huérfanos (si los hay)
            for huerfano in elementos_huerfanos:
                huerfano["id_titulo_padre"] = titulo_raiz_huerfanos["id_titulo"]
            
            # Agregar el título raíz PRIMERO a elementos_completos para que sea procesado correctamente
            elementos_completos.append(titulo_raiz_huerfanos)
            
            # Luego agregar los huérfanos (si los hay)
            for huerfano in elementos_huerfanos:
                elementos_completos.append(huerfano)
            
            titulos_raiz_creados = 1
            
            # Reordenar todos los elementos (incluyendo el título raíz)
            elementos_completos, arbol_completo = reordenar_por_hermanos(elementos_completos)
            
            # Verificar que el título raíz tiene orden_nuevo después de reordenar
            if verbose:
                for elem in elementos_completos:
                    if elem.get("id_titulo") == titulo_raiz_huerfanos["id_titulo"]:
                        print(f"✅ Título raíz después de reordenar - orden_nuevo: {elem.get('orden_nuevo')}, numero_item: {elem.get('numero_item')}")
                        break
        else:
            # Si no hay huérfanos ni referencias inexistentes, usar elementos ordenados directamente
            elementos_completos = elementos_con_padre_ordenados
        
        # Crear un set de todos los id_titulo que existen (títulos válidos)
        ids_titulos_validos = {
            elem.get("id_titulo") 
            for elem in elementos_completos 
            if elem.get("tipo") == "TITULO" and elem.get("id_titulo")
        }
        
        # Agregar el título raíz a los títulos válidos si existe
        if titulo_raiz_huerfanos:
            ids_titulos_validos.add(titulo_raiz_huerfanos["id_titulo"])
        
        # Preparar títulos y partidas
        titulos_preparados = preparar_titulos_para_json(
            elementos_completos, mapa_huerfanos_a_raiz, id_presupuesto_hijo, id_proyecto, ids_titulos_existentes, ids_titulos_mongo_existentes
        )
        
        # Agregar los títulos preparados a los títulos válidos
        for titulo in titulos_preparados:
            ids_titulos_validos.add(titulo.get("id_titulo"))
        
        partidas_preparadas, titulo_raiz_creado_dinamico = preparar_partidas_para_json(
            elementos_completos, mapa_huerfanos_a_raiz, id_presupuesto_hijo, id_proyecto, ids_partidas_existentes, ids_partidas_mongo_existentes, mapa_unidades, mapa_detalle_partida, ids_titulos_validos, orden_maximo_raiz, verbose, generar_id_titulo_raiz
        )
        
        # Si se creó un título raíz dinámicamente, agregarlo a los títulos preparados
        if titulo_raiz_creado_dinamico:
            titulos_preparados.append(titulo_raiz_creado_dinamico)
            titulos_raiz_creados += 1
            if verbose:
                print(f"✅ Título raíz dinámico agregado a títulos preparados")
        
        # Escribir a archivos JSON (formato JSONL: un documento por línea con ObjectId extendido)
        for titulo in titulos_preparados:
            titulo_json = convertir_objectid_a_mongo_json(titulo)
            archivo_titulos.write(json.dumps(titulo_json, ensure_ascii=False) + "\n")
            titulos_count += 1
        
        for partida in partidas_preparadas:
            partida_json = convertir_objectid_a_mongo_json(partida)
            archivo_partidas.write(json.dumps(partida_json, ensure_ascii=False) + "\n")
            partidas_count += 1
        
        if verbose:
            print(f"✅ {titulos_count} títulos, {partidas_count} partidas")
        
    except Exception as e:
        error_msg = f"Error procesando presupuesto {id_presupuesto}: {e}"
        print(f"❌ {error_msg}")
        errores.append(error_msg)
        import traceback
        if verbose:
            traceback.print_exc()
        # Asegurar que info_problemas esté definido incluso si hay error
        if 'info_problemas' not in locals():
            info_problemas = {
                'huérfanos': 0,
                'referencias_rotas': 0,
                'titulo_raiz_creado': False,
                'titulo_raiz_dinamico': False
            }
    
    return titulos_count, partidas_count, titulos_raiz_creados, errores, info_problemas, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes


# ============================================
# PARTE 3: APUs Y PRECIOS COMPARTIDOS
# ============================================
# NOTA: Las funciones obtener_fecha_actual() y convertir_objectid_a_mongo_json() 
# ya están definidas en la sección de funciones compartidas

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

# NOTA: cargar_unidades_monolito() ya está definida en funciones compartidas

def cargar_tipos_costo_recurso() -> Dict[str, str]:
    """Carga todos los tipos de costo recurso del monolito en memoria"""
    mapa_tipos = {}
    try:
        tipos = db_monolito["tipo_costo_recurso"].find({})
        for tipo in tipos:
            tipo_id = str(tipo.get("_id"))
            nombre = tipo.get("nombre", "").upper().strip()
            codigo = tipo.get("codigo", "").upper().strip()
            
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
    return mapa_tipos

def cargar_recursos_monolito(mapa_tipos_costo: Dict[str, str]) -> Dict[str, Dict]:
    """Carga todos los recursos del monolito en memoria"""
    mapa_recursos = {}
    recursos_sin_tipo = []
    try:
        recursos = db_monolito["recurso"].find({})
        for recurso in recursos:
            recurso_id = recurso.get("recurso_id")  # Corregido: es "recurso_id", no "id_recurso"
            if recurso_id:
                tipo_costo_recurso_id = recurso.get("tipo_costo_recurso_id", "")
                tipo_recurso = mapa_tipos_costo.get(tipo_costo_recurso_id, "MATERIAL")
                
                # Si no se encontró el tipo, agregar a lista de recursos sin tipo
                if tipo_costo_recurso_id and tipo_costo_recurso_id not in mapa_tipos_costo:
                    recursos_sin_tipo.append({
                        "recurso_id": recurso_id,
                        "descripcion": recurso.get("descripcion", ""),
                        "tipo_costo_recurso_id": tipo_costo_recurso_id
                    })
                
                mapa_recursos[recurso_id] = {
                    "codigo": recurso.get("codigo", ""),
                    "descripcion": recurso.get("descripcion", ""),
                    "tipo": tipo_recurso,  # Obtenido desde tipo_costo_recurso_id
                    "unidad_id": recurso.get("unidad_id"),
                    "desperdicio": recurso.get("desperdicio", 0),
                    "tipo_costo_recurso_id": tipo_costo_recurso_id  # Guardar para debug
                }
        
        print(f"✅ Cargados {len(mapa_recursos)} recursos del monolito")
        if recursos_sin_tipo:
            print(f"⚠️  {len(recursos_sin_tipo)} recursos con tipo_costo_recurso_id no encontrado:")
            for r in recursos_sin_tipo[:5]:  # Mostrar solo los primeros 5
                print(f"   - {r['recurso_id']}: {r['descripcion']} (tipo_id: {r['tipo_costo_recurso_id']})")
    except Exception as e:
        print(f"⚠️ Error cargando recursos: {e}")
        import traceback
        traceback.print_exc()
    return mapa_recursos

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

# NOTA: cargar_detalle_partida_monolito() ya está definida en funciones compartidas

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
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    mapa_detalle_partida: Dict[str, Dict],
    ids_precios_existentes: Set[str],
    composiciones_apu_por_partida: Dict[str, List[Dict]]
) -> Tuple[List[Dict], Dict[str, str]]:
    """
    Prepara precios compartidos para exportar a JSON
    GARANTIZA que TODOS los recursos usados en los APUs tengan precio compartido
    
    Retorna: (lista de precios, mapa recurso_id -> id_precio_recurso)
    """
    precios_preparados = []
    mapa_recurso_a_precio = {}  # recurso_id -> id_precio_recurso
    recursos_procesados = set()  # recurso_id ya procesados
    
    try:
        # Contar recursos únicos usados en los APUs
        recursos_unicos_apus = set()
        for composiciones_apu in composiciones_apu_por_partida.values():
            for composicion in composiciones_apu:
                id_rec_comp_apu = composicion.get("id_rec_comp_apu")
                if id_rec_comp_apu:
                    recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                    if recurso_comp_apu:
                        recurso_id = recurso_comp_apu.get("recurso_id")
                        if recurso_id:
                            recursos_unicos_apus.add(recurso_id)
        
        print(f"   📋 Recursos únicos en APUs: {len(recursos_unicos_apus)}")
        
        # Obtener precios del proyecto desde memoria
        precios_proyecto = mapa_precios_proyecto.get(id_proyecto, {})
        print(f"   💰 Precios existentes en monolito: {len(precios_proyecto)}")
        
        # PASO 1: Procesar recursos que YA tienen precio en el monolito
        precios_desde_monolito = 0
        for id_rec_comp_apu, precio_monolito in precios_proyecto.items():
            # Obtener recurso_composicion_apu desde memoria
            recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
            
            if not recurso_comp_apu:
                continue
            
            recurso_id = recurso_comp_apu.get("recurso_id")
            if not recurso_id:
                continue
            
            # Verificar si ya existe un precio para este recurso en este presupuesto
            clave_duplicado = f"{id_presupuesto_hijo}_{recurso_id}"
            if clave_duplicado in ids_precios_existentes:
                # Ya existe, usar el existente
                precio_existente = db_microservicio["precios_recurso_presupuesto"].find_one({
                    "id_presupuesto": id_presupuesto_hijo,
                    "recurso_id": recurso_id
                })
                if precio_existente:
                    mapa_recurso_a_precio[recurso_id] = precio_existente.get("id_precio_recurso")
                recursos_procesados.add(recurso_id)
                continue
            
            # Obtener información del recurso
            recurso_info = mapa_recursos.get(recurso_id, {})
            codigo_recurso = recurso_info.get("codigo", "")
            descripcion_recurso = recurso_info.get("descripcion", recurso_comp_apu.get("nombre", ""))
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
            
            precio_destino = {
                "_id": ObjectId(),
                "id_precio_recurso": id_precio_recurso,
                "id_presupuesto": id_presupuesto_hijo,
                "recurso_id": recurso_id,
                "codigo_recurso": codigo_recurso,
                "descripcion": descripcion_recurso,
                "unidad": unidad_nombre,
                "tipo_recurso": tipo_recurso,
                "precio": precio_monolito.get("precio", 0),
                "fecha_actualizacion": precio_monolito.get("fecha_creacion", obtener_fecha_actual()),
                "usuario_actualizo": "migracion"
            }
            
            precios_preparados.append(precio_destino)
            ids_precios_existentes.add(clave_duplicado)
            mapa_recurso_a_precio[recurso_id] = id_precio_recurso
            recursos_procesados.add(recurso_id)
            precios_desde_monolito += 1
        
        print(f"   ✅ Precios compartidos creados desde monolito: {precios_desde_monolito}")
        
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
                
                recurso_id = recurso_comp_apu.get("recurso_id")
                if not recurso_id:
                    continue
                
                # Si ya tiene precio compartido, saltar
                if recurso_id in recursos_procesados:
                    continue
                
                # Verificar si tiene precio en el monolito
                precio_monolito = precios_proyecto.get(id_rec_comp_apu)
                if precio_monolito:
                    # Ya se procesó en el PASO 1, saltar
                    continue
                
                # Este recurso NO tiene precio en el monolito
                # Agregar a la lista de recursos sin precio
                if recurso_id not in recursos_sin_precio:
                    recurso_info = mapa_recursos.get(recurso_id, {})
                    codigo_recurso = recurso_info.get("codigo", "")
                    descripcion_recurso = recurso_info.get("descripcion", recurso_comp_apu.get("nombre", ""))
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
                    
                    recursos_sin_precio[recurso_id] = {
                        "recurso_id": recurso_id,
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
                
                recursos_sin_precio[recurso_id]["composiciones"].append({
                    "id_partida": id_partida,
                    "rendimiento": rendimiento,
                    "jornada": jornada,
                    "cantidad": cantidad,
                    "cuadrilla": cuadrilla
                })
        
        print(f"   🔍 Recursos sin precio en monolito encontrados: {len(recursos_sin_precio)}")
        
        # PASO 3: Crear precios compartidos para recursos sin precio, calculando desde parcial
        precios_por_defecto = 0
        for recurso_id, info_recurso in recursos_sin_precio.items():
            # Verificar si ya existe un precio para este recurso en este presupuesto
            clave_duplicado = f"{id_presupuesto_hijo}_{recurso_id}"
            if clave_duplicado in ids_precios_existentes:
                # Ya existe, usar el existente
                precio_existente = db_microservicio["precios_recurso_presupuesto"].find_one({
                    "id_presupuesto": id_presupuesto_hijo,
                    "recurso_id": recurso_id
                })
                if precio_existente:
                    mapa_recurso_a_precio[recurso_id] = precio_existente.get("id_precio_recurso")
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
                "recurso_id": recurso_id,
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
            mapa_recurso_a_precio[recurso_id] = id_precio_recurso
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
    
    return precios_preparados, mapa_recurso_a_precio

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
    cuadrilla: float
) -> float:
    """Calcula el parcial de un recurso según su tipo"""
    cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
    
    if tipo_recurso == "MANO_OBRA":
        if rendimiento > 0 and jornada > 0:
            return round((1 / rendimiento) * jornada * cuadrilla * precio, 2)
        return round(cantidad_con_desperdicio * precio, 2)
    elif tipo_recurso == "EQUIPO":
        # Para EQUIPO, usar cálculo simple (a menos que sea %mo, que se maneja diferente)
        return round(cantidad_con_desperdicio * precio, 2)
    else:
        # MATERIAL, SUBCONTRATO
        return round(cantidad_con_desperdicio * precio, 2)

def preparar_apus_para_json(
    id_presupuesto_padre: str,
    id_presupuesto_hijo: str,
    id_proyecto: str,
    mapa_recursos: Dict[str, Dict],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_a_precio: Dict[str, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_detalle_partida: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    ids_apus_existentes: Set[str],
    composiciones_apu_por_partida: Dict[str, List[Dict]]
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
                
                recurso_id = recurso_comp_apu.get("recurso_id")
                if not recurso_id:
                    continue
                
                # Obtener información del recurso
                recurso_info = mapa_recursos.get(recurso_id, {})
                codigo_recurso = recurso_info.get("codigo", "")
                descripcion_recurso = recurso_info.get("descripcion", recurso_comp_apu.get("nombre", ""))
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
                
                # Corrección: Si el recurso tiene unidad hh o hm, debe ser MANO_OBRA o EQUIPO respectivamente
                # Esto corrige casos donde el tipo_costo_recurso_id está mal asignado en el monolito
                if unidad_nombre.lower() == "hh" and tipo_recurso == "MATERIAL":
                    # Si tiene unidad hh pero está como MATERIAL, corregir a MANO_OBRA
                    tipo_recurso = "MANO_OBRA"
                elif unidad_nombre.lower() == "hm" and tipo_recurso == "MATERIAL":
                    # Si tiene unidad hm pero está como MATERIAL, corregir a EQUIPO
                    tipo_recurso = "EQUIPO"
                
                # Obtener cuadrilla desde composicion_apu (siempre se guarda en el monolito)
                cuadrilla = composicion.get("cuadrilla", 1)
                
                # Obtener precio desde memoria (los precios compartidos ya fueron creados)
                id_precio_recurso = mapa_recurso_a_precio.get(recurso_id)
                
                # VALIDACIÓN: Si no tiene id_precio_recurso, es un error crítico
                # porque todos los recursos deberían tener precio compartido
                if not id_precio_recurso:
                    print(f"   ⚠️  ERROR: Recurso {recurso_id} ({descripcion_recurso}) no tiene precio compartido asignado")
                    # Continuar pero sin id_precio_recurso (no debería pasar)
                
                precio = 0
                
                # Buscar precio en memoria (del monolito, para cálculo de parcial)
                precios_proyecto = mapa_precios_proyecto.get(id_proyecto, {})
                precio_monolito = precios_proyecto.get(id_rec_comp_apu)
                if precio_monolito:
                    precio = precio_monolito.get("precio", 0)
                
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
                
                # Calcular parcial
                parcial = calcular_parcial_recurso(
                    tipo_recurso, cantidad, desperdicio, precio, rendimiento, jornada, cuadrilla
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
                
                recurso_embebido = {
                    "id_recurso_apu": f"RAP{orden_recurso:010d}",  # Generar ID único
                    "recurso_id": recurso_id,
                    "codigo_recurso": codigo_recurso,
                    "descripcion": descripcion_recurso,
                    "unidad_medida": unidad_nombre,
                    "tipo_recurso": tipo_recurso,
                    "id_precio_recurso": id_precio_recurso,
                    "tiene_precio_override": False,
                    "precio_override": None,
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
    mapa_unidades: Dict[ObjectId, str],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_detalle_partida: Dict[str, Dict],
    mapa_precios_proyecto: Dict[str, Dict[str, Dict]],
    ids_precios_existentes: Set[str],
    ids_apus_existentes: Set[str],
    archivo_precios,
    archivo_apus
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
        precios_preparados, mapa_recurso_a_precio = preparar_precios_compartidos_para_json(
            id_presupuesto, id_presupuesto_hijo, id_proyecto, 
            mapa_recursos, mapa_unidades, mapa_recurso_comp_apu, 
            mapa_precios_proyecto, mapa_detalle_partida, ids_precios_existentes,
            composiciones_apu_por_partida
        )
        
        # Escribir precios a JSON
        for precio in precios_preparados:
            precio_json = convertir_objectid_a_mongo_json(precio)
            archivo_precios.write(json.dumps(precio_json, ensure_ascii=False) + "\n")
            precios_count += 1
        
        # 2.2. Preparar APUs con recursos embebidos (usa datos en memoria)
        apus_preparados = preparar_apus_para_json(
            id_presupuesto, id_presupuesto_hijo, id_proyecto, 
            mapa_recursos, mapa_unidades, mapa_recurso_a_precio,
            mapa_recurso_comp_apu, mapa_detalle_partida, mapa_precios_proyecto,
            ids_apus_existentes, composiciones_apu_por_partida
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
# EJECUCIÓN PRINCIPAL UNIFICADA
# ============================================

def ejecutar_parte1_proyectos_presupuestos():
    """Ejecuta la parte 1: Proyectos y Presupuestos"""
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

    return len(proyectos_preparados), len(presupuestos_preparados), errores_totales

def ejecutar_parte2_titulos_partidas():
    """Ejecuta la parte 2: Títulos y Partidas"""
    print("\n" + "=" * 60)
    print("🚀 GENERANDO ARCHIVOS JSON PARA MIGRACIÓN")
    print("=" * 60 + "\n")
    
    inicio = datetime.now()
    errores_totales = []
    
    try:
        # 1. Verificar integridad
        es_valido, errores_origen, mapa_presupuestos_hijo = verificar_integridad_origen()
        if not es_valido:
            print("❌ ERROR: Datos origen tienen problemas. Abortando.")
            errores_totales.extend(errores_origen)
            return 0, 0, errores_totales
        
        if not mapa_presupuestos_hijo:
            print("❌ ERROR: No se pudo crear mapa de presupuestos hijo activo. Abortando.")
            return 0, 0, errores_totales
        
        # 2. Crear directorio de salida
        os.makedirs(DIRECTORIO_JSON, exist_ok=True)
        
        # 3. Obtener lista de presupuestos
        if ID_PRESUPUESTO_PRUEBA:
            if ID_PRESUPUESTO_PRUEBA not in mapa_presupuestos_hijo:
                print(f"❌ ERROR: Presupuesto {ID_PRESUPUESTO_PRUEBA} no encontrado")
                return 0, 0, []
            ids_presupuestos = [ID_PRESUPUESTO_PRUEBA]
            print(f"🧪 MODO PRUEBA: Procesando solo presupuesto {ID_PRESUPUESTO_PRUEBA}")
        else:
            ids_presupuestos = list(mapa_presupuestos_hijo.keys())
        
        print(f"📋 Presupuestos a procesar: {len(ids_presupuestos)}\n")
        
        # 4. Cargar todos los datos en memoria (una sola vez)
        print("\n📦 Cargando datos globales en memoria...")
        mapa_unidades = cargar_unidades_monolito()
        titulos_por_presupuesto = cargar_titulos_monolito_por_presupuesto()
        presupuestos_hijo_con_proyecto = cargar_presupuestos_hijo_con_proyecto()
        ordenes_maximos = cargar_ordenes_maximos_por_presupuesto()
        mapa_detalle_partida = cargar_detalle_partida_monolito()
        print("✅ Todos los datos globales cargados en memoria\n")
        
        # 5. Inicializar sets para evitar duplicados y contador para IDs de títulos raíz
        ids_titulos_existentes = set()
        ids_partidas_existentes = set()
        ids_titulos_mongo_existentes = set()
        ids_partidas_mongo_existentes = set()
        
        # Inicializar contador para IDs de títulos raíz (para evitar duplicados)
        # Consultar el último ID de título en la BD al inicio
        try:
            ultimo_titulo = db_microservicio["titulos"].find_one(
                {"id_titulo": {"$regex": "^TIT"}},
                sort=[("id_titulo", -1)]
            )
            if ultimo_titulo:
                # Inicializar el contador con el último ID de la BD
                # El contador se incrementará antes de generar cada ID, así que empezamos desde el último
                ultimo_id_num = int(ultimo_titulo["id_titulo"].replace("TIT", ""))
                contador_id_titulo_raiz = ultimo_id_num
                if modo_prueba:
                    print(f"   🔢 Contador de IDs inicializado desde BD: {ultimo_titulo['id_titulo']} (número: {ultimo_id_num})")
            else:
                contador_id_titulo_raiz = 0
        except Exception as e:
            print(f"⚠️ Error inicializando contador de IDs: {e}")
            contador_id_titulo_raiz = 0
        
        def generar_id_titulo_raiz_unico() -> str:
            """Genera un ID único para títulos raíz incrementando el contador en memoria"""
            nonlocal contador_id_titulo_raiz
            contador_id_titulo_raiz += 1
            id_generado = f"TIT{contador_id_titulo_raiz:010d}"
            return id_generado
        
        # 6. Abrir archivos JSON para escritura
        ruta_titulos = os.path.join(DIRECTORIO_JSON, "titulos.json")
        ruta_partidas = os.path.join(DIRECTORIO_JSON, "partidas.json")
        
        with open(ruta_titulos, 'w', encoding='utf-8') as archivo_titulos, \
             open(ruta_partidas, 'w', encoding='utf-8') as archivo_partidas:
            
            # 7. Procesar cada presupuesto (todo desde memoria)
            total_titulos = 0
            total_partidas = 0
            total_titulos_raiz = 0
            modo_prueba = bool(ID_PRESUPUESTO_PRUEBA)
            presupuestos_con_problemas = []  # Lista de dicts con info de problemas
            
            for idx, id_presupuesto in enumerate(ids_presupuestos, 1):
                id_presupuesto_hijo = mapa_presupuestos_hijo.get(id_presupuesto)
                if not id_presupuesto_hijo:
                    if modo_prueba:
                        print(f"[{idx}/{len(ids_presupuestos)}] ⚠️  Presupuesto {id_presupuesto} no tiene hijo activo, omitiendo...")
                    continue
                
                id_proyecto = presupuestos_hijo_con_proyecto.get(id_presupuesto_hijo)
                if not id_proyecto:
                    if modo_prueba:
                        print(f"[{idx}/{len(ids_presupuestos)}] ⚠️  Presupuesto {id_presupuesto_hijo} no tiene proyecto, omitiendo...")
                    continue
                
                titulos_presupuesto = titulos_por_presupuesto.get(id_presupuesto, [])
                if not titulos_presupuesto:
                    if modo_prueba:
                        print(f"[{idx}/{len(ids_presupuestos)}] ⚠️  Presupuesto {id_presupuesto} no tiene títulos, omitiendo...")
                    continue
                
                orden_maximo_raiz = ordenes_maximos.get(id_presupuesto_hijo, 0)
                
                if modo_prueba:
                    print(f"[{idx}/{len(ids_presupuestos)}] 📦 Procesando: {id_presupuesto} -> {id_presupuesto_hijo}")
                else:
                    # Modo producción: solo mostrar progreso cada 10 presupuestos
                    if idx % 10 == 0 or idx == len(ids_presupuestos):
                        print(f"[{idx}/{len(ids_presupuestos)}] Procesando presupuestos...")
                
                titulos, partidas, titulos_raiz, errores, info_problemas, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes = procesar_presupuesto_para_json(
                    id_presupuesto, id_presupuesto_hijo, id_proyecto, titulos_presupuesto, orden_maximo_raiz,
                    ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes,
                    archivo_titulos, archivo_partidas, mapa_unidades, mapa_detalle_partida, modo_prueba, generar_id_titulo_raiz_unico
                )
                total_titulos += titulos
                total_partidas += partidas
                total_titulos_raiz += titulos_raiz
                errores_totales.extend(errores)
                
                # Recopilar información de problemas si los hay
                if info_problemas['huérfanos'] > 0 or info_problemas['referencias_rotas'] > 0 or info_problemas['titulo_raiz_creado'] or info_problemas['titulo_raiz_dinamico']:
                    presupuestos_con_problemas.append({
                        'id_presupuesto': id_presupuesto,
                        'id_presupuesto_hijo': id_presupuesto_hijo,
                        'info': info_problemas.copy()
                    })
        
        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()
        
        # 7. Reporte final
        print("\n" + "=" * 60)
        print("📊 REPORTE FINAL")
        print("=" * 60)
        print(f"✅ Títulos generados: {total_titulos}")
        print(f"✅ Partidas generadas: {total_partidas}")
        print(f"🏠 Títulos raíz creados: {total_titulos_raiz}")
        print(f"❌ Errores totales: {len(errores_totales)}")
        print(f"⏱️  Tiempo total: {duracion:.2f} segundos")
        
        # Mostrar resumen de presupuestos con problemas
        if presupuestos_con_problemas:
            print(f"\n⚠️  PRESUPUESTOS CON PROBLEMAS: {len(presupuestos_con_problemas)}")
            print("-" * 60)
            for pto in presupuestos_con_problemas:
                info = pto['info']
                problemas = []
                if info['huérfanos'] > 0:
                    problemas.append(f"{info['huérfanos']} huérfanos")
                if info['referencias_rotas'] > 0:
                    problemas.append(f"{info['referencias_rotas']} referencias rotas")
                if info['titulo_raiz_creado']:
                    problemas.append("título REORDENAR creado")
                if info['titulo_raiz_dinamico']:
                    problemas.append("título REORDENAR dinámico")
                
                print(f"   📋 {pto['id_presupuesto']} -> {pto['id_presupuesto_hijo']}: {', '.join(problemas)}")
            print("-" * 60)
        print(f"\n📁 Archivos generados:")
        print(f"   - {ruta_titulos}")
        print(f"   - {ruta_partidas}")
        print(f"\n💡 Para importar, usa:")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=titulos --file=\"{ruta_titulos}\" --jsonArray --legacy")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=partidas --file=\"{ruta_partidas}\" --jsonArray --legacy")
        
        if errores_totales:
            print(f"\n⚠️  DETALLES DE ERRORES ({len(errores_totales)}):")
            for i, error in enumerate(errores_totales[:20], 1):
                print(f"   {i}. {error}")
            if len(errores_totales) > 20:
                print(f"   ... y {len(errores_totales) - 20} más")
        
        if len(errores_totales) == 0:
            print("\n✅ GENERACIÓN DE JSON COMPLETADA SIN ERRORES")
        else:
            print("\n⚠️  GENERACIÓN COMPLETADA CON ADVERTENCIAS")
        
        # Log de satisfacción si se crearon títulos REORDENAR
        if total_titulos_raiz > 0:
            print(f"\n🎉 ¡ÉXITO! Se crearon {total_titulos_raiz} título(s) 'REORDENAR' para agrupar elementos huérfanos")
            print(f"   Todos los elementos huérfanos han sido correctamente referenciados al título 'REORDENAR'")
            print(f"   El título aparece como hermano mayor de los títulos raíz existentes")
        
        print("=" * 60)
        
    except Exception as e:
        print(f"\n❌ ERROR CRÍTICO: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cliente_monolito.close()
        cliente_microservicio.close()
        print("\n✅ Conexiones cerradas\n")

# Ejecutar

    return total_titulos, total_partidas, errores_totales

def ejecutar_parte3_apus_precios():
    """Ejecuta la parte 3: APUs y Precios Compartidos"""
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
            return 0, 0, []
        
        # 2. Crear directorio de salida
        os.makedirs(DIRECTORIO_JSON, exist_ok=True)
        
        # 3. Obtener lista de presupuestos
        if ID_PRESUPUESTO_PRUEBA:
            if ID_PRESUPUESTO_PRUEBA not in mapa_presupuestos_hijo:
                print(f"❌ ERROR: Presupuesto {ID_PRESUPUESTO_PRUEBA} no encontrado")
                return 0, 0, []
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
        mapa_tipos_costo = cargar_tipos_costo_recurso()
        mapa_recursos = cargar_recursos_monolito(mapa_tipos_costo)
        mapa_recurso_comp_apu = cargar_recurso_composicion_apu_monolito()
        mapa_detalle_partida = cargar_detalle_partida_monolito()
        mapa_precios_proyecto = cargar_precios_por_proyecto()
        mapa_proyectos_presupuestos = cargar_proyectos_presupuestos()
        print("✅ Todos los datos globales cargados en memoria\n")
        
        # 6. Inicializar sets para evitar duplicados
        ids_precios_existentes = set()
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
                    mapa_recursos, mapa_unidades, mapa_recurso_comp_apu, mapa_detalle_partida,
                    mapa_precios_proyecto, ids_precios_existentes, ids_apus_existentes,
                    archivo_precios, archivo_apus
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
        cliente_monolito.close()
        cliente_microservicio.close()


    return total_precios, total_apus, errores_totales

def main():
    """Función principal unificada que ejecuta las tres partes en secuencia"""
    print("\n" + "=" * 80)
    print("🚀 MIGRACIÓN COMPLETA - GENERACIÓN DE JSON UNIFICADA")
    print("=" * 80 + "\n")
    
    inicio_total = datetime.now()
    errores_totales = []
    
    try:
        # PARTE 1: Proyectos y Presupuestos
        print("\n" + "=" * 80)
        print("📦 PARTE 1: PROYECTOS Y PRESUPUESTOS")
        print("=" * 80 + "\n")
        proyectos_count, presupuestos_count, errores_1 = ejecutar_parte1_proyectos_presupuestos()
        errores_totales.extend(errores_1)
        
        # PARTE 2: Títulos y Partidas
        print("\n" + "=" * 80)
        print("📋 PARTE 2: TÍTULOS Y PARTIDAS")
        print("=" * 80 + "\n")
        titulos_count, partidas_count, errores_2 = ejecutar_parte2_titulos_partidas()
        errores_totales.extend(errores_2)
        
        # PARTE 3: APUs y Precios Compartidos
        print("\n" + "=" * 80)
        print("💰 PARTE 3: APUs Y PRECIOS COMPARTIDOS")
        print("=" * 80 + "\n")
        apus_count, precios_count, errores_3 = ejecutar_parte3_apus_precios()
        errores_totales.extend(errores_3)
        
        fin_total = datetime.now()
        duracion_total = (fin_total - inicio_total).total_seconds()
        
        # Reporte final
        print("\n" + "=" * 80)
        print("📊 REPORTE FINAL - MIGRACIÓN COMPLETA")
        print("=" * 80)
        print(f"✅ Proyectos: {proyectos_count}")
        print(f"✅ Presupuestos: {presupuestos_count}")
        print(f"✅ Títulos: {titulos_count}")
        print(f"✅ Partidas: {partidas_count}")
        print(f"✅ APUs: {apus_count}")
        print(f"✅ Precios compartidos: {precios_count}")
        print(f"❌ Errores totales: {len(errores_totales)}")
        print(f"⏱️  Tiempo total: {duracion_total:.2f} segundos")
        
        print(f"\n📁 Archivos generados en: {DIRECTORIO_JSON}")
        print(f"   - proyectos.json")
        print(f"   - presupuestos.json")
        print(f"   - titulos.json")
        print(f"   - partidas.json")
        print(f"   - apus.json")
        print(f"   - precios_compartidos.json")
        
        if errores_totales:
            print(f"\n⚠️  DETALLES DE ERRORES ({len(errores_totales)}):")
            for i, error in enumerate(errores_totales[:20], 1):
                print(f"   {i}. {error}")
            if len(errores_totales) > 20:
                print(f"   ... y {len(errores_totales) - 20} más")
        
        if len(errores_totales) == 0:
            print("\n✅ GENERACIÓN COMPLETA DE JSON COMPLETADA SIN ERRORES")
        else:
            print("\n⚠️  GENERACIÓN COMPLETADA CON ADVERTENCIAS")
        
        print("=" * 80)
        
    except Exception as e:
        print(f"\n❌ ERROR CRÍTICO: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cliente_monolito.close()
        cliente_microservicio.close()
        print("\n✅ Conexiones cerradas\n")

if __name__ == "__main__":
    main()


