# ============================================
# SCRIPT DE PRUEBA: VISUALIZACIÓN DE ESTRUCTURA
# Lee títulos del monolito y muestra estructura jerárquica en ASCII
# NO GUARDA EN BD - Solo para verificar antes de migrar
# Usa la misma lógica que titulos-partidas-tojson.py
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
MICROSERVICIO_URI="mongodb://localhost:27017/mibasededatostest"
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
# Para probar con un solo presupuesto, especifica el ID:
# ID_PRESUPUESTO_PRUEBA = "PTO0000000108"
# Para procesar TODOS los presupuestos, deja vacío:
ID_PRESUPUESTO_PRUEBA = "PTO0000000108"  # Vacío = procesar todos

# ============================================
# CONEXIONES
# ============================================

print("🔌 Conectando a bases de datos...")
try:
    cliente_monolito = MongoClient(MONOLITO_URI, serverSelectionTimeoutMS=5000)
    db_monolito = cliente_monolito[MONOLITO_DB]
    
    cliente_microservicio = MongoClient(MICROSERVICIO_URI, serverSelectionTimeoutMS=5000)
    db_microservicio = cliente_microservicio[MICROSERVICIO_DB]
    
    cliente_monolito.admin.command('ping')
    cliente_microservicio.admin.command('ping')
    print("✅ Conexiones exitosas\n")
except Exception as e:
    print(f"❌ Error de conexión: {e}")
    sys.exit(1)

# ============================================
# FUNCIONES DE UTILIDAD
# ============================================

def obtener_primeras_palabras(texto: str, cantidad: int = 3) -> str:
    """Obtiene las primeras N palabras de un texto"""
    if not texto:
        return ""
    palabras = texto.split()[:cantidad]
    return " ".join(palabras)

def obtener_fecha_actual() -> str:
    """Retorna fecha actual en formato ISO"""
    return datetime.now().isoformat()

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
        return "TIT0000000001"

def cargar_detalle_partida_monolito() -> Dict[str, Dict]:
    """Carga todos los detalle_partida del monolito en memoria"""
    try:
        detalles = list(db_monolito["detalle_partida"].find({}))
        mapa = {}
        for detalle in detalles:
            id_titulo = detalle.get("id_titulo")
            if id_titulo:
                mapa[id_titulo] = detalle
        return mapa
    except Exception as e:
        print(f"⚠️ Error cargando detalle_partida: {e}")
        return {}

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

def crear_titulo_raiz_para_huerfanos_en_memoria(
    elementos_huerfanos: List[Dict], 
    id_presupuesto_hijo: str, 
    id_proyecto: str,
    orden_raiz: int,
    generar_id_unico: callable = None
) -> Tuple[Dict, Dict[str, str]]:
    """Crea título raíz 'REORDENAR' en memoria para agrupar elementos huérfanos o referencias rotas"""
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

def construir_arbol_para_visualizacion(elementos: List[Dict], arbol_interno: Dict) -> Dict:
    """Construye estructura de árbol para visualización desde elementos actualizados"""
    arbol_visual = {}
    raices = []
    
    # Crear mapa de elementos por id_titulo
    mapa_elementos = {e["id_titulo"]: e for e in elementos}
    
    # Inicializar árbol visual
    for elemento in elementos:
        arbol_visual[elemento["id_titulo"]] = {
            "elemento": elemento,
            "hijos": []
        }
    
    # Construir relaciones padre-hijo usando el árbol interno
    for id_elemento, nodo_interno in arbol_interno.items():
        if id_elemento in arbol_visual:
            hijos_internos = nodo_interno.get("hijos", [])
            # Ordenar hijos por orden_nuevo del elemento en el árbol interno
            hijos_ordenados = sorted(
                hijos_internos,
                key=lambda id_hijo: (
                    arbol_interno.get(id_hijo, {}).get("elemento", {}).get("orden_nuevo", 0)
                    if id_hijo in arbol_interno
                    else mapa_elementos.get(id_hijo, {}).get("orden_nuevo", 0)
                )
            )
            arbol_visual[id_elemento]["hijos"] = hijos_ordenados
    
    # Identificar raíces
    for elemento in elementos:
        if elemento.get("id_titulo_padre") is None:
            raices.append(elemento["id_titulo"])
    
    # Ordenar raíces por orden_nuevo
    raices.sort(key=lambda id_raiz: mapa_elementos.get(id_raiz, {}).get("orden_nuevo", 0))
    
    return {"arbol": arbol_visual, "raices": raices}

