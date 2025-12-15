# ============================================
# SCRIPT DE MIGRACIÓN: MONOLITO → MICROSERVICIO
# Fase 2: Títulos y Partidas
# Con separación de colecciones y manejo de huérfanos
# MANTENIENDO REFERENCIAS Y _id PARA ELEMENTOS CON PADRES VÁLIDOS
# APUNTANDO AL PRESUPUESTO HIJO ACTIVO (id_presupuesto_meta_vigente)
# ============================================

from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Set
from urllib.parse import urlparse
import sys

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

# ============================================
# CONFIGURACIÓN DE PRUEBA
# ============================================
# Para probar con un solo presupuesto, descomenta y especifica el ID:
# ID_PRESUPUESTO_PRUEBA = "PTO0000000123"  # Cambiar por el ID real
ID_PRESUPUESTO_PRUEBA =""

print(f"📊 Base de datos monolito: {MONOLITO_DB}")
print(f"📊 Base de datos microservicio: {MICROSERVICIO_DB}")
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

# Nota: El cálculo de numero_item dinámico está integrado en reordenar_por_hermanos()

# ============================================
# LIMPIAR COLECCIONES DE DESTINO
# ============================================

def limpiar_titulos_partidas() -> Tuple[int, int]:
    """Elimina todos los títulos y partidas de las colecciones destino"""
    print("=" * 60)
    print("🧹 LIMPIANDO COLECCIONES DE TÍTULOS Y PARTIDAS")
    print("=" * 60)
    
    try:
        titulos_coleccion = db_microservicio["titulos"]
        partidas_coleccion = db_microservicio["partidas"]
        
        # Limpiar títulos
        cantidad_titulos_antes = titulos_coleccion.count_documents({})
        if cantidad_titulos_antes > 0:
            resultado_titulos = titulos_coleccion.delete_many({})
            titulos_eliminados = resultado_titulos.deleted_count
            print(f"✅ Eliminados {titulos_eliminados} títulos")
        else:
            print("ℹ️  No hay títulos para eliminar")
        
        # Limpiar partidas
        cantidad_partidas_antes = partidas_coleccion.count_documents({})
        if cantidad_partidas_antes > 0:
            resultado_partidas = partidas_coleccion.delete_many({})
            partidas_eliminadas = resultado_partidas.deleted_count
            print(f"✅ Eliminadas {partidas_eliminadas} partidas")
        else:
            print("ℹ️  No hay partidas para eliminar")
        
        # Verificación
        titulos_final = titulos_coleccion.count_documents({})
        partidas_final = partidas_coleccion.count_documents({})
        
        if titulos_final == 0 and partidas_final == 0:
            print("✅ Colecciones vacías verificadas\n")
            return titulos_eliminados if 'titulos_eliminados' in locals() else 0, \
                   partidas_eliminadas if 'partidas_eliminadas' in locals() else 0
        else:
            raise Exception(f"ERROR: Colecciones no están vacías. Titulos: {titulos_final}, Partidas: {partidas_final}")
            
    except Exception as e:
        print(f"❌ Error limpiando colecciones: {e}")
        import traceback
        traceback.print_exc()
        raise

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
        
        if not mapa_presupuestos_hijo:
            errores.append("No se pudo crear mapa de presupuestos hijo activo")
        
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
        for error in errores:
            print(f"   - {error}")
        return False, errores, {}
    else:
        print("✅ Integridad verificada: Sin errores críticos\n")
        return True, [], mapa_presupuestos_hijo

# ============================================
# IDENTIFICAR ELEMENTOS HUÉRFANOS
# ============================================

