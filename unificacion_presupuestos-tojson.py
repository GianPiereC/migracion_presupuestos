# ============================================
# MIGRADOR DE UNIFICACIÓN DE PRESUPUESTOS A JSON
# Unifica múltiples presupuestos y exporta a JSON para importar con mongoimport
# Basado en test_unificacion_simple.py pero genera JSON en lugar de solo mostrar resultados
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
# CONFIGURACION
# ============================================

MONOLITO_URI = "mongodb+srv://rramos:i6ayjanM0U7KyGwa@cluster0.xinqt.mongodb.net/inacons2?retryWrites=true&w=majority"

#uri actual db cluster propio
MICROSERVICIO_URI="mongodb+srv://piergamer777:Piergamer7.@cluster0.pxshi2d.mongodb.net/presupuestotest"

#uri actual db test 
##MICROSERVICIO_URI="mongodb+srv://rolandoramos2013:2BE9k3fVdQGWS3c5@cluster0.7r1n9nb.mongodb.net/presupuesto_test?retryWrites=true&w=majority"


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
    print(f"❌ Error de conexion: {e}")
    sys.exit(1)

# ============================================
# FUNCIONES DE UTILIDAD
# ============================================

def generar_siguiente_id_titulo() -> str:
    """Genera el siguiente ID para titulos"""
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
        print(f"⚠️ Error generando ID titulo: {e}")
        raise

def generar_siguiente_id_partida() -> str:
    """Genera el siguiente ID para partidas"""
    try:
        ultimo = db_microservicio["partidas"].find_one(
            {"id_partida": {"$regex": "^PRT"}},
            sort=[("id_partida", -1)]
        )

        if not ultimo:
            return "PRT0000000001"

        ultimo_numero = int(ultimo["id_partida"].replace("PRT", ""))
        siguiente_numero = ultimo_numero + 1
        return f"PRT{siguiente_numero:010d}"
    except Exception as e:
        print(f"⚠️ Error generando ID partida: {e}")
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

def obtener_todos_los_presupuestos_hijos(presupuestos_base: List[str]) -> Dict[str, str]:
    """
    Obtiene todos los presupuestos hijos v1 de los presupuestos base
    Retorna: mapa id_presupuesto_base -> id_presupuesto_hijo
    """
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