def generar_ascii_estructura(arbol_data: Dict, nivel_maximo: int = 10) -> str:
    """
    Genera representación ASCII de la estructura jerárquica
    Similar a como se verá en el editor del frontend
    """
    arbol = arbol_data["arbol"]
    raices = arbol_data["raices"]
    
    resultado = []
    resultado.append("=" * 100)
    resultado.append("ESTRUCTURA JERÁRQUICA (Como se verá en el Editor)")
    resultado.append("=" * 100)
    resultado.append("")
    resultado.append(f"{'Item':<15} {'Orden (nuevo)':<12} {'Tipo':<10} {'Descripción (primeras 3 palabras)':<50}")
    resultado.append("-" * 100)
    
    def imprimir_nodo(id_nodo: str, prefijo: str = "", es_ultimo: bool = True):
        """Imprime un nodo y recursivamente sus hijos"""
        if id_nodo not in arbol:
            return
        
        nodo = arbol[id_nodo]
        elemento = nodo["elemento"]
        
        # Obtener datos
        numero_item = elemento.get("numero_item", "")  # Item dinámico calculado
        orden_nuevo = elemento.get("orden_nuevo", elemento.get("orden", 0))
        tipo = elemento.get("tipo", "")
        descripcion = obtener_primeras_palabras(elemento.get("descripcion", ""), 3)
        
        # Construir línea con indentación
        simbolo = "└── " if es_ultimo else "├── "
        # Mostrar numero_item (dinámico) y orden_nuevo (por hermanos) - estos son los que se guardarán
        linea = f"{prefijo}{simbolo}{numero_item:<15} {str(orden_nuevo):<12} {tipo:<10} {descripcion:<50}"
        resultado.append(linea)
        
        # Procesar hijos (ya están ordenados)
        hijos = nodo["hijos"]
        if hijos:
            nuevo_prefijo = prefijo + ("    " if es_ultimo else "│   ")
            for i, id_hijo in enumerate(hijos):
                es_ultimo_hijo = (i == len(hijos) - 1)
                imprimir_nodo(id_hijo, nuevo_prefijo, es_ultimo_hijo)
    
    # Imprimir todas las raíces
    for i, id_raiz in enumerate(raices):
        es_ultimo = (i == len(raices) - 1)
        imprimir_nodo(id_raiz, "", es_ultimo)
    
    resultado.append("")
    resultado.append("=" * 100)
    
    return "\n".join(resultado)

# ============================================
# VERIFICAR INTEGRIDAD Y MAPA DE PRESUPUESTOS
# ============================================

def verificar_integridad_origen() -> Tuple[bool, List[str], Dict[str, str]]:
    """Verifica que no haya datos corruptos en origen y crea mapa de presupuestos hijo activo"""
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
        
    except Exception as e:
        errores.append(f"Error verificando integridad: {e}")
    
    if errores:
        return False, errores, {}
    else:
        return True, [], mapa_presupuestos_hijo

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
        
        return ordenes_maximos
    except Exception as e:
        print(f"⚠️ Error cargando órdenes máximos: {e}")
        return {}

# ============================================
# FUNCIÓN PRINCIPAL
# ============================================