def identificar_huerfanos(titulos_presupuesto: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """
    Identifica títulos y partidas huérfanos
    Retorna: (elementos_con_padre_valido, elementos_huerfanos)
    
    NOTA: Los elementos raíz (sin padre) NO son huérfanos, son legítimos.
    Solo son huérfanos los que tienen un padre que no existe.
    """
    # Crear mapa de TODOS los elementos existentes por ID (títulos Y partidas)
    # En el monolito, id_titulo_padre puede apuntar a cualquier elemento
    elementos_existentes = {t["id_titulo"]: t for t in titulos_presupuesto}
    
    elementos_con_padre = []
    elementos_huerfanos = []
    
    for elemento in titulos_presupuesto:
        id_titulo_padre = elemento.get("id_titulo_padre")
        
        # Es huérfano SOLO si:
        # - Tiene padre (id_titulo_padre NO es null)
        # - PERO el padre no existe en los elementos
        # Los elementos raíz (sin padre) NO son huérfanos
        es_huerfano = (
            id_titulo_padre is not None and 
            id_titulo_padre not in elementos_existentes
        )
        
        if es_huerfano:
            elementos_huerfanos.append(elemento)
        else:
            elementos_con_padre.append(elemento)
    
    return elementos_con_padre, elementos_huerfanos

# ============================================
# REORDENAR POR HERMANOS
# ============================================

def reordenar_por_hermanos(elementos: List[Dict]) -> Tuple[List[Dict], Dict]:
    """
    Reordena elementos asignando orden secuencial (1, 2, 3...) por grupo de hermanos
    y calcula numero_item dinámicamente.
    Retorna: (elementos_actualizados, arbol)
    """
    # Construir árbol jerárquico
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
        """Reordena los hijos de un elemento, asignando orden secuencial desde 1"""
        if id_elemento not in arbol:
            return
        
        hijos = arbol[id_elemento]["hijos"]
        if not hijos:
            return
        
        # Ordenar hijos por orden original del monolito
        hijos.sort(
            key=lambda id_hijo: arbol[id_hijo]["elemento"].get("orden", 0)
        )
        
        # Reasignar orden secuencial (1, 2, 3...) para los hermanos
        for i, id_hijo in enumerate(hijos):
            nuevo_orden = orden_inicial + i
            arbol[id_hijo]["elemento"]["orden_nuevo"] = nuevo_orden
            # Recursivamente reordenar los hijos de este hijo (empezando desde 1)
            reordenar_nodo(id_hijo, 1)
    
    # Ordenar raíces por orden original
    raices.sort(key=lambda id_raiz: arbol[id_raiz]["elemento"].get("orden", 0))
    
    # Reordenar todos los niveles (orden por hermanos, empezando desde 1)
    for i, id_raiz in enumerate(raices):
        arbol[id_raiz]["elemento"]["orden_nuevo"] = i + 1
        reordenar_nodo(id_raiz, 1)
    
    # Calcular numero_item dinámicamente para todos los elementos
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

# ============================================
# CREAR TÍTULOS RAÍZ PARA HUÉRFANOS
# ============================================

def crear_titulo_raiz_para_huerfanos_en_memoria(
    elementos_huerfanos: List[Dict], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    orden_raiz: int
) -> Tuple[Dict, Dict[str, str]]:
    """
    Crea título raíz en memoria para agrupar elementos huérfanos
    Retorna: (titulo_raiz_dict, mapa_huerfanos_a_raiz)
    """
    mapa_huerfanos_a_raiz = {}
    
    if not elementos_huerfanos:
        return {}, mapa_huerfanos_a_raiz
    
    
    # Crear un título raíz para todos los huérfanos
    id_titulo_raiz = generar_siguiente_id_titulo()
    
    # Calcular el parcial total de los huérfanos para el título raíz
    parcial_total_huerfanos = sum(h.get("parcial", 0) for h in elementos_huerfanos)
    
    # Crear descripción del título raíz con el item original del primer huérfano
    primer_huerfano = elementos_huerfanos[0]
    item_original = primer_huerfano.get('item', '')
    descripcion_original = primer_huerfano.get('descripcion', 'Sin descripción')
    descripcion_raiz = f"(item anterior {item_original}) - {descripcion_original}"
    
    # Para el título raíz, generamos un nuevo _id (es un título nuevo)
    titulo_raiz = {
        "_id": ObjectId(),  # Generar nuevo ObjectId para el título raíz
        "id_titulo": id_titulo_raiz,
        "id_presupuesto": id_presupuesto_hijo,
        "id_proyecto": id_proyecto,
        "id_titulo_padre": None,
        "nivel": 1,
        "numero_item": str(orden_raiz),  # Se recalculará después con reordenar_por_hermanos
        "descripcion": descripcion_raiz,
        "tipo": "TITULO",
        "orden": orden_raiz,  # Se recalculará después con reordenar_por_hermanos
        "total_parcial": parcial_total_huerfanos,
        "id_especialidad": primer_huerfano.get("id_especialidad"),
        "fecha_creacion": obtener_fecha_actual()
    }
    
    # Mapear todos los huérfanos a este título raíz
    for huerfano in elementos_huerfanos:
        mapa_huerfanos_a_raiz[huerfano["id_titulo"]] = id_titulo_raiz
    
    return titulo_raiz, mapa_huerfanos_a_raiz

# ============================================
# MIGRAR TÍTULOS
# ============================================

def preparar_titulos_para_migracion(
    elementos: List[Dict], 
    mapa_huerfanos_a_raiz: Dict[str, str], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    ids_existentes: Set[str],
    ids_mongo_existentes: Set
) -> List[Dict]:
    """
    Prepara títulos en memoria para migración masiva
    Retorna lista de documentos listos para insert_many
    """
    titulos_preparados = []
    
    for elemento in elementos:
        if elemento.get("tipo") != "TITULO":
            continue  # Solo títulos aquí
        
        # Verificar duplicado (por id_titulo o _id)
        id_titulo = elemento["id_titulo"]
        id_mongo = elemento.get("_id")
        
        if id_titulo in ids_existentes:
            print(f"⚠️  Título {id_titulo} ya existe (por id_titulo), omitiendo...")
            continue
        
        if id_mongo and id_mongo in ids_mongo_existentes:
            print(f"⚠️  Título {id_titulo} ya existe (por _id), omitiendo...")
            continue
        
        # Determinar el padre correcto
        id_titulo_padre_original = elemento.get("id_titulo_padre")
        
        # Si el padre era válido, mantenerlo; si no, usar el título raíz asignado
        id_titulo_padre_final = mapa_huerfanos_a_raiz.get(
            id_titulo_padre_original, 
            id_titulo_padre_original
        )
        
        # Si es huérfano, actualizar descripción con item original
        descripcion = elemento.get("descripcion", "")
        if id_titulo_padre_original in mapa_huerfanos_a_raiz:
            item_original = elemento.get("item", "")
            descripcion = f"(item anterior {item_original}) - {descripcion}"
        
        # Asegurar que siempre haya un _id (si no existe, generar uno)
        id_mongo_original = elemento.get("_id")
        if not id_mongo_original:
            id_mongo_original = ObjectId()
            print(f"⚠️  Título {id_titulo} no tiene _id, generando uno nuevo: {id_mongo_original}")
        
        # Asegurar que orden_nuevo y numero_item estén presentes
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
            "numero_item": numero_item,  # Usar numero_item calculado dinámicamente
            "descripcion": descripcion,
            "tipo": elemento.get("tipo", "TITULO"),
            "orden": orden_nuevo,  # Usar orden_nuevo (por hermanos)
            "total_parcial": elemento.get("parcial", elemento.get("total_parcial", 0)),  # COPIAR PARCIAL EXISTENTE
            "id_especialidad": elemento.get("id_especialidad"),
            "fecha_creacion": elemento.get("fecha_creacion", obtener_fecha_actual())
        }
        
        titulos_preparados.append(titulo_destino)
        ids_existentes.add(id_titulo)
        if id_mongo:
            ids_mongo_existentes.add(id_mongo)
    
    return titulos_preparados