def borrar_titulos_partidas_presupuestos(ids_presupuestos_hijo: List[str]) -> Tuple[int, int]:
    """
    BORRA todos los títulos y partidas de TODOS los presupuestos hijos especificados
    SOLO del microservicio (destino), NO del monolito
    Retorna: (titulos_borrados, partidas_borradas)
    """
    if not ids_presupuestos_hijo:
        return 0, 0
    
    print(f"\n🗑️  BORRANDO títulos y partidas de {len(ids_presupuestos_hijo)} presupuestos hijos:")
    for id_presupuesto_hijo in ids_presupuestos_hijo:
        print(f"   - {id_presupuesto_hijo}")
    print("   (Solo del microservicio destino, monolito intacto)")
    
    try:
        # Borrar títulos de TODOS los presupuestos hijos
        resultado_titulos = db_microservicio["titulos"].delete_many({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        titulos_borrados = resultado_titulos.deleted_count
        
        # Borrar partidas de TODOS los presupuestos hijos
        resultado_partidas = db_microservicio["partidas"].delete_many({
            "id_presupuesto": {"$in": ids_presupuestos_hijo}
        })
        partidas_borradas = resultado_partidas.deleted_count
        
        print(f"   ✅ Borrados: {titulos_borrados} títulos, {partidas_borradas} partidas")
        return titulos_borrados, partidas_borradas
        
    except Exception as e:
        print(f"   ⚠️  Error borrando: {e}")
        return 0, 0

def obtener_presupuesto_hijo_y_proyecto(id_presupuesto_base: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Obtiene el presupuesto hijo v1 y su id_proyecto desde el microservicio
    Retorna: (id_presupuesto_hijo, id_proyecto) o (None, None) si no existe
    """
    try:
        # Buscar el presupuesto hijo v1 que tiene este presupuesto como base
        presupuesto_hijo = db_microservicio["presupuestos"].find_one({
            "es_padre": False,
            "version": 1,
            "id_presupuesto_base": id_presupuesto_base
        }, {"id_presupuesto": 1, "id_proyecto": 1})
        
        if presupuesto_hijo:
            id_presupuesto_hijo = presupuesto_hijo.get("id_presupuesto")
            id_proyecto = presupuesto_hijo.get("id_proyecto")
            print(f"   ✅ Presupuesto hijo encontrado: {id_presupuesto_hijo}, Proyecto: {id_proyecto}")
            return id_presupuesto_hijo, id_proyecto
        else:
            print(f"   ⚠️  No se encontró presupuesto hijo v1 para {id_presupuesto_base}")
            return None, None
            
    except Exception as e:
        print(f"   ⚠️  Error obteniendo presupuesto hijo: {e}")
        return None, None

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

def cargar_detalle_partida_en_memoria(elementos: List[Dict]) -> Dict[str, Dict]:
    """
    Carga TODOS los detalle_partida necesarios en memoria (una sola consulta)
    Retorna: mapa id_titulo -> detalle_partida
    """
    # Extraer todos los id_titulo que son partidas
    ids_partidas = []
    for elemento in elementos:
        if elemento.get("tipo") == "PARTIDA":
            ids_partidas.append(elemento.get("id_titulo"))
    
    if not ids_partidas:
        return {}
    
    print(f"   📦 Cargando {len(ids_partidas)} detalle_partida en memoria...")
    
    # Consulta única con $in
    detalles = list(db_monolito["detalle_partida"].find({
        "id_titulo": {"$in": ids_partidas}
    }))
    
    # Crear mapa
    mapa = {}
    for detalle in detalles:
        id_titulo = detalle.get("id_titulo")
        if id_titulo:
            mapa[id_titulo] = detalle
    
    print(f"   ✅ Cargados {len(mapa)} detalle_partida en memoria")
    return mapa

# ============================================
# FUNCIONES DE PROCESAMIENTO (desde test_unificacion_simple.py)
# ============================================

def identificar_huerfanos_con_mapa_completo(
    todos_los_elementos: List[Dict], 
    mapa_elementos_completo: Dict[str, Dict],
    mapa_detalle_partida: Dict[str, Dict] = None
) -> Tuple[List[Dict], List[Dict], Set[str]]:
    """
    Identifica huérfanos usando el mapa completo de TODOS los presupuestos consolidados
    Esto permite detectar referencias cruzadas válidas entre presupuestos
    
    Retorna: (elementos_con_padre_valido, elementos_huerfanos, ids_titulos_referenciados_inexistentes)
    También identifica todos los IDs de títulos que son referenciados pero no existen
    (tanto por títulos como por partidas)
    """
    if mapa_detalle_partida is None:
        mapa_detalle_partida = {}
    
    elementos_con_padre = []
    elementos_huerfanos = []
    ids_titulos_referenciados_inexistentes = set()

    # Primera pasada: identificar elementos huérfanos y títulos referenciados inexistentes
    for elemento in todos_los_elementos:
        id_titulo_padre = elemento.get("id_titulo_padre")

        # Es huérfano SOLO si:
        # - Tiene padre (id_titulo_padre NO es null)
        # - PERO el padre no existe en el mapa completo de TODOS los presupuestos
        # Los elementos raíz (sin padre) NO son huérfanos
        es_huerfano = (
            id_titulo_padre is not None and
            id_titulo_padre not in mapa_elementos_completo
        )

        if es_huerfano:
            elementos_huerfanos.append(elemento)
            # Agregar el id_titulo_padre a los referenciados inexistentes
            ids_titulos_referenciados_inexistentes.add(id_titulo_padre)
        else:
            elementos_con_padre.append(elemento)
    
    # Segunda pasada: identificar títulos referenciados por partidas que no existen
    # Una partida es un elemento que tiene detalle_partida O tiene tipo == "PARTIDA"
    for elemento in todos_los_elementos:
        id_titulo = elemento.get("id_titulo")
        es_partida = (
            elemento.get("tipo") == "PARTIDA" or 
            (id_titulo and id_titulo in mapa_detalle_partida)
        )
        
        if es_partida:
            id_titulo_padre = elemento.get("id_titulo_padre")
            if id_titulo_padre and id_titulo_padre not in mapa_elementos_completo:
                ids_titulos_referenciados_inexistentes.add(id_titulo_padre)

    return elementos_con_padre, elementos_huerfanos, ids_titulos_referenciados_inexistentes

def reordenar_por_hermanos_con_offset(
    elementos: List[Dict], 
    orden_inicial_raiz: int = 1,
    id_presupuesto_base: Optional[str] = None
) -> Tuple[List[Dict], Dict]:
    """
    Reordena elementos asignando orden secuencial por grupo de hermanos
    orden_inicial_raiz: El numero desde donde empezar la numeracion de titulos raiz
    id_presupuesto_base: ID del presupuesto base (para priorizarlo en el ordenamiento)
    """
    # Construir arbol jerarquico
    arbol = {}
    raices = []

    # Inicializar arbol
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

    # Funcion recursiva para reordenar hermanos
    def reordenar_nodo(id_elemento: str, orden_inicial: int = 1):
        """Reordena los hijos de un elemento, asignando orden secuencial desde 1"""
        if id_elemento not in arbol:
            return

        hijos = arbol[id_elemento]["hijos"]
        if not hijos:
            return

        # Ordenar hijos: primero por presupuesto origen (base primero), luego por orden
        def clave_ordenamiento_hijo(id_hijo: str):
            elem_hijo = arbol[id_hijo]["elemento"]
            presupuesto_origen = elem_hijo.get("_presupuesto_origen", "")
            orden_original = elem_hijo.get("orden", 0)
            
            # Si hay presupuesto base, priorizarlo
            if id_presupuesto_base:
                es_base = 0 if presupuesto_origen == id_presupuesto_base else 1
                return (es_base, orden_original)
            else:
                return (0, orden_original)
        
        hijos.sort(key=clave_ordenamiento_hijo)

        # Reasignar orden secuencial (1, 2, 3...) para los hermanos
        for i, id_hijo in enumerate(hijos):
            nuevo_orden = orden_inicial + i
            arbol[id_hijo]["elemento"]["orden_nuevo"] = nuevo_orden
            # Recursivamente reordenar los hijos de este hijo (empezando desde 1)
            reordenar_nodo(id_hijo, 1)

    # Ordenar raices: primero por presupuesto origen (base primero), luego por orden
    def clave_ordenamiento_raiz(id_raiz: str):
        elem_raiz = arbol[id_raiz]["elemento"]
        presupuesto_origen = elem_raiz.get("_presupuesto_origen", "")
        orden_original = elem_raiz.get("orden", 0)
        
        # Si hay presupuesto base, priorizarlo
        if id_presupuesto_base:
            es_base = 0 if presupuesto_origen == id_presupuesto_base else 1
            return (es_base, orden_original)
        else:
            return (0, orden_original)
    
    raices.sort(key=clave_ordenamiento_raiz)

    # MODIFICACION CLAVE: Usar orden_inicial_raiz para titulos raiz
    for i, id_raiz in enumerate(raices):
        arbol[id_raiz]["elemento"]["orden_nuevo"] = orden_inicial_raiz + i  # <-- AQUI EMPIEZA DESDE EL OFFSET
        reordenar_nodo(id_raiz, 1)

    # Calcular numero_item dinamicamente para todos los elementos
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

            # Calcular para hijos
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

def crear_titulo_raiz_para_huerfanos_en_memoria(
    elementos_huerfanos: List[Dict],
    id_presupuesto: str,
    id_proyecto: str,
    orden_raiz: int
) -> Tuple[Dict, Dict[str, str]]:
    """
    Crea título raíz 'REORDENAR' en memoria para agrupar elementos huérfanos o referencias rotas
    """
    mapa_huerfanos_a_raiz = {}
    
    # Crear un titulo raiz para todos los huerfanos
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
        "_id": ObjectId(),  # Generar nuevo ObjectId para el titulo raiz
        "id_titulo": id_titulo_raiz,
        "id_presupuesto": id_presupuesto,
        "id_proyecto": id_proyecto,
        "id_titulo_padre": None,
        "nivel": 1,
        "numero_item": str(orden_raiz),  # Se recalculara despues con reordenar_por_hermanos
        "descripcion": descripcion_raiz,
        "tipo": "TITULO",
        "orden": orden_raiz,  # Se recalculara despues con reordenar_por_hermanos
        "total_parcial": parcial_total_huerfanos,
        "id_especialidad": id_especialidad,
        "fecha_creacion": obtener_fecha_actual()
    }

    # Mapear todos los huerfanos a este titulo raiz
    for huerfano in elementos_huerfanos:
        mapa_huerfanos_a_raiz[huerfano["id_titulo"]] = id_titulo_raiz

    return titulo_raiz, mapa_huerfanos_a_raiz

# ============================================
# FUNCIONES DE PREPARACIÓN PARA JSON
# ============================================

def preparar_titulos_para_json(
    elementos: List[Dict],
    mapa_huerfanos_a_raiz: Dict[str, str],
    id_presupuesto_hijo: str,
    id_proyecto: str,
    ids_existentes: Set[str],
    ids_mongo_existentes: Set
) -> List[Dict]:
    """
    Prepara titulos para exportar a JSON
    Retorna lista de documentos listos para escribir a JSON
    """
    titulos_preparados = []

    for elemento in elementos:
        if elemento.get("tipo") != "TITULO":
            continue  # Solo titulos aqui

        # Verificar duplicado (por id_titulo o _id)
        id_titulo = elemento["id_titulo"]
        id_mongo = elemento.get("_id")

        if id_titulo in ids_existentes:
            continue

        if id_mongo and id_mongo in ids_mongo_existentes:
            continue

        # Determinar el padre correcto
        id_titulo_padre_original = elemento.get("id_titulo_padre")

        # Si el padre era valido, mantenerlo; si no, usar el titulo raiz asignado
        id_titulo_padre_final = mapa_huerfanos_a_raiz.get(
            id_titulo_padre_original,
            id_titulo_padre_original
        )

        # Si es huerfano, actualizar descripcion con item original
        descripcion = elemento.get("descripcion", "")
        if id_titulo_padre_original in mapa_huerfanos_a_raiz:
            item_original = elemento.get("item", "")
            descripcion = f"(item anterior {item_original}) - {descripcion}"

        # Asegurar que siempre haya un _id (si no existe, generar uno)
        id_mongo_original = elemento.get("_id")
        if not id_mongo_original:
            id_mongo_original = ObjectId()

        # Asegurar que orden_nuevo y numero_item esten presentes
        orden_nuevo = elemento.get("orden_nuevo")
        if orden_nuevo is None:
            orden_nuevo = elemento.get("orden", 1)

        numero_item = elemento.get("numero_item")
        if not numero_item:
            numero_item = str(orden_nuevo)

        titulo_destino = {
            "_id": id_mongo_original,  # MANTENER _id ORIGINAL DEL MONOLITO (o generar si no existe)
            "id_titulo": id_titulo,  # MANTENER id_titulo ORIGINAL
            "id_presupuesto": id_presupuesto_hijo,
            "id_proyecto": id_proyecto,
            "id_titulo_padre": id_titulo_padre_final,
            "nivel": elemento.get("nivel", 1),
            "numero_item": numero_item,  # Usar numero_item calculado dinamicamente
            "descripcion": descripcion,
            "tipo": elemento.get("tipo", "TITULO"),
            "orden": orden_nuevo,  # Usar orden_nuevo (por hermanos)
            "total_parcial": elemento.get("parcial", elemento.get("total_parcial", 0)),  # COPIAR PARCIAL EXISTENTE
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
    mapa_detalle_partida: Dict[str, Dict],  # MAPA EN MEMORIA
    mapa_unidades: Dict[ObjectId, str],  # MAPA DE UNIDADES
    ids_titulos_validos: Set[str] = None,  # Títulos válidos (opcional)
    orden_maximo_raiz: int = 0  # Para crear título raíz dinámicamente si es necesario
) -> Tuple[List[Dict], Optional[Dict]]:
    """
    Prepara partidas para exportar a JSON
    MANTIENE el id_titulo original del monolito como id_partida (para rastrear datos antiguos)
    Puede crear un título raíz dinámicamente si detecta referencias rotas
    Retorna: (lista_partidas_preparadas, titulo_raiz_creado_dinamico)
    """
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
            continue  # Solo partidas aqui

        # MANTENER el id_titulo original del monolito como id_partida
        id_partida = elemento["id_titulo"]
        id_mongo = elemento.get("_id")

        # Verificar duplicado (por id_partida o _id)
        if id_partida in ids_partidas_existentes:
            continue

        if id_mongo and id_mongo in ids_mongo_existentes:
            continue

        # Obtener detalle de partida desde memoria (NO consultar BD)
        detalle_partida = mapa_detalle_partida.get(elemento["id_titulo"])

        # Determinar el titulo padre correcto
        id_titulo_padre_original = elemento.get("id_titulo_padre")
        
        # IMPORTANTE: Si el id_titulo_padre está en el mapa de huérfanos, redirigirlo al título raíz
        # Esto asegura que TODAS las partidas que referencian títulos inexistentes apunten al título raíz
        if id_titulo_padre_original and id_titulo_padre_original in mapa_huerfanos_a_raiz:
            # El título padre original es inexistente, redirigir al título raíz
            id_titulo_padre_final = mapa_huerfanos_a_raiz[id_titulo_padre_original]
        else:
            id_titulo_padre_final = id_titulo_padre_original
        
        # Validar que el título padre final existe en los títulos válidos
        # Si no existe (y no está en el mapa), redirigirlo al título raíz si hay uno o crear uno
        if id_titulo_padre_final and id_titulo_padre_final not in ids_titulos_validos:
            # Buscar el título raíz en el mapa
            titulo_raiz = next(
                (id_raiz for id_raiz in set(mapa_huerfanos_a_raiz.values()) if id_raiz),
                None
            )
            if titulo_raiz:
                # Agregar esta referencia al mapa si no está ya mapeada
                if id_titulo_padre_original not in mapa_huerfanos_a_raiz:
                    mapa_huerfanos_a_raiz[id_titulo_padre_original] = titulo_raiz
                id_titulo_padre_final = titulo_raiz
            else:
                # No hay título raíz disponible, crear uno ahora
                if titulo_raiz_creado is None:
                    orden_raiz = orden_maximo_raiz + 1
                    titulo_raiz_creado, mapa_nuevo = crear_titulo_raiz_para_huerfanos_en_memoria(
                        [], id_presupuesto_hijo, id_proyecto, orden_raiz
                    )
                    # Agregar el título raíz al mapa
                    titulo_raiz = titulo_raiz_creado["id_titulo"]
                    mapa_huerfanos_a_raiz[id_titulo_padre_original] = titulo_raiz
                    ids_titulos_validos.add(titulo_raiz)
                    print(f"✅ Título 'REORDENAR' creado dinámicamente: {titulo_raiz} (orden {orden_raiz}) - {titulo_raiz_creado['descripcion']}")
                else:
                    titulo_raiz = titulo_raiz_creado["id_titulo"]
                    # Agregar esta referencia al mapa
                    mapa_huerfanos_a_raiz[id_titulo_padre_original] = titulo_raiz
                
                id_titulo_padre_final = titulo_raiz

        # Si es huerfano, actualizar descripcion con item original
        descripcion = elemento.get("descripcion", "")
        if id_titulo_padre_original and id_titulo_padre_original in mapa_huerfanos_a_raiz:
            item_original = elemento.get("item", "")
            descripcion = f"(item anterior {item_original}) - {descripcion}"

        # Asegurar que siempre haya un _id (si no existe, generar uno)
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
            "_id": id_mongo_original_partida,  # MANTENER _id ORIGINAL DEL MONOLITO (o generar si no existe)
            "id_partida": id_partida,  # MANTENER id_titulo ORIGINAL DEL MONOLITO COMO id_partida
            "id_presupuesto": id_presupuesto_hijo,
            "id_proyecto": id_proyecto,
            "id_titulo": id_titulo_padre_final,  # Referencia al titulo padre
            "id_partida_padre": None,  # No hay subpartidas en monolito
            "nivel_partida": elemento.get("nivel", 1),
            "numero_item": elemento.get("numero_item", str(elemento.get("orden_nuevo", 1))),  # Usar numero_item calculado dinamicamente
            "descripcion": descripcion,
            "unidad_medida": unidad_nombre,  # USAR NOMBRE EN LUGAR DE ID
            "metrado": detalle_partida.get("metrado", 0) if detalle_partida else 0,
            "precio_unitario": detalle_partida.get("precio", 0) if detalle_partida else 0,
            "parcial_partida": elemento.get("parcial", 0),  # COPIAR PARCIAL EXISTENTE
            "orden": elemento.get("orden_nuevo", elemento.get("orden", 1)),  # Usar orden_nuevo (por hermanos)
            "estado": "Activa"
        }

        partidas_preparadas.append(partida_destino)
        ids_partidas_existentes.add(id_partida)
        if id_mongo_original_partida:
            ids_mongo_existentes.add(id_mongo_original_partida)

    return partidas_preparadas, titulo_raiz_creado

# ============================================
# FUNCION PRINCIPAL DE UNIFICACION Y EXPORTACION
# ============================================

def unificar_presupuestos_y_exportar_json(
    presupuestos_a_unificar: List[str],  # Lista de IDs de presupuestos del monolito
    id_presupuesto_hijo: str,  # ID del presupuesto hijo unificado
    id_proyecto: str,  # ID del proyecto
    archivo_titulos,
    archivo_partidas,
    ids_titulos_existentes: Set[str],
    ids_partidas_existentes: Set[str],
    ids_titulos_mongo_existentes: Set,
    ids_partidas_mongo_existentes: Set,
    mapa_unidades: Dict[ObjectId, str]  # MAPA DE UNIDADES
) -> Tuple[Dict, int, int]:
    """
    Unifica presupuestos y exporta títulos y partidas a archivos JSON

    Retorna: (estadisticas, titulos_count, partidas_count)
    """

    print("=" * 100)
    print("CARGA INICIAL Y PROCESAMIENTO EN MEMORIA")
    print("=" * 100)
    print(f"Presupuestos a unificar: {presupuestos_a_unificar}")
    print(f"Presupuesto hijo destino: {id_presupuesto_hijo}")
    print(f"Proyecto: {id_proyecto}")
    print()

    # 1. CARGA INICIAL: Cargar TODOS los presupuestos en memoria desde el monolito
    print("CARGANDO PRESUPUESTOS DEL MONOLITO...")
    presupuestos_cargados = {}

    for id_presupuesto in presupuestos_a_unificar:
        print(f"  Cargando presupuesto: {id_presupuesto}")
        titulos_presupuesto = list(db_monolito["titulo"].find({
            "id_presupuesto": id_presupuesto
        }))

        if titulos_presupuesto:
            presupuestos_cargados[id_presupuesto] = titulos_presupuesto
            print(f"    OK {len(titulos_presupuesto)} titulos/partidas cargados")
        else:
            print(f"    AVISO: No se encontraron titulos/partidas para {id_presupuesto}")

    total_elementos_cargados = sum(len(elementos) for elementos in presupuestos_cargados.values())
    print(f"\nTOTAL ELEMENTOS CARGADOS: {total_elementos_cargados}")
    print()

    # 1.5 ANALISIS DE REFERENCIAS CRUZADAS ENTRE PRESUPUESTOS
    print("ANALIZANDO REFERENCIAS CRUZADAS ENTRE PRESUPUESTOS...")
    todos_los_elementos = []
    mapa_elementos_por_id = {}

    # Consolidar todos los elementos en un solo conjunto
    for id_presupuesto, elementos in presupuestos_cargados.items():
        for elemento in elementos:
            elemento_copia = elemento.copy()
            elemento_copia["_presupuesto_origen"] = id_presupuesto  # Marcar origen
            todos_los_elementos.append(elemento_copia)
            mapa_elementos_por_id[elemento["id_titulo"]] = elemento_copia

    print(f"Total elementos consolidados: {len(todos_los_elementos)}")

    # Verificar referencias cruzadas
    referencias_validas = 0
    referencias_invalidas = 0

    for elemento in todos_los_elementos:
        id_padre = elemento.get("id_titulo_padre")
        if id_padre:
            if id_padre in mapa_elementos_por_id:
                referencias_validas += 1
            else:
                referencias_invalidas += 1

    print(f"Referencias validas: {referencias_validas}")
    print(f"Referencias invalidas: {referencias_invalidas}")
    print()

    # 2. CARGAR DETALLE_PARTIDA EN MEMORIA (ANTES de identificar huérfanos)
    print("CARGANDO DETALLE_PARTIDA EN MEMORIA...")
    mapa_detalle_partida = cargar_detalle_partida_en_memoria(todos_los_elementos)
    print()

    # 3. PROCESAMIENTO EN MEMORIA: Unificar jerarquias usando TODOS los elementos consolidados
    print("PROCESANDO TODOS LOS PRESUPUESTOS UNIFICADOS...")

    estadisticas = {
        "presupuestos_procesados": len(presupuestos_cargados),
        "total_elementos_originales": total_elementos_cargados,
        "elementos_finales": 0,
        "huerfanos_detectados": 0,
        "referencias_rotas_detectadas": 0,
        "titulos_raiz_creados": 0,
        "jerarquia_consecutiva": True,
        "referencias_cruzadas_validas": referencias_validas,
        "referencias_cruzadas_invalidas": referencias_invalidas
    }

    # 3.1 IDENTIFICAR HUÉRFANOS USANDO TODOS LOS ELEMENTOS CONSOLIDADOS
    print("IDENTIFICANDO HUERFANOS EN CONJUNTO CONSOLIDADO...")
    elementos_con_padre, elementos_huerfanos, ids_titulos_referenciados_inexistentes = identificar_huerfanos_con_mapa_completo(
        todos_los_elementos, mapa_elementos_por_id, mapa_detalle_partida
    )

    if elementos_huerfanos:
        print(f"⚠️  AVISO: {len(elementos_huerfanos)} huérfanos encontrados en conjunto consolidado")
        estadisticas["huerfanos_detectados"] = len(elementos_huerfanos)
        # Mostrar algunos ejemplos
        for i, huerfano in enumerate(elementos_huerfanos[:5]):
            print(f"   - Huérfano {i+1}: {huerfano.get('id_titulo')} - {huerfano.get('descripcion', 'Sin descripción')[:50]}")
            print(f"     Padre inexistente: {huerfano.get('id_titulo_padre')}")
        if len(elementos_huerfanos) > 5:
            print(f"   ... y {len(elementos_huerfanos) - 5} más")
    
    if ids_titulos_referenciados_inexistentes:
        print(f"⚠️  AVISO: {len(ids_titulos_referenciados_inexistentes)} títulos referenciados que no existen")
        print(f"   IDs de títulos inexistentes: {list(ids_titulos_referenciados_inexistentes)[:10]}")
        if not elementos_huerfanos:
            print(f"   ℹ️  Se creará un título raíz 'REORDENAR' para redirigir estas referencias")
        estadisticas["referencias_rotas_detectadas"] = len(ids_titulos_referenciados_inexistentes)
    else:
        estadisticas["referencias_rotas_detectadas"] = 0
    
    if not elementos_huerfanos and not ids_titulos_referenciados_inexistentes:
        print("✅ OK: No se encontraron huérfanos ni referencias rotas en el conjunto consolidado")

    print()

    # 3.2 REORDENAR TODOS LOS ELEMENTOS CON PADRE
    # Obtener presupuesto base (primer presupuesto en la lista)
    id_presupuesto_base_orden = presupuestos_a_unificar[0] if presupuestos_a_unificar else None
    
    print("REORDENANDO JERARQUIA COMPLETA...")
    print(f"   Presupuesto base para ordenamiento: {id_presupuesto_base_orden}")
    elementos_con_padre_ordenados, arbol_con_padre = reordenar_por_hermanos_con_offset(
        elementos_con_padre, 
        1,  # Empezar desde 1 para toda la jerarquía unificada
        id_presupuesto_base_orden  # Pasar presupuesto base para priorizarlo
    )

    # 3.3 PREPARAR TÍTULO RAÍZ PARA HUÉRFANOS Y REFERENCIAS ROTAS CONSOLIDADAS
    mapa_huerfanos_a_raiz = {}
    elementos_finales_ordenados = elementos_con_padre_ordenados.copy()

    # IMPORTANTE: Crear título raíz si hay huérfanos O si hay títulos referenciados inexistentes
    # (incluso si no hay elementos huérfanos, puede haber partidas que referencien títulos inexistentes)
    if elementos_huerfanos or ids_titulos_referenciados_inexistentes:
        # Crear título raíz para TODOS los huérfanos consolidados
        titulos_raiz_existentes = [e for e in elementos_con_padre_ordenados if e.get("id_titulo_padre") is None]
        orden_raiz = len(titulos_raiz_existentes) + 1

        titulo_raiz, mapa_huerfanos_a_raiz = crear_titulo_raiz_para_huerfanos_en_memoria(
            elementos_huerfanos, id_presupuesto_hijo, id_proyecto, orden_raiz
        )

        print(f"TITULO RAIZ 'REORDENAR' creado: {titulo_raiz['id_titulo']} (orden: {orden_raiz})")
        if elementos_huerfanos:
            print(f"  Agrupa {len(elementos_huerfanos)} huérfanos de todos los presupuestos")
        if ids_titulos_referenciados_inexistentes:
            print(f"  Redirige {len(ids_titulos_referenciados_inexistentes)} referencias rotas")

        # IMPORTANTE: Mapear TODOS los títulos referenciados inexistentes al título raíz
        # Esto incluye no solo los huérfanos directos, sino también los títulos que son referenciados
        # por partidas pero que no existen
        for id_titulo_inexistente in ids_titulos_referenciados_inexistentes:
            if id_titulo_inexistente not in mapa_huerfanos_a_raiz:
                mapa_huerfanos_a_raiz[id_titulo_inexistente] = titulo_raiz["id_titulo"]
                print(f"   🔗 Mapeando título inexistente {id_titulo_inexistente} -> {titulo_raiz['id_titulo']}")

        # Asignar padre a todos los huérfanos (si los hay)
        for huerfano in elementos_huerfanos:
            huerfano["id_titulo_padre"] = titulo_raiz["id_titulo"]

        # Agregar título raíz y huérfanos al resultado final
        elementos_finales_ordenados.append(titulo_raiz)
        elementos_finales_ordenados.extend(elementos_huerfanos)
        estadisticas["titulos_raiz_creados"] = 1

        # Reordenar todo junto una vez más
        elementos_finales_ordenados, arbol_completo = reordenar_por_hermanos_con_offset(
            elementos_finales_ordenados, 
            1,
            id_presupuesto_base_orden  # Pasar presupuesto base para priorizarlo
        )
    else:
        elementos_finales_ordenados = elementos_con_padre_ordenados

    print()

    # 4. PREPARAR PARA EXPORTACIÓN A JSON
    print("PREPARANDO DOCUMENTOS PARA JSON...")
    
    # Calcular el orden máximo de los elementos válidos (títulos raíz) para usar en partidas
    orden_maximo_validos = 0
    for elem in elementos_finales_ordenados:
        if elem.get("id_titulo_padre") is None:
            orden_nuevo = elem.get("orden_nuevo", elem.get("orden", 0))
            if orden_nuevo > orden_maximo_validos:
                orden_maximo_validos = orden_nuevo
    
    # Crear un set de todos los id_titulo que existen (títulos válidos)
    ids_titulos_validos = {
        elem.get("id_titulo") 
        for elem in elementos_finales_ordenados 
        if elem.get("tipo") == "TITULO" and elem.get("id_titulo")
    }
    
    # Agregar el título raíz a los títulos válidos si existe
    if mapa_huerfanos_a_raiz:
        for id_raiz in set(mapa_huerfanos_a_raiz.values()):
            if id_raiz:
                ids_titulos_validos.add(id_raiz)
    
    titulos_preparados = preparar_titulos_para_json(
        elementos_finales_ordenados,
        mapa_huerfanos_a_raiz,
        id_presupuesto_hijo,
        id_proyecto,
        ids_titulos_existentes,
        ids_titulos_mongo_existentes
    )
    
    # Agregar los títulos preparados a los títulos válidos
    for titulo in titulos_preparados:
        ids_titulos_validos.add(titulo.get("id_titulo"))

    partidas_preparadas, titulo_raiz_creado_dinamico = preparar_partidas_para_json(
        elementos_finales_ordenados,
        mapa_huerfanos_a_raiz,
        id_presupuesto_hijo,
        id_proyecto,
        ids_partidas_existentes,
        ids_partidas_mongo_existentes,
        mapa_detalle_partida,  # Pasar mapa en memoria
        mapa_unidades,  # Pasar mapa de unidades
        ids_titulos_validos,  # Pasar set de títulos válidos
        orden_maximo_validos  # Pasar orden máximo para crear título raíz dinámico
    )
    
    # Si se creó un título raíz dinámicamente, agregarlo a los títulos preparados
    if titulo_raiz_creado_dinamico:
        titulos_preparados.append(titulo_raiz_creado_dinamico)
        estadisticas["titulos_raiz_creados"] += 1
        print(f"✅ Título raíz dinámico agregado a títulos preparados")

    # 4. ESCRIBIR A ARCHIVOS JSON
    titulos_count = 0
    partidas_count = 0

    for titulo in titulos_preparados:
        titulo_json = convertir_objectid_a_mongo_json(titulo)
        archivo_titulos.write(json.dumps(titulo_json, ensure_ascii=False) + "\n")
        titulos_count += 1

    for partida in partidas_preparadas:
        partida_json = convertir_objectid_a_mongo_json(partida)
        archivo_partidas.write(json.dumps(partida_json, ensure_ascii=False) + "\n")
        partidas_count += 1

    estadisticas["elementos_finales"] = len(elementos_finales_ordenados)

    print(f"✅ {titulos_count} títulos escritos a JSON")
    print(f"✅ {partidas_count} partidas escritas a JSON")
    print()

    return estadisticas, titulos_count, partidas_count

# ============================================
# EJECUCION PRINCIPAL
# ============================================

def main():
    print("\n" + "=" * 100)
    print("🚀 MIGRADOR DE UNIFICACIÓN DE PRESUPUESTOS A JSON")
    print("=" * 100)

    inicio = datetime.now()
    
    try:
        # Crear directorio de salida
        os.makedirs(DIRECTORIO_JSON, exist_ok=True)

        # Configuración: Presupuestos a unificar
        # NOTA: Ajustar según necesidades. También se puede pasar como argumento.
        presupuestos_a_unificar = [
            #"PTO0000000110",  # Primer presupuesto (base) - CU_DIV06 ADICIONAL N°01
            #"PTO0000000109" 
            "PTO0000000112",  # Primer presupuesto (base) - CU_DIV06 ADICIONAL N°01
            "PTO0000000113"   # Segundo presupuesto - CU-PLAN3 HABILITACION URBANA LA PLANICIE 4B
        ]

        # Obtener argumentos de línea de comandos si existen
        if len(sys.argv) > 1:
            # Si se pasan argumentos, usarlos como lista de presupuestos
            presupuestos_a_unificar = [arg.strip() for arg in sys.argv[1:] if arg.strip().startswith('PTO')]

        if not presupuestos_a_unificar:
            print("❌ ERROR: Debe especificar al menos un presupuesto para unificar")
            print("   Uso: python unificacion_presupuestos-tojson.py PTO0000000110 PTO0000000109")
            return

        # OBTENER TODOS los presupuestos hijos v1 de los presupuestos a unificar
        print("🔍 Obteniendo presupuestos hijos v1 de todos los presupuestos a unificar...")
        mapa_presupuestos_hijos = obtener_todos_los_presupuestos_hijos(presupuestos_a_unificar)
        
        if not mapa_presupuestos_hijos:
            print(f"❌ ERROR: No se encontraron presupuestos hijos v1 para ningún presupuesto")
            print("   Asegúrate de que los presupuestos tengan hijos v1 migrados en el microservicio")
            return
        
        # El primer presupuesto será el destino donde se unificarán todos
        id_presupuesto_base_destino = presupuestos_a_unificar[0]
        id_presupuesto_hijo = mapa_presupuestos_hijos.get(id_presupuesto_base_destino)
        
        if not id_presupuesto_hijo:
            print(f"❌ ERROR: No se pudo obtener presupuesto hijo v1 para el destino {id_presupuesto_base_destino}")
            return
        
        # Obtener id_proyecto del presupuesto hijo destino
        id_presupuesto_hijo_doc = db_microservicio["presupuestos"].find_one(
            {"id_presupuesto": id_presupuesto_hijo},
            {"id_proyecto": 1}
        )
        
        if not id_presupuesto_hijo_doc:
            print(f"❌ ERROR: No se encontró el presupuesto hijo destino {id_presupuesto_hijo}")
            return
        
        id_proyecto = id_presupuesto_hijo_doc.get("id_proyecto")
        
        if not id_proyecto:
            print(f"❌ ERROR: El presupuesto hijo destino {id_presupuesto_hijo} no tiene id_proyecto")
            return

        print(f"\n📋 Presupuestos a unificar: {presupuestos_a_unificar}")
        print(f"📋 Presupuesto hijo destino: {id_presupuesto_hijo}")
        print(f"📋 Proyecto: {id_proyecto}")
        
        # CARGAR UNIDADES EN MEMORIA (necesario para mapear unidad_id a nombre)
        print("\n📦 Cargando unidades del monolito en memoria...")
        mapa_unidades = cargar_unidades_monolito()
        print()

        # BORRAR títulos y partidas de TODOS los presupuestos hijos que se van a unificar
        ids_presupuestos_hijos_todos = list(mapa_presupuestos_hijos.values())
        titulos_borrados, partidas_borradas = borrar_titulos_partidas_presupuestos(ids_presupuestos_hijos_todos)
        
        # Inicializar sets para evitar duplicados (ahora vacíos porque se borró todo)
        ids_titulos_existentes = set()
        ids_partidas_existentes = set()
        ids_titulos_mongo_existentes = set()
        ids_partidas_mongo_existentes = set()

        # Abrir archivos JSON para escritura
        ruta_titulos = os.path.join(DIRECTORIO_JSON, "titulos_unificados.json")
        ruta_partidas = os.path.join(DIRECTORIO_JSON, "partidas_unificadas.json")

        with open(ruta_titulos, 'w', encoding='utf-8') as archivo_titulos, \
             open(ruta_partidas, 'w', encoding='utf-8') as archivo_partidas:

            # Ejecutar unificación y exportación de títulos/partidas
            estadisticas, titulos_count, partidas_count = unificar_presupuestos_y_exportar_json(
                presupuestos_a_unificar,
                id_presupuesto_hijo,
                id_proyecto,
                archivo_titulos,
                archivo_partidas,
                ids_titulos_existentes,
                ids_partidas_existentes,
                ids_titulos_mongo_existentes,
                ids_partidas_mongo_existentes,
                mapa_unidades  # Pasar mapa de unidades
            )

        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()

        # Reporte final
        print("\n" + "=" * 100)
        print("📊 REPORTE FINAL")
        print("=" * 100)
        print(f"Tiempo de procesamiento: {duracion:.2f} segundos")
        print(f"🗑️  Elementos borrados: {titulos_borrados} títulos, {partidas_borradas} partidas")
        print(f"Presupuestos procesados: {estadisticas['presupuestos_procesados']}")
        print(f"Elementos originales: {estadisticas['total_elementos_originales']}")
        print(f"Elementos finales: {estadisticas['elementos_finales']}")
        print(f"Títulos exportados: {titulos_count}")
        print(f"Partidas exportadas: {partidas_count}")
        print(f"Referencias cruzadas validas: {estadisticas['referencias_cruzadas_validas']}")
        print(f"Referencias cruzadas invalidas: {estadisticas['referencias_cruzadas_invalidas']}")
        print(f"Huerfanos detectados: {estadisticas['huerfanos_detectados']}")
        print(f"Titulos raiz creados: {estadisticas['titulos_raiz_creados']}")
        print(f"Jerarquia consecutiva: {'SI' if estadisticas['jerarquia_consecutiva'] else 'NO'}")

        print(f"\n📁 Archivos generados:")
        print(f"   - {ruta_titulos}")
        print(f"   - {ruta_partidas}")

        print(f"\n💡 Para importar, usa:")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=titulos --file=\"{ruta_titulos}\" --jsonArray --legacy")
        print(f"   mongoimport --uri=\"{MICROSERVICIO_URI}\" --collection=partidas --file=\"{ruta_partidas}\" --jsonArray --legacy")
        
        print(f"\n⚠️  IMPORTANTE: Después de importar títulos/partidas, ejecuta:")
        print(f"   python unificacion_apus_precios-tojson.py {' '.join(presupuestos_a_unificar)}")
        print(f"   Para unificar APUs y precios compartidos")

        print("\n" + "=" * 100)
        print("✅ UNIFICACIÓN Y EXPORTACIÓN COMPLETADA")
        print("=" * 100)

    except Exception as e:
        print(f"\n❌ ERROR CRITICO: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cliente_monolito.close()
        cliente_microservicio.close()
        print("\n✅ Conexiones cerradas")

# Ejecutar
if __name__ == "__main__":
    main()