def procesar_presupuesto(
    id_presupuesto: str, 
    id_presupuesto_hijo: str,
    titulos_presupuesto: List[Dict],
    orden_maximo_raiz: int,
    mapa_detalle_partida: Dict[str, Dict],
    mostrar_estructura: bool = False
) -> Tuple[Dict, Optional[Dict]]:
    """Procesa un presupuesto y retorna estadísticas y opcionalmente la estructura ASCII"""
    resultado = {
        "id_presupuesto": id_presupuesto,
        "total": 0,
        "titulos": 0,
        "partidas": 0,
        "con_padre": 0,
        "huerfanos": 0,
        "referencias_rotas": 0,
        "raices": 0,
        "titulo_raiz_creado": False,
        "error": None
    }
    
    estructura_ascii = None
    
    try:
        if not titulos_presupuesto:
            resultado["error"] = f"No hay títulos/partidas en el monolito"
            return resultado, estructura_ascii
        
        resultado["total"] = len(titulos_presupuesto)
        resultado["titulos"] = sum(1 for e in titulos_presupuesto if e.get("tipo") == "TITULO")
        resultado["partidas"] = sum(1 for e in titulos_presupuesto if e.get("tipo") == "PARTIDA")
        
        # Identificar huérfanos (usando la misma lógica que titulos-partidas-tojson.py)
        elementos_con_padre, elementos_huerfanos, ids_titulos_referenciados_inexistentes = identificar_huerfanos(
            titulos_presupuesto, mapa_detalle_partida
        )
        resultado["con_padre"] = len(elementos_con_padre)
        resultado["huerfanos"] = len(elementos_huerfanos)
        resultado["referencias_rotas"] = len(ids_titulos_referenciados_inexistentes)
        
        # Reordenar elementos con padre por hermanos
        elementos_con_padre_ordenados, arbol_con_padre = reordenar_por_hermanos(elementos_con_padre)
        
        # Preparar título raíz para huérfanos (si es necesario)
        mapa_huerfanos_a_raiz = {}
        titulo_raiz_huerfanos = None
        elementos_completos = elementos_con_padre_ordenados.copy()
        
        # Crear título raíz si hay huérfanos O si hay títulos referenciados inexistentes
        if elementos_huerfanos or ids_titulos_referenciados_inexistentes:
            orden_raiz = orden_maximo_raiz + 1
            
            # Obtener id_proyecto del presupuesto hijo
            presupuesto_hijo = db_microservicio["presupuestos"].find_one({
                "id_presupuesto": id_presupuesto_hijo
            }, {"id_proyecto": 1})
            id_proyecto = presupuesto_hijo.get("id_proyecto") if presupuesto_hijo else None
            
            elementos_para_raiz = elementos_huerfanos if elementos_huerfanos else []
            
            titulo_raiz_huerfanos, mapa_huerfanos_a_raiz = crear_titulo_raiz_para_huerfanos_en_memoria(
                elementos_para_raiz, id_presupuesto_hijo, id_proyecto or "", orden_raiz
            )
            
            resultado["titulo_raiz_creado"] = True
            
            # Mapear TODOS los títulos referenciados inexistentes al título raíz
            for id_titulo_inexistente in ids_titulos_referenciados_inexistentes:
                if id_titulo_inexistente not in mapa_huerfanos_a_raiz:
                    mapa_huerfanos_a_raiz[id_titulo_inexistente] = titulo_raiz_huerfanos["id_titulo"]
            
            # Asignar el título raíz como padre de todos los huérfanos (si los hay)
            for huerfano in elementos_huerfanos:
                huerfano["id_titulo_padre"] = titulo_raiz_huerfanos["id_titulo"]
            
            # Agregar el título raíz PRIMERO a elementos_completos
            elementos_completos.append(titulo_raiz_huerfanos)
            
            # Luego agregar los huérfanos (si los hay)
            for huerfano in elementos_huerfanos:
                elementos_completos.append(huerfano)
            
            # Reordenar todos los elementos (incluyendo el título raíz)
            elementos_completos, arbol_completo = reordenar_por_hermanos(elementos_completos)
        else:
            # Si no hay huérfanos ni referencias inexistentes, usar elementos ordenados directamente
            elementos_completos = elementos_con_padre_ordenados
            arbol_completo = arbol_con_padre
        
        # Construir estructura para visualización
        arbol_data = construir_arbol_para_visualizacion(elementos_completos, arbol_completo)
        resultado["raices"] = len(arbol_data['raices'])
        
        # Generar estructura ASCII si se solicita
        if mostrar_estructura:
            estructura_ascii = generar_ascii_estructura(arbol_data)
        
    except Exception as e:
        resultado["error"] = str(e)
        import traceback
        traceback.print_exc()
    
    return resultado, estructura_ascii

