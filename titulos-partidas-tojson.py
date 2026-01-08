# ============================================
# SCRIPT DE GENERACIÓN DE JSON PARA MIGRACIÓN
# Genera archivos JSON para importar con mongoimport
# Misma lógica que titulos,partidas,.py pero genera JSON en lugar de insertar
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


#MICROSERVICIO_URI="mongodb://localhost:27017/mibasededatostest"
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
# Para probar con un solo presupuesto, puedes:
# 1. Pasar el ID como argumento: python titulos,partidas_generar_json.py PTO0000000123
# 2. O descomentar y especificar aquí:
# ID_PRESUPUESTO_PRUEBA = "PTO0000000123"  # Cambiar por el ID real

# Obtener ID de presupuesto desde argumentos de línea de comandos
ID_PRESUPUESTO_PRUEBA = ""
if len(sys.argv) > 1:
    arg = sys.argv[1].strip()
    # Validar que no sea un flag (no empiece con -)
    # y que tenga formato válido de ID (empiece con PTO)
    if arg.startswith('-'):
        # Ignorar flags (como -f, --help, etc.)
        print(f"⚠️  Flag ignorado: {arg} (los flags no son válidos como ID de presupuesto)")
        print(f"   Para usar modo prueba, pasa un ID que empiece con PTO")
        ID_PRESUPUESTO_PRUEBA = ""  # Asegurar que esté vacío
    elif arg.startswith('PTO'):
        ID_PRESUPUESTO_PRUEBA = arg
        print(f"📝 ID de presupuesto recibido como argumento: {ID_PRESUPUESTO_PRUEBA}")
    else:
        print(f"⚠️  Argumento ignorado (no es un ID válido): {arg}")
        print(f"   Los IDs válidos deben empezar con PTO")
        ID_PRESUPUESTO_PRUEBA = ""  # Asegurar que esté vacío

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
# FUNCIONES DE UTILIDAD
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

def cargar_unidades_monolito() -> Dict[ObjectId, str]:
    """Carga todas las unidades del monolito y retorna mapa: _id -> nombre"""
    try:
        unidades = list(db_monolito["unidads"].find({}, {"_id": 1, "nombre": 1}))
        mapa_unidades = {}
        for unidad in unidades:
            unidad_id = unidad.get("_id")
            nombre = unidad.get("nombre", "UND")
            if unidad_id:
                mapa_unidades[unidad_id] = nombre
        print(f"✅ Cargadas {len(mapa_unidades)} unidades del monolito")
        return mapa_unidades
    except Exception as e:
        print(f"⚠️ Error cargando unidades: {e}")
        return {}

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

def cargar_numero_items_existentes_por_presupuesto() -> Dict[str, Set[str]]:
    """Carga TODOS los numero_item existentes (raíz e hijos) por presupuesto en memoria"""
    try:
        # Cargar TODOS los títulos, no solo los raíz
        titulos = list(db_microservicio["titulos"].find({}, {"id_presupuesto": 1, "numero_item": 1}))
        
        numero_items_por_presupuesto = {}
        for titulo in titulos:
            id_presupuesto = titulo.get("id_presupuesto")
            numero_item = titulo.get("numero_item")
            if id_presupuesto and numero_item:
                if id_presupuesto not in numero_items_por_presupuesto:
                    numero_items_por_presupuesto[id_presupuesto] = set()
                numero_items_por_presupuesto[id_presupuesto].add(str(numero_item))
        
        print(f"✅ Cargados numero_item existentes (todos los niveles) para {len(numero_items_por_presupuesto)} presupuestos en memoria")
        return numero_items_por_presupuesto
    except Exception as e:
        print(f"⚠️ Error cargando numero_item existentes: {e}")
        return {}