# ============================================
# MIGRAR PARTIDAS
# ============================================

def preparar_partidas_para_migracion(
    elementos: List[Dict], 
    mapa_huerfanos_a_raiz: Dict[str, str], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    ids_partidas_existentes: Set[str],
    ids_mongo_existentes: Set
) -> List[Dict]:
    """
    Prepara partidas en memoria para migración masiva
    MANTIENE el id_titulo original del monolito como id_partida (para rastrear datos antiguos)
    Retorna: lista_partidas_preparadas
    """
    partidas_preparadas = []
    
    for elemento in elementos:
        if elemento.get("tipo") != "PARTIDA":
            continue  # Solo partidas aquí
        
        # MANTENER el id_titulo original del monolito como id_partida
        id_partida = elemento["id_titulo"]
        id_mongo = elemento.get("_id")
        
        # Verificar duplicado (por id_partida o _id)
        if id_partida in ids_partidas_existentes:
            print(f"⚠️  Partida {id_partida} ya existe (por id_partida), omitiendo...")
            continue
        
        if id_mongo and id_mongo in ids_mongo_existentes:
            print(f"⚠️  Partida {id_partida} ya existe (por _id), omitiendo...")
            continue
        
        # Obtener detalle de partida del monolito
        detalle_partida = db_monolito["detalle_partida"].find_one({
            "id_titulo": elemento["id_titulo"]
        })
        
        # Determinar el título padre correcto
        id_titulo_padre_original = elemento.get("id_titulo_padre")
        id_titulo_padre_final = mapa_huerfanos_a_raiz.get(
            id_titulo_padre_original, 
            id_titulo_padre_original
        )
        
        # Si es huérfano, actualizar descripción con item original
        descripcion = elemento.get("descripcion", "")
        if id_titulo_padre_original in mapa_huerfanos_a_raiz:
            item_original = elemento.get("item", "")
            descripcion = f"(item anterior {item_original}) - {descripcion}"
        
        # Asegurar que siempre haya un _id (si no existe, generar uno)
        id_mongo_original_partida = elemento.get("_id")
        if not id_mongo_original_partida:
            id_mongo_original_partida = ObjectId()
            print(f"⚠️  Partida {id_partida} no tiene _id, generando uno nuevo: {id_mongo_original_partida}")
        
        partida_destino = {
            "_id": id_mongo_original_partida,  # MANTENER _id ORIGINAL DEL MONOLITO (o generar si no existe)
            "id_partida": id_partida,  # MANTENER id_titulo ORIGINAL DEL MONOLITO COMO id_partida
            "id_presupuesto": id_presupuesto_hijo,
            "id_proyecto": id_proyecto,
            "id_titulo": id_titulo_padre_final,  # Referencia al título padre
            "id_partida_padre": None,  # No hay subpartidas en monolito
            "nivel_partida": elemento.get("nivel", 1),
            "numero_item": elemento.get("numero_item", str(elemento.get("orden_nuevo", 1))),  # Usar numero_item calculado dinámicamente
            "descripcion": descripcion,
            "unidad_medida": detalle_partida.get("unidad_id", "UND") if detalle_partida else "UND",
            "metrado": detalle_partida.get("metrado", 0) if detalle_partida else 0,
            "precio_unitario": detalle_partida.get("precio", 0) if detalle_partida else 0,
            "parcial_partida": elemento.get("parcial", 0),  # COPIAR PARCIAL EXISTENTE
            "orden": elemento.get("orden_nuevo", elemento.get("orden", 1)),  # Usar orden_nuevo (por hermanos)
            "estado": "Activa"
        }
        
        partidas_preparadas.append(partida_destino)
        ids_partidas_existentes.add(id_partida)
        if id_mongo:
            ids_mongo_existentes.add(id_mongo)
    
    return partidas_preparadas