def main():
    print("\n" + "=" * 100)
    print("🧪 VERIFICACIÓN DE ESTRUCTURA JERÁRQUICA - TODOS LOS PRESUPUESTOS")
    print("=" * 100 + "\n")
    
    try:
        # 1. Verificar integridad y obtener mapa de presupuestos hijo
        es_valido, errores_origen, mapa_presupuestos_hijo = verificar_integridad_origen()
        if not es_valido:
            print("❌ ERROR: Datos origen tienen problemas. Abortando.")
            for error in errores_origen[:10]:
                print(f"   - {error}")
            return
        
        if not mapa_presupuestos_hijo:
            print("❌ ERROR: No se pudo crear mapa de presupuestos hijo activo. Abortando.")
            return
        
        # 2. Cargar datos necesarios en memoria
        print("📦 Cargando datos en memoria...")
        mapa_detalle_partida = cargar_detalle_partida_monolito()
        ordenes_maximos = cargar_ordenes_maximos_por_presupuesto()
        print("✅ Datos cargados\n")
        
        # 3. Obtener lista de presupuestos a procesar
        if ID_PRESUPUESTO_PRUEBA:
            if ID_PRESUPUESTO_PRUEBA not in mapa_presupuestos_hijo:
                print(f"❌ ERROR: Presupuesto {ID_PRESUPUESTO_PRUEBA} no encontrado")
                return
            ids_presupuestos = [ID_PRESUPUESTO_PRUEBA]
            print(f"🧪 MODO PRUEBA: Procesando solo presupuesto {ID_PRESUPUESTO_PRUEBA}\n")
            mostrar_estructura = True  # En modo prueba, mostrar estructura ASCII
        else:
            ids_presupuestos = list(mapa_presupuestos_hijo.keys())
            print(f"📋 Procesando TODOS los presupuestos: {len(ids_presupuestos)}\n")
            mostrar_estructura = False  # En modo producción, no mostrar estructura
        
        # 4. Procesar cada presupuesto
        total_presupuestos = 0
        total_titulos = 0
        total_partidas = 0
        total_huerfanos = 0
        total_referencias_rotas = 0
        presupuestos_con_errores = []
        presupuestos_con_huerfanos = []
        presupuestos_con_referencias_rotas = []
        
        for idx, id_presupuesto in enumerate(ids_presupuestos, 1):
            id_presupuesto_hijo = mapa_presupuestos_hijo.get(id_presupuesto)
            if not id_presupuesto_hijo:
                continue
            
            # Obtener títulos del monolito
            titulos_presupuesto = list(db_monolito["titulo"].find({
                "id_presupuesto": id_presupuesto
            }))
            
            if not titulos_presupuesto:
                continue
            
            orden_maximo_raiz = ordenes_maximos.get(id_presupuesto_hijo, 0)
            
            # Procesar presupuesto
            resultado, estructura_ascii = procesar_presupuesto(
                id_presupuesto, 
                id_presupuesto_hijo,
                titulos_presupuesto,
                orden_maximo_raiz,
                mapa_detalle_partida,
                mostrar_estructura
            )
            
            total_presupuestos += 1
            
            if resultado["error"]:
                print(f"❌ Presupuesto '{id_presupuesto}': {resultado['error']}")
                presupuestos_con_errores.append(id_presupuesto)
            else:
                # Log con información completa
                problemas = []
                if resultado["huerfanos"] > 0:
                    problemas.append(f"{resultado['huerfanos']} huérfanos")
                if resultado["referencias_rotas"] > 0:
                    problemas.append(f"{resultado['referencias_rotas']} referencias rotas")
                if resultado["titulo_raiz_creado"]:
                    problemas.append("título REORDENAR creado")
                
                if problemas:
                    print(f"⚠️  Presupuesto '{id_presupuesto}': {resultado['titulos']} títulos, {resultado['partidas']} partidas - {', '.join(problemas)}")
                    if resultado["huerfanos"] > 0:
                        presupuestos_con_huerfanos.append(id_presupuesto)
                    if resultado["referencias_rotas"] > 0:
                        presupuestos_con_referencias_rotas.append(id_presupuesto)
                else:
                    print(f"✅ Presupuesto '{id_presupuesto}': {resultado['titulos']} títulos, {resultado['partidas']} partidas, todo tiene padres y se considera en estructura")
                
                # Mostrar estructura ASCII si está disponible (solo en modo prueba)
                if estructura_ascii:
                    print("\n" + estructura_ascii + "\n")
                
                total_titulos += resultado["titulos"]
                total_partidas += resultado["partidas"]
                total_huerfanos += resultado["huerfanos"]
                total_referencias_rotas += resultado["referencias_rotas"]
        
        # 5. Resumen final
        print("\n" + "=" * 100)
        print("📊 RESUMEN FINAL")
        print("=" * 100)
        print(f"✅ Presupuestos procesados: {total_presupuestos}")
        print(f"📋 Total títulos: {total_titulos}")
        print(f"📋 Total partidas: {total_partidas}")
        print(f"⚠️  Total huérfanos encontrados: {total_huerfanos}")
        print(f"⚠️  Total referencias rotas: {total_referencias_rotas}")
        print(f"❌ Presupuestos con errores: {len(presupuestos_con_errores)}")
        print(f"⚠️  Presupuestos con huérfanos: {len(presupuestos_con_huerfanos)}")
        print(f"⚠️  Presupuestos con referencias rotas: {len(presupuestos_con_referencias_rotas)}")
        
        if presupuestos_con_errores:
            print(f"\n❌ Presupuestos con errores:")
            for pto in presupuestos_con_errores:
                print(f"   - {pto}")
        
        if presupuestos_con_huerfanos:
            print(f"\n⚠️  Presupuestos con huérfanos (se crearán títulos REORDENAR):")
            for pto in presupuestos_con_huerfanos:
                print(f"   - {pto}")
        
        if presupuestos_con_referencias_rotas:
            print(f"\n⚠️  Presupuestos con referencias rotas (se crearán títulos REORDENAR):")
            for pto in presupuestos_con_referencias_rotas:
                print(f"   - {pto}")
        
        print("\n✅ Verificación completada\n")
        
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cliente_monolito.close()
        cliente_microservicio.close()
        print("✅ Conexiones cerradas\n")

# Ejecutar
if __name__ == "__main__":
    main()