def cargar_numero_items_raiz_existentes_por_presupuesto() -> Dict[str, Set[str]]:
    """Carga SOLO los numero_item de títulos raíz existentes por presupuesto en memoria"""
    try:
        # Cargar SOLO títulos raíz (id_titulo_padre: None)
        titulos_raiz = list(db_microservicio["titulos"].find({
            "id_titulo_padre": None
        }, {"id_presupuesto": 1, "numero_item": 1}))

        numero_items_raiz_por_presupuesto = {}
        for titulo in titulos_raiz:
            id_presupuesto = titulo.get("id_presupuesto")
            numero_item = titulo.get("numero_item")
            if id_presupuesto and numero_item:
                if id_presupuesto not in numero_items_raiz_por_presupuesto:
                    numero_items_raiz_por_presupuesto[id_presupuesto] = set()
                numero_items_raiz_por_presupuesto[id_presupuesto].add(str(numero_item))

        print(f"✅ Cargados numero_item de títulos raíz para {len(numero_items_raiz_por_presupuesto)} presupuestos en memoria")
        return numero_items_raiz_por_presupuesto
    except Exception as e:
        print(f"⚠️ Error cargando numero_item de títulos raíz: {e}")
        return {}

def cargar_detalle_partida_monolito() -> Dict[str, Dict]:
    """Carga todos los detalle_partida del monolito en memoria"""
    try:
        detalles = list(db_monolito["detalle_partida"].find({}))
        mapa = {}
        for detalle in detalles:
            id_titulo = detalle.get("id_titulo")
            if id_titulo:
                mapa[id_titulo] = detalle
        print(f"✅ Cargados {len(mapa)} detalle_partida del monolito en memoria")
        return mapa
    except Exception as e:
        print(f"⚠️ Error cargando detalle_partida: {e}")
        return {}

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
    ids_mongo_existentes: Set,
    numero_items_existentes: Set[str] = None,
    numero_items_raiz_existentes: Set[str] = None,
    numero_items_usados_en_presupuesto: Set[str] = None
) -> List[Dict]:
    """Prepara títulos para exportar a JSON. Verifica y ajusta numero_item si hay choques."""
    if numero_items_existentes is None:
        numero_items_existentes = set()
    if numero_items_raiz_existentes is None:
        numero_items_raiz_existentes = set()
    if numero_items_usados_en_presupuesto is None:
        numero_items_usados_en_presupuesto = set()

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
        
        # IMPORTANTE: Verificar si el numero_item choca
        # Usar conjunto diferente según si es título raíz o hijo
        es_titulo_raiz = (id_titulo_padre_final is None)
        conjunto_verificacion = numero_items_raiz_existentes if es_titulo_raiz else numero_items_existentes

        numero_item_original = numero_item
        if numero_item in conjunto_verificacion or numero_item in numero_items_usados_en_presupuesto:
            # Hay choque, necesitamos ajustar el numero_item
            # Estrategia: mantener la estructura jerárquica pero ajustar el último número
            partes = numero_item.split('.')
            if len(partes) > 0:
                try:
                    ultimo_numero = int(partes[-1])
                    # Buscar un número disponible empezando desde el siguiente
                    nuevo_ultimo = ultimo_numero + 1
                    while True:
                        partes_temp = partes.copy()
                        partes_temp[-1] = str(nuevo_ultimo)
                        numero_item_candidato = '.'.join(partes_temp)
                        if numero_item_candidato not in conjunto_verificacion and numero_item_candidato not in numero_items_usados_en_presupuesto:
                            numero_item = numero_item_candidato
                            break
                        nuevo_ultimo += 1
                        # Prevenir loops infinitos
                        if nuevo_ultimo > ultimo_numero + 10000:
                            numero_item = f"{numero_item_original}_ajustado"
                            break
                except ValueError:
                    # Si no es numérico, agregar sufijo
                    numero_item = f"{numero_item_original}_ajustado"
                    contador_ajuste = 1
                    while numero_item in conjunto_verificacion or numero_item in numero_items_usados_en_presupuesto:
                        numero_item = f"{numero_item_original}_ajustado_{contador_ajuste}"
                        contador_ajuste += 1
            else:
                # Caso especial: numero_item sin puntos
                try:
                    ultimo_numero = int(numero_item)
                    nuevo_numero = ultimo_numero + 1
                    while True:
                        numero_item_candidato = str(nuevo_numero)
                        if numero_item_candidato not in conjunto_verificacion and numero_item_candidato not in numero_items_usados_en_presupuesto:
                            numero_item = numero_item_candidato
                            break
                        nuevo_numero += 1
                        if nuevo_numero > ultimo_numero + 10000:
                            numero_item = f"{numero_item_original}_ajustado"
                            break
                except ValueError:
                    numero_item = f"{numero_item_original}_ajustado"
        
        # Agregar el numero_item usado
        numero_items_usados_en_presupuesto.add(numero_item)
        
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
    generar_id_titulo_raiz: callable = None,
    numero_items_raiz_existentes: Set[str] = None,
    numero_items_usados_en_presupuesto: Set[str] = None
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

    if numero_items_raiz_existentes is None:
        numero_items_raiz_existentes = set()
    if numero_items_usados_en_presupuesto is None:
        numero_items_usados_en_presupuesto = set()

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
                    numero_item_raiz = str(orden_raiz)

                    # Verificar choques del numero_item antes de crear el título
                    if numero_item_raiz in numero_items_raiz_existentes or numero_item_raiz in numero_items_usados_en_presupuesto:
                        # Hay choque, incrementar orden hasta encontrar uno único
                        while numero_item_raiz in numero_items_raiz_existentes or numero_item_raiz in numero_items_usados_en_presupuesto:
                            orden_raiz += 1
                            numero_item_raiz = str(orden_raiz)

                    titulo_raiz_creado, mapa_nuevo = crear_titulo_raiz_para_huerfanos_en_memoria(
                        [], id_presupuesto_hijo, id_proyecto, orden_raiz, generar_id_titulo_raiz
                    )
                    # Asegurar que el numero_item sea correcto
                    titulo_raiz_creado["numero_item"] = numero_item_raiz
                    numero_items_usados_en_presupuesto.add(numero_item_raiz)

                    # Agregar el título raíz al mapa
                    titulo_raiz = titulo_raiz_creado["id_titulo"]
                    mapa_huerfanos_a_raiz[id_titulo_padre_final] = titulo_raiz
                    ids_titulos_validos.add(titulo_raiz)
                    if verbose:
                        print(f"✅ Título 'REORDENAR' creado dinámicamente: {titulo_raiz} (orden {orden_raiz}, numero_item {numero_item_raiz}) - {titulo_raiz_creado['descripcion']}")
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
    numero_items_existentes: Set[str] = None,
    numero_items_raiz_existentes: Set[str] = None,  # NUEVO PARÁMETRO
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
        
        # IMPORTANTE: Primero reordenar elementos válidos (sin inconsistencias)
        # Luego agregar REORDENAR al final para evitar choques de numero_item
        elementos_con_padre_ordenados, arbol_con_padre = reordenar_por_hermanos(elementos_con_padre)
        
        # Calcular el orden máximo de los elementos válidos (títulos raíz)
        orden_maximo_validos = 0
        for elem in elementos_con_padre_ordenados:
            if elem.get("id_titulo_padre") is None:
                orden_nuevo = elem.get("orden_nuevo", elem.get("orden", 0))
                if orden_nuevo > orden_maximo_validos:
                    orden_maximo_validos = orden_nuevo
        
        # Preparar título raíz para huérfanos
        # IMPORTANTE: Crear título raíz si hay huérfanos O si hay títulos referenciados inexistentes
        # (incluso si no hay elementos huérfanos, puede haber partidas que referencien títulos inexistentes)
        mapa_huerfanos_a_raiz = {}
        titulo_raiz_huerfanos = None
        elementos_completos = elementos_con_padre_ordenados.copy()
        
        # Crear título raíz si hay huérfanos O si hay títulos referenciados inexistentes
        if elementos_huerfanos or ids_titulos_referenciados_inexistentes:
            # LÓGICA CORREGIDA: Usar el máximo orden entre títulos raíz existentes y títulos a migrar
            # orden_maximo_raiz considera títulos raíz ya existentes en BD destino
            # orden_maximo_validos considera títulos raíz que se van a migrar
            orden_maximo_total = max(orden_maximo_raiz, orden_maximo_validos)
            orden_raiz = orden_maximo_total + 1
            numero_item_raiz = str(orden_raiz)

            # Verificar choques SOLO contra numero_item de títulos raíz existentes
            # NO contra todos los numero_item (que incluye hijos como "1.1", "1.2")
            if numero_items_raiz_existentes:
                # Si el numero_item ya existe entre títulos raíz, incrementar hasta encontrar uno único
                while numero_item_raiz in numero_items_raiz_existentes:
                    orden_raiz += 1
                    numero_item_raiz = str(orden_raiz)
                    if verbose:
                        print(f"   ⚠️  numero_item '{numero_item_raiz}' ya existe en títulos raíz existentes, incrementando a {orden_raiz}")

            # También verificar contra títulos raíz que se van a migrar en esta ejecución
            numero_items_raiz_migrados = set()
            for elem in elementos_con_padre_ordenados:
                if elem.get("id_titulo_padre") is None:
                    numero_item_elem = elem.get("numero_item")
                    if numero_item_elem:
                        numero_items_raiz_migrados.add(str(numero_item_elem))

            while numero_item_raiz in numero_items_raiz_migrados:
                orden_raiz += 1
                numero_item_raiz = str(orden_raiz)
                if verbose:
                    print(f"   ⚠️  numero_item '{numero_item_raiz}' ya existe en títulos raíz a migrar, incrementando a {orden_raiz}")
            
            # Si hay elementos huérfanos, usarlos para crear el título raíz
            # Si no hay elementos huérfanos pero hay referencias inexistentes, crear lista vacía
            elementos_para_raiz = elementos_huerfanos if elementos_huerfanos else []
            
            titulo_raiz_huerfanos, mapa_huerfanos_a_raiz = crear_titulo_raiz_para_huerfanos_en_memoria(
                elementos_para_raiz, id_presupuesto_hijo, id_proyecto, orden_raiz, generar_id_titulo_raiz
            )
            
            info_problemas['titulo_raiz_creado'] = True
            if verbose:
                print(f"✅ Título 'REORDENAR' creado: {titulo_raiz_huerfanos['id_titulo']} (orden {orden_raiz}, numero_item {numero_item_raiz}) - {titulo_raiz_huerfanos['descripcion']}")
            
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
            
            # IMPORTANTE: NO reordenar todos los elementos juntos
            # En su lugar, agregar REORDENAR al final con orden y numero_item ya calculados
            # para evitar que quede con numero_item "1"
            titulo_raiz_huerfanos["orden_nuevo"] = orden_raiz
            titulo_raiz_huerfanos["numero_item"] = numero_item_raiz
            
            # Agregar el título raíz al final de elementos_completos
            elementos_completos.append(titulo_raiz_huerfanos)
            
            # Luego agregar los huérfanos (si los hay) - estos ya tienen el título raíz como padre
            for huerfano in elementos_huerfanos:
                elementos_completos.append(huerfano)
            
            titulos_raiz_creados = 1
            
            # Reordenar solo los huérfanos (no el título raíz, que ya tiene su orden fijo)
            if elementos_huerfanos:
                # Reordenar los huérfanos como hijos del título raíz
                elementos_huerfanos_ordenados, _ = reordenar_por_hermanos(elementos_huerfanos)
                # Actualizar elementos_completos con los huérfanos reordenados
                elementos_completos = elementos_con_padre_ordenados + [titulo_raiz_huerfanos] + elementos_huerfanos_ordenados
            
            if verbose:
                print(f"✅ Título raíz configurado:")
                print(f"   - orden_nuevo: {titulo_raiz_huerfanos.get('orden_nuevo')} (este se guarda en BD)")
                print(f"   - numero_item: {titulo_raiz_huerfanos.get('numero_item')}")
                print(f"   - orden máximo válidos: {orden_maximo_validos}")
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
        
        # Crear set compartido para numero_item usados en este presupuesto
        numero_items_usados_en_presupuesto = set()

        # Preparar títulos y partidas
        titulos_preparados = preparar_titulos_para_json(
            elementos_completos, mapa_huerfanos_a_raiz, id_presupuesto_hijo, id_proyecto, ids_titulos_existentes, ids_titulos_mongo_existentes, numero_items_existentes, numero_items_raiz_existentes, numero_items_usados_en_presupuesto
        )
        
        # Agregar los títulos preparados a los títulos válidos
        for titulo in titulos_preparados:
            ids_titulos_validos.add(titulo.get("id_titulo"))
        
        partidas_preparadas, titulo_raiz_creado_dinamico = preparar_partidas_para_json(
            elementos_completos, mapa_huerfanos_a_raiz, id_presupuesto_hijo, id_proyecto, ids_partidas_existentes, ids_partidas_mongo_existentes, mapa_unidades, mapa_detalle_partida, ids_titulos_validos, orden_maximo_raiz, verbose, generar_id_titulo_raiz, numero_items_raiz_existentes, numero_items_usados_en_presupuesto
        )
        
        # Si se creó un título raíz dinámicamente, agregarlo a los títulos preparados
        if titulo_raiz_creado_dinamico:
            titulos_preparados.append(titulo_raiz_creado_dinamico)
            titulos_raiz_creados += 1
            if verbose:
                print(f"✅ Título raíz dinámico agregado a títulos preparados")

        # VERIFICACIÓN FINAL: Verificar que no hay choques de numero_item en títulos raíz
        numero_items_raiz_en_este_presupuesto = set()
        choques_detectados = []

        for titulo in titulos_preparados:
            if titulo.get("id_titulo_padre") is None:  # Solo títulos raíz
                numero_item = titulo.get("numero_item")
                id_titulo = titulo.get("id_titulo")
                if numero_item:
                    if numero_item in numero_items_raiz_en_este_presupuesto:
                        choques_detectados.append(f"Título {id_titulo}: numero_item '{numero_item}' duplicado en migración")
                    if numero_item in numero_items_raiz_existentes:
                        choques_detectados.append(f"Título {id_titulo}: numero_item '{numero_item}' choca con título existente en BD")
                    numero_items_raiz_en_este_presupuesto.add(numero_item)

        if choques_detectados:
            error_msg = f"CRÍTICO: Choques de numero_item detectados en presupuesto {id_presupuesto}: " + "; ".join(choques_detectados)
            print(f"❌ {error_msg}")
            errores.append(error_msg)
            # No continuar con la escritura si hay choques críticos
            return titulos_count, partidas_count, titulos_raiz_creados, errores, info_problemas, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes

        # VERIFICACIÓN DEL INDEX COMPUESTO: numero_item + id_proyecto + id_presupuesto
        index_simulado = set()
        choques_index = []

        for titulo in titulos_preparados:
            if titulo.get("id_titulo_padre") is None:  # Solo títulos raíz
                numero_item = titulo.get("numero_item")
                id_proyecto_titulo = titulo.get("id_proyecto")
                id_presupuesto_titulo = titulo.get("id_presupuesto")
                id_titulo = titulo.get("id_titulo")

                if numero_item and id_proyecto_titulo and id_presupuesto_titulo:
                    clave_index = (numero_item, id_proyecto_titulo, id_presupuesto_titulo)
                    if clave_index in index_simulado:
                        choques_index.append(f"Título {id_titulo}: clave index duplicada en migración {clave_index}")
                    # También verificar contra títulos raíz existentes en BD
                    if numero_item in numero_items_raiz_existentes:
                        # Esto ya debería estar cubierto por la verificación anterior, pero por seguridad
                        choques_index.append(f"Título {id_titulo}: clave index choca con BD existente {clave_index}")
                    index_simulado.add(clave_index)

        if choques_index:
            error_msg = f"CRÍTICO: Choques de index compuesto detectados en presupuesto {id_presupuesto}: " + "; ".join(choques_index)
            print(f"❌ {error_msg}")
            errores.append(error_msg)
            # No continuar con la escritura si hay choques críticos
            return titulos_count, partidas_count, titulos_raiz_creados, errores, info_problemas, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes

        if verbose and index_simulado:
            print(f"✅ Verificación de index compuesto: {len(index_simulado)} claves únicas verificadas")

        if verbose and numero_items_raiz_en_este_presupuesto:
            print(f"✅ Verificación de numero_item raíz: {len(numero_items_raiz_en_este_presupuesto)} títulos raíz, todos con numero_item únicos")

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
# EJECUCIÓN PRINCIPAL
# ============================================