# ============================================
# MIGRACIÓN PRINCIPAL POR PRESUPUESTO
# ============================================

def migrar_presupuesto(id_presupuesto: str, mapa_presupuestos_hijo: Dict[str, str], ids_titulos_existentes: Set[str], ids_partidas_existentes: Set[str], ids_titulos_mongo_existentes: Set, ids_partidas_mongo_existentes: Set) -> Tuple[int, int, int, List[str], Set[str], Set[str], Set, Set]:
    """
    Migra títulos y partidas de un presupuesto específico APUNTANDO AL HIJO ACTIVO
    Procesa TODO en memoria antes de guardar
    MANTIENE _id, id_titulo e id_partida originales del monolito
    Retorna: (titulos_migrados, partidas_migradas, titulos_raiz_creados, errores, ids_titulos_existentes_actualizado, ids_partidas_existentes_actualizado, ids_titulos_mongo_existentes_actualizado, ids_partidas_mongo_existentes_actualizado)
    """
    print(f"=" * 60)
    print(f"📦 MIGRANDO PRESUPUESTO: {id_presupuesto}")
    print(f"=" * 60)
    
    errores = []
    titulos_migrados = 0
    partidas_migradas = 0
    titulos_raiz_creados = 0
    
    try:
        # 1. Obtener ID del presupuesto hijo activo
        id_presupuesto_hijo = mapa_presupuestos_hijo.get(id_presupuesto)
        if not id_presupuesto_hijo:
            raise Exception(f"No se encontró presupuesto hijo activo para {id_presupuesto}")
        
        # 1.1. Obtener id_proyecto del presupuesto hijo activo (ya migrado)
        presupuesto_hijo = db_microservicio["presupuestos"].find_one({
            "id_presupuesto": id_presupuesto_hijo
        }, {"id_proyecto": 1})
        
        if not presupuesto_hijo or not presupuesto_hijo.get("id_proyecto"):
            raise Exception(f"No se encontró id_proyecto en el presupuesto hijo activo {id_presupuesto_hijo}")
        
        id_proyecto = presupuesto_hijo["id_proyecto"]
        
        # 1.2. Obtener último orden de títulos raíz para este presupuesto (evitar colisiones)
        titulos_raiz_existentes = list(db_microservicio["titulos"].find({
            "id_presupuesto": id_presupuesto_hijo,
            "id_titulo_padre": None
        }, {"orden": 1}).sort("orden", -1).limit(1))
        orden_maximo_raiz = titulos_raiz_existentes[0]["orden"] if titulos_raiz_existentes else 0
        
        # 2. Obtener todos los títulos/partidas del presupuesto
        titulos_presupuesto = list(db_monolito["titulo"].find({
            "id_presupuesto": id_presupuesto
        }))
        
        if not titulos_presupuesto:
            print(f"⚠️ No hay títulos/partidas para migrar en presupuesto {id_presupuesto}")
            return 0, 0, 0, [], ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes
        
        # 3. Identificar elementos con padre válido vs huérfanos
        elementos_con_padre, elementos_huerfanos = identificar_huerfanos(titulos_presupuesto)
        
        if elementos_huerfanos:
            print(f"⚠️  {len(elementos_huerfanos)} huérfanos encontrados, se crearán títulos raíz")
        
        # 4. Reordenar elementos con padre por hermanos (en memoria)
        elementos_con_padre_ordenados, arbol_con_padre = reordenar_por_hermanos(elementos_con_padre)
        
        # 5. Preparar título raíz para huérfanos (en memoria)
        mapa_huerfanos_a_raiz = {}
        titulo_raiz_huerfanos = None
        elementos_completos = elementos_con_padre_ordenados.copy()
        
        if elementos_huerfanos:
            # Crear título raíz en memoria PRIMERO
            orden_raiz = orden_maximo_raiz + 1
            titulo_raiz_huerfanos, mapa_huerfanos_a_raiz = crear_titulo_raiz_para_huerfanos_en_memoria(
                elementos_huerfanos, id_presupuesto_hijo, id_proyecto, orden_raiz
            )
            
            print(f"✅ Título raíz creado: {titulo_raiz_huerfanos['id_titulo']} - {titulo_raiz_huerfanos['descripcion']}")
            
            # Asignar el título raíz como padre de todos los huérfanos
            for huerfano in elementos_huerfanos:
                huerfano["id_titulo_padre"] = titulo_raiz_huerfanos["id_titulo"]
            
            # Agregar el título raíz PRIMERO a elementos_completos para que sea procesado correctamente
            elementos_completos.append(titulo_raiz_huerfanos)
            
            # Luego agregar los huérfanos
            for huerfano in elementos_huerfanos:
                elementos_completos.append(huerfano)
            
            titulos_raiz_creados = 1
            
            # Reordenar TODO junto (incluyendo título raíz y huérfanos)
            elementos_completos, arbol_completo = reordenar_por_hermanos(elementos_completos)
            
            # Verificar que el título raíz tiene orden_nuevo después de reordenar
            for elem in elementos_completos:
                if elem.get("id_titulo") == titulo_raiz_huerfanos["id_titulo"]:
                    print(f"✅ Título raíz después de reordenar - orden_nuevo: {elem.get('orden_nuevo')}, numero_item: {elem.get('numero_item')}")
                    break
        else:
            elementos_completos = elementos_con_padre_ordenados
        
        # 6. Preparar todos los títulos en memoria
        titulos_preparados = preparar_titulos_para_migracion(
            elementos_completos, mapa_huerfanos_a_raiz, id_presupuesto_hijo, id_proyecto, ids_titulos_existentes, ids_titulos_mongo_existentes
        )
        
        # 7. Preparar todas las partidas en memoria
        partidas_preparadas = preparar_partidas_para_migracion(
            elementos_completos, mapa_huerfanos_a_raiz, id_presupuesto_hijo, id_proyecto, ids_partidas_existentes, ids_partidas_mongo_existentes
        )
        
        # 8. Insertar TODO de una vez (bulk insert)
        if titulos_preparados:
            resultado_titulos = db_microservicio["titulos"].insert_many(titulos_preparados, ordered=False)
            titulos_migrados = len(resultado_titulos.inserted_ids)
        
        if partidas_preparadas:
            resultado_partidas = db_microservicio["partidas"].insert_many(partidas_preparadas, ordered=False)
            partidas_migradas = len(resultado_partidas.inserted_ids)
        
        print(f"✅ {titulos_migrados} títulos, {partidas_migradas} partidas migradas")
        
    except Exception as e:
        error_msg = f"Error migrando presupuesto {id_presupuesto}: {e}"
        print(f"❌ {error_msg}")
        errores.append(error_msg)
        import traceback
        traceback.print_exc()
    
    return titulos_migrados, partidas_migradas, titulos_raiz_creados, errores, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes

# ============================================
# VERIFICACIÓN FINAL
# ============================================

def verificar_migracion(id_presupuesto: str, id_presupuesto_hijo: str) -> bool:
    """Verifica que la migración fue correcta comparando origen con destino"""
    try:
        # Contar elementos en origen (monolito)
        origen_count = db_monolito["titulo"].count_documents({"id_presupuesto": id_presupuesto})
        
        # Contar elementos en destino (microservicio)
        titulos_count = db_microservicio["titulos"].count_documents({"id_presupuesto": id_presupuesto_hijo})
        partidas_count = db_microservicio["partidas"].count_documents({"id_presupuesto": id_presupuesto_hijo})
        destino_count = titulos_count + partidas_count
        
        return origen_count == destino_count
            
    except Exception as e:
        print(f"❌ Error en verificación: {e}")
        return False

# ============================================
# EJECUCIÓN PRINCIPAL
# ============================================

def main():
    print("\n" + "=" * 60)
    print("🚀 INICIANDO MIGRACIÓN DE TÍTULOS Y PARTIDAS")
    print("=" * 60 + "\n")
    
    inicio = datetime.now()
    errores_totales = []
    
    try:
        # 1. Verificar integridad de datos origen y obtener mapa de presupuestos hijo
        es_valido, errores_origen, mapa_presupuestos_hijo = verificar_integridad_origen()
        if not es_valido:
            print("❌ ERROR: Datos origen tienen problemas. Abortando migración.")
            errores_totales.extend(errores_origen)
            return
        
        if not mapa_presupuestos_hijo:
            print("❌ ERROR: No se pudo crear mapa de presupuestos hijo activo. Abortando migración.")
            return
        
        
        # 2. Limpiar colecciones destino
        print("⚠️  IMPORTANTE: Limpiando colecciones de títulos y partidas...")
        titulos_eliminados, partidas_eliminadas = limpiar_titulos_partidas()
        
        # 3. Obtener lista de presupuestos padre a migrar (solo los que tienen hijo activo)
        # MODO PRUEBA: Si ID_PRESUPUESTO_PRUEBA está definido, solo procesar ese
        if ID_PRESUPUESTO_PRUEBA:
            if ID_PRESUPUESTO_PRUEBA not in mapa_presupuestos_hijo:
                print(f"❌ ERROR: Presupuesto {ID_PRESUPUESTO_PRUEBA} no encontrado en el mapa de presupuestos hijo")
                print(f"   Presupuestos disponibles: {list(mapa_presupuestos_hijo.keys())[:10]}...")
                return
            ids_presupuestos = [ID_PRESUPUESTO_PRUEBA]
            print(f"🧪 MODO PRUEBA: Procesando solo presupuesto {ID_PRESUPUESTO_PRUEBA}")
        else:
            ids_presupuestos = list(mapa_presupuestos_hijo.keys())
        
        print(f"📋 Presupuestos a procesar: {len(ids_presupuestos)}")
        
        # 4. Inicializar sets para evitar duplicados
        # Obtener IDs de títulos existentes para evitar duplicados (por id_titulo y _id)
        ids_titulos_existentes = set()
        ids_titulos_mongo_existentes = set()
        titulos_existentes = db_microservicio["titulos"].find({}, {"id_titulo": 1, "_id": 1})
        for titulo in titulos_existentes:
            ids_titulos_existentes.add(titulo["id_titulo"])
            if "_id" in titulo:
                ids_titulos_mongo_existentes.add(titulo["_id"])
        
        # Obtener IDs de partidas existentes para evitar duplicados (por id_partida y _id)
        ids_partidas_existentes = set()
        ids_partidas_mongo_existentes = set()
        partidas_existentes = db_microservicio["partidas"].find({}, {"id_partida": 1, "_id": 1})
        for partida in partidas_existentes:
            ids_partidas_existentes.add(partida["id_partida"])
            if "_id" in partida:
                ids_partidas_mongo_existentes.add(partida["_id"])
        
        
        # 5. Migrar cada presupuesto
        total_titulos = 0
        total_partidas = 0
        total_titulos_raiz = 0
        
        for id_presupuesto in ids_presupuestos:
            id_presupuesto_hijo = mapa_presupuestos_hijo[id_presupuesto]
            titulos, partidas, titulos_raiz, errores, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes = migrar_presupuesto(
                id_presupuesto, mapa_presupuestos_hijo, ids_titulos_existentes, ids_partidas_existentes, ids_titulos_mongo_existentes, ids_partidas_mongo_existentes
            )
            total_titulos += titulos
            total_partidas += partidas
            total_titulos_raiz += titulos_raiz
            errores_totales.extend(errores)
            
            # Verificación silenciosa (solo reporta en resumen final)
        
        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()
        
        # Reporte final
        print("=" * 60)
        print("📊 REPORTE FINAL DE MIGRACIÓN")
        print("=" * 60)
        print(f"✅ Títulos migrados: {total_titulos}")
        print(f"✅ Partidas migradas: {total_partidas}")
        print(f"🏠 Títulos raíz creados: {total_titulos_raiz}")
        print(f"❌ Errores totales: {len(errores_totales)}")
        print(f"⏱️  Tiempo total: {duracion:.2f} segundos")
        
        if errores_totales:
            print(f"\n⚠️  DETALLES DE ERRORES ({len(errores_totales)}):")
            for i, error in enumerate(errores_totales[:20], 1):
                print(f"   {i}. {error}")
            if len(errores_totales) > 20:
                print(f"   ... y {len(errores_totales) - 20} más")
        
        if len(errores_totales) == 0:
            print("\n✅ MIGRACIÓN DE TÍTULOS Y PARTIDAS COMPLETADA SIN ERRORES")
        else:
            print("\n⚠️  MIGRACIÓN COMPLETADA CON ADVERTENCIAS")
        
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