def main():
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
            return
        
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
        
        # 4. Cargar todos los datos en memoria (una sola vez)
        print("\n📦 Cargando datos globales en memoria...")
        mapa_unidades = cargar_unidades_monolito()
        titulos_por_presupuesto = cargar_titulos_monolito_por_presupuesto()
        presupuestos_hijo_con_proyecto = cargar_presupuestos_hijo_con_proyecto()
        ordenes_maximos = cargar_ordenes_maximos_por_presupuesto()
        mapa_detalle_partida = cargar_detalle_partida_monolito()
        numero_items_existentes_por_presupuesto = cargar_numero_items_existentes_por_presupuesto()
        numero_items_raiz_existentes_por_presupuesto = cargar_numero_items_raiz_existentes_por_presupuesto()
        print("✅ Todos los datos globales cargados en memoria\n")
        
        # 5. Inicializar sets para evitar duplicados y contador para IDs de títulos raíz
        modo_prueba = bool(ID_PRESUPUESTO_PRUEBA)
        ids_titulos_existentes = set()
        ids_partidas_existentes = set()
        ids_titulos_mongo_existentes = set()
        ids_partidas_mongo_existentes = set()
        # Set temporal para rastrear IDs generados en esta ejecución (sin agregar a ids_titulos_existentes)
        ids_titulos_generados_esta_ejecucion = set()
        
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
            """Genera un ID único para títulos raíz incrementando el contador en memoria
            Verifica que el ID no exista en la BD antes de retornarlo.
            NOTA: NO agrega el ID a ids_titulos_existentes aquí, se agregará cuando se escriba al JSON"""
            nonlocal contador_id_titulo_raiz, ids_titulos_existentes, ids_titulos_generados_esta_ejecucion
            max_intentos = 10000  # Prevenir loops infinitos
            intentos = 0
            
            while intentos < max_intentos:
                contador_id_titulo_raiz += 1
                id_generado = f"TIT{contador_id_titulo_raiz:010d}"
                
                # Verificar que no esté en los IDs ya generados en esta ejecución (set temporal)
                # ni en los IDs ya escritos al JSON (ids_titulos_existentes)
                if id_generado not in ids_titulos_generados_esta_ejecucion and id_generado not in ids_titulos_existentes:
                    # También verificar en la BD (consulta rápida por índice)
                    existe_en_bd = db_microservicio["titulos"].find_one(
                        {"id_titulo": id_generado},
                        {"_id": 1}  # Solo necesitamos saber si existe, no todos los campos
                    )
                    if not existe_en_bd:
                        # Agregar al set temporal para evitar duplicados en esta ejecución
                        # pero NO a ids_titulos_existentes (se agregará cuando se escriba al JSON)
                        ids_titulos_generados_esta_ejecucion.add(id_generado)
                        return id_generado
                
                # Si el ID ya existe, continuar incrementando
                intentos += 1
            
            raise Exception(f"Error: No se pudo generar un ID único después de {max_intentos} intentos")
        
        # 6. Abrir archivos JSON para escritura
        ruta_titulos = os.path.join(DIRECTORIO_JSON, "titulos.json")
        ruta_partidas = os.path.join(DIRECTORIO_JSON, "partidas.json")
        
        with open(ruta_titulos, 'w', encoding='utf-8') as archivo_titulos, \
             open(ruta_partidas, 'w', encoding='utf-8') as archivo_partidas:
            
            # 7. Procesar cada presupuesto (todo desde memoria)
            total_titulos = 0
            total_partidas = 0
            total_titulos_raiz = 0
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
                numero_items_existentes = numero_items_existentes_por_presupuesto.get(id_presupuesto_hijo, set())
                numero_items_raiz_existentes = numero_items_raiz_existentes_por_presupuesto.get(id_presupuesto_hijo, set())

                if modo_prueba:
                    print(f"[{idx}/{len(ids_presupuestos)}] 📦 Procesando: {id_presupuesto} -> {id_presupuesto_hijo}")
                else:
                    # Modo producción: solo mostrar progreso cada 10 presupuestos
                    if idx % 10 == 0 or idx == len(ids_presupuestos):
                        print(f"[{idx}/{len(ids_presupuestos)}] Procesando presupuestos...")
                
                titulos, partidas, titulos_raiz, errores, info_problemas, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes = procesar_presupuesto_para_json(
                    id_presupuesto, id_presupuesto_hijo, id_proyecto, titulos_presupuesto, orden_maximo_raiz,
                    ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes,
                    archivo_titulos, archivo_partidas, mapa_unidades, mapa_detalle_partida, numero_items_existentes, numero_items_raiz_existentes, modo_prueba, generar_id_titulo_raiz_unico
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
                        'id_proyecto': id_proyecto,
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
            # Cargar nombres de proyectos y presupuestos
            mapa_nombres_proyectos = {}
            mapa_nombres_presupuestos = {}
            
            try:
                # Cargar nombres de proyectos
                ids_proyectos = {pto.get('id_proyecto') for pto in presupuestos_con_problemas if pto.get('id_proyecto')}
                if ids_proyectos:
                    proyectos = list(db_microservicio["proyectos"].find(
                        {"id_proyecto": {"$in": list(ids_proyectos)}},
                        {"id_proyecto": 1, "nombre_proyecto": 1}
                    ))
                    for proyecto in proyectos:
                        mapa_nombres_proyectos[proyecto.get("id_proyecto")] = proyecto.get("nombre_proyecto", "Sin nombre")
                
                # Cargar nombres de presupuestos (tanto padre como hijo)
                ids_presupuestos = set()
                for pto in presupuestos_con_problemas:
                    if pto.get('id_presupuesto'):
                        ids_presupuestos.add(pto['id_presupuesto'])
                    if pto.get('id_presupuesto_hijo'):
                        ids_presupuestos.add(pto['id_presupuesto_hijo'])
                
                if ids_presupuestos:
                    presupuestos = list(db_microservicio["presupuestos"].find(
                        {"id_presupuesto": {"$in": list(ids_presupuestos)}},
                        {"id_presupuesto": 1, "nombre_presupuesto": 1}
                    ))
                    for presupuesto in presupuestos:
                        mapa_nombres_presupuestos[presupuesto.get("id_presupuesto")] = presupuesto.get("nombre_presupuesto", "Sin nombre")
            except Exception as e:
                print(f"⚠️ Error cargando nombres: {e}")
                import traceback
                traceback.print_exc()
            
            print(f"\n⚠️  PRESUPUESTOS CON PROBLEMAS: {len(presupuestos_con_problemas)}")
            print("-" * 100)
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
                
                # Obtener nombres
                nombre_proyecto = mapa_nombres_proyectos.get(pto.get('id_proyecto'), 'N/A')
                nombre_presupuesto_padre = mapa_nombres_presupuestos.get(pto.get('id_presupuesto'), 'N/A')
                nombre_presupuesto_hijo = mapa_nombres_presupuestos.get(pto.get('id_presupuesto_hijo'), 'N/A')
                
                # Mostrar nombres completos sin truncar
                print(f"   📋 [{pto.get('id_proyecto', 'N/A')}] {nombre_proyecto}")
                print(f"      Presupuesto: {pto['id_presupuesto']} ({nombre_presupuesto_padre}) -> {pto['id_presupuesto_hijo']} ({nombre_presupuesto_hijo})")
                print(f"      Problemas: {', '.join(problemas)}")
                print()
            print("-" * 100)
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
if __name__ == "__main__":
    main()

