# ============================================
# SCRIPT DE PRUEBA: VISUALIZACIÓN DE ESTRUCTURA CON APUs Y PRECIOS
# Lee títulos, partidas, APUs y precios del MONOLITO y muestra estructura jerárquica en ASCII
# Recrea la estructura completa como se verá en el editor
# NO GUARDA EN BD - Solo para verificar antes de migrar
# ============================================

from pymongo import MongoClient
from bson import ObjectId
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse
import sys

# ============================================
# CONFIGURACIÓN
# ============================================

MONOLITO_URI = "mongodb+srv://rramos:i6ayjanM0U7KyGwa@cluster0.xinqt.mongodb.net/inacons2?retryWrites=true&w=majority"
MICROSERVICIO_URI = "mongodb://localhost:27017/mibasededatostest"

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
# Para probar con un solo presupuesto, especifica el ID del PADRE:
# ID_PRESUPUESTO_PRUEBA = "PTO0000000108"  # ID del PADRE
# Para procesar TODOS los presupuestos, deja vacío:
ID_PRESUPUESTO_PRUEBA = "PTO0000000110"  # ID del PADRE - se buscará el HIJO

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

def obtener_primeras_palabras(texto: str, cantidad: int = 4) -> str:
    """Obtiene las primeras N palabras de un texto"""
    if not texto:
        return ""
    palabras = texto.split()[:cantidad]
    return " ".join(palabras)

def formatear_numero(numero: float, decimales: int = 2) -> str:
    """Formatea un número con decimales"""
    if numero is None:
        return "0.00"
    return f"{numero:.{decimales}f}"

def formatear_precio(precio: float) -> str:
    """Formatea un precio con símbolo de moneda"""
    if precio is None or precio == 0:
        return "S/ 0.00"
    return f"S/ {precio:.2f}"

def round_to_two(num: float) -> float:
    """Redondea a 2 decimales"""
    return round(num * 100) / 100

# ============================================
# FUNCIONES DE CARGA DE DATOS DEL MONOLITO
# ============================================

def obtener_mapa_presupuestos_hijo() -> Dict[str, str]:
    """Obtiene el mapa presupuesto_padre -> presupuesto_hijo (activo)"""
    mapa = {}
    try:
        # Buscar presupuestos hijos: tienen id_presupuesto_base definido
        # No usamos es_activo porque en la migración se crean con es_activo: False
        presupuestos = db_microservicio["presupuestos"].find({
            "id_presupuesto_base": {"$exists": True, "$ne": None}
        }, {"id_presupuesto": 1, "id_presupuesto_base": 1})
        
        for presupuesto in presupuestos:
            id_presupuesto_hijo = presupuesto.get("id_presupuesto")
            id_presupuesto_padre = presupuesto.get("id_presupuesto_base")
            if id_presupuesto_hijo and id_presupuesto_padre:
                # Si hay múltiples hijos, tomar el más reciente (mayor id_presupuesto)
                # O simplemente el último encontrado
                if id_presupuesto_padre not in mapa:
                    mapa[id_presupuesto_padre] = id_presupuesto_hijo
                else:
                    # Si ya existe, comparar IDs para tomar el más reciente
                    id_actual = mapa[id_presupuesto_padre]
                    # Comparar numéricamente si es posible
                    try:
                        num_actual = int(id_actual.replace("PTO", ""))
                        num_nuevo = int(id_presupuesto_hijo.replace("PTO", ""))
                        if num_nuevo > num_actual:
                            mapa[id_presupuesto_padre] = id_presupuesto_hijo
                    except:
                        # Si no se puede comparar, mantener el primero
                        pass
        
        print(f"✅ Mapa presupuestos padre->hijo: {len(mapa)} presupuestos")
    except Exception as e:
        print(f"⚠️ Error obteniendo mapa presupuestos: {e}")
        import traceback
        traceback.print_exc()
    return mapa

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
    """Carga todos los tipos de costo recurso del monolito"""
    mapa_tipos = {}
    mapa_tipos_info = {}
    try:
        tipos = db_monolito["tipo_costo_recurso"].find({})
        for tipo in tipos:
            tipo_id = str(tipo.get("_id"))
            codigo = tipo.get("codigo", "").upper()
            nombre = tipo.get("nombre", "")
            
            # Mapear código a tipo_recurso
            tipo_recurso = "MATERIAL"
            if codigo in ["MO", "MANO_OBRA"]:
                tipo_recurso = "MANO_OBRA"
            elif codigo in ["EQ", "EQUIPO"]:
                tipo_recurso = "EQUIPO"
            elif codigo in ["SC", "SUBCONTRATO"]:
                tipo_recurso = "SUBCONTRATO"
            
            mapa_tipos[tipo_id] = tipo_recurso
            mapa_tipos_info[tipo_id] = {
                "codigo": codigo,
                "nombre": nombre,
                "tipo_recurso": tipo_recurso
            }
        print(f"✅ Cargados {len(mapa_tipos)} tipos de costo recurso")
    except Exception as e:
        print(f"⚠️ Error cargando tipos: {e}")
    return mapa_tipos, mapa_tipos_info

def cargar_recursos_monolito(mapa_tipos: Dict[str, str]) -> Tuple[Dict[str, Dict], Dict[str, str]]:
    """Carga todos los recursos del monolito"""
    mapa_recursos = {}
    mapa_id_a_recurso_id = {}
    try:
        recursos = db_monolito["recursos"].find({})
        for recurso in recursos:
            recurso_id = recurso.get("recurso_id")
            _id = recurso.get("_id")
            
            if recurso_id:
                tipo_costo_recurso_id = str(recurso.get("tipo_costo_recurso_id", ""))
                tipo_recurso = mapa_tipos.get(tipo_costo_recurso_id, "MATERIAL")
                
                mapa_recursos[recurso_id] = {
                    "codigo": recurso.get("codigo", ""),
                    "descripcion": recurso.get("descripcion", ""),
                    "tipo": tipo_recurso,
                    "tipo_costo_recurso_id": tipo_costo_recurso_id,
                    "unidad_id": recurso.get("unidad_id"),
                    "desperdicio": recurso.get("desperdicio", 0)
                }
            
            if _id:
                mapa_id_a_recurso_id[str(_id)] = recurso_id
        print(f"✅ Cargados {len(mapa_recursos)} recursos del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando recursos: {e}")
    return mapa_recursos, mapa_id_a_recurso_id

def cargar_recurso_composicion_apu_monolito() -> Dict[str, Dict]:
    """Carga todos los recurso_composicion_apu del monolito"""
    mapa = {}
    try:
        recursos_comp = db_monolito["recurso_composicion_apu"].find({})
        for recurso_comp in recursos_comp:
            # IMPORTANTE: Usar id_rec_comp_apu como clave (igual que el migrador real)
            # NO usar _id porque los precios del monolito usan id_rec_comp_apu
            id_rec_comp_apu = recurso_comp.get("id_rec_comp_apu")
            if id_rec_comp_apu:
                # Normalizar a string (puede ser ObjectId o string)
                from bson import ObjectId
                if isinstance(id_rec_comp_apu, ObjectId):
                    id_rec_comp_apu_str = str(id_rec_comp_apu)
                else:
                    id_rec_comp_apu_str = str(id_rec_comp_apu)
                mapa[id_rec_comp_apu_str] = recurso_comp
        print(f"✅ Cargados {len(mapa)} recurso_composicion_apu del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando recurso_composicion_apu: {e}")
    return mapa

def cargar_detalle_partida_monolito() -> Dict[str, Dict]:
    """Carga todos los detalle_partida del monolito"""
    mapa = {}
    try:
        detalles = db_monolito["detalle_partida"].find({})
        for detalle in detalles:
            id_titulo = detalle.get("id_titulo")
            if id_titulo:
                mapa[id_titulo] = detalle
        print(f"✅ Cargados {len(mapa)} detalle_partida del monolito")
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
            id_rec_comp_apu_raw = precio.get("id_rec_comp_apu")
            if id_proyecto and id_rec_comp_apu_raw:
                # Normalizar id_rec_comp_apu a string (puede ser ObjectId o string)
                from bson import ObjectId
                if isinstance(id_rec_comp_apu_raw, ObjectId):
                    id_rec_comp_apu = str(id_rec_comp_apu_raw)
                else:
                    id_rec_comp_apu = str(id_rec_comp_apu_raw)
                
                if id_proyecto not in mapa:
                    mapa[id_proyecto] = {}
                mapa[id_proyecto][id_rec_comp_apu] = precio
        print(f"✅ Cargados precios para {len(mapa)} proyectos del monolito")
    except Exception as e:
        print(f"⚠️ Error cargando precios: {e}")
    return mapa

def cargar_titulos_monolito(id_presupuesto: str) -> List[Dict]:
    """Carga todos los títulos de un presupuesto del monolito"""
    try:
        titulos = list(db_monolito["titulo"].find({
            "id_presupuesto": id_presupuesto
        }))
        return titulos
    except Exception as e:
        print(f"⚠️ Error cargando títulos: {e}")
        return []

def cargar_partidas_monolito(id_presupuesto: str) -> List[Dict]:
    """Carga todas las partidas (detalle_partida) de un presupuesto del monolito"""
    try:
        # En el monolito, las partidas están en detalle_partida con id_titulo
        # Primero obtener todos los títulos del presupuesto
        titulos = cargar_titulos_monolito(id_presupuesto)
        ids_titulos = [t.get("id_titulo") for t in titulos if t.get("id_titulo")]
        
        if not ids_titulos:
            return []
        
        # Obtener detalle_partida para estos títulos
        partidas = list(db_monolito["detalle_partida"].find({
            "id_titulo": {"$in": ids_titulos}
        }))
        return partidas
    except Exception as e:
        print(f"⚠️ Error cargando partidas: {e}")
        return []

def cargar_composiciones_apu_monolito(ids_partidas: List[str]) -> Dict[str, List[Dict]]:
    """Carga todas las composiciones_apu del monolito agrupadas por id_titulo (partida)"""
    mapa = {}
    try:
        if not ids_partidas:
            return mapa
        
        composiciones = list(db_monolito["composicion_apu"].find({
            "id_titulo": {"$in": ids_partidas}
        }))
        
        for composicion in composiciones:
            id_titulo = composicion.get("id_titulo")
            if id_titulo:
                if id_titulo not in mapa:
                    mapa[id_titulo] = []
                mapa[id_titulo].append(composicion)
        
        print(f"✅ Cargadas {len(composiciones)} composiciones APU para {len(mapa)} partidas")
    except Exception as e:
        print(f"⚠️ Error cargando composiciones APU: {e}")
    return mapa

def obtener_id_proyecto_desde_presupuesto(id_presupuesto_hijo: str) -> Optional[str]:
    """Obtiene el id_proyecto desde el presupuesto hijo en microservicio"""
    try:
        print(f"🔍 DEBUG: Buscando id_proyecto para presupuesto_hijo={id_presupuesto_hijo}")
        presupuesto = db_microservicio["presupuestos"].find_one(
            {"id_presupuesto": id_presupuesto_hijo},
            {"id_proyecto": 1}
        )
        if presupuesto:
            id_proyecto = presupuesto.get("id_proyecto")
            print(f"   ✅ id_proyecto encontrado: {id_proyecto}")
            return id_proyecto
        else:
            print(f"   ⚠️ No se encontró presupuesto con id_presupuesto={id_presupuesto_hijo}")
    except Exception as e:
        print(f"⚠️ Error obteniendo proyecto: {e}")
        import traceback
        traceback.print_exc()
    return None

# ============================================
# FUNCIONES DE CÁLCULO (REPLICAN LÓGICA DEL EDITOR)
# ============================================

def calcular_precio_recurso(
    recurso: Dict,
    precios_compartidos: Dict[str, float],
    rendimiento: float,
    jornada: float,
    precio_monolito: Optional[float] = None,
    debug: bool = False
) -> float:
    """
    Calcula el precio de un recurso usando la misma lógica de prioridades que el editor
    PRIORIDAD 1: precio_override (si tiene_precio_override = true)
    PRIORIDAD 2: precio compartido (si tiene id_precio_recurso o id_rec_comp_apu)
    PRIORIDAD 3: precio del monolito
    PRIORIDAD 4: calcular desde parcial guardado
    """
    # PRIORIDAD 1: Si tiene precio override, usarlo directamente
    if recurso.get("tiene_precio_override") and recurso.get("precio_override") is not None:
        if debug:
            print(f"      💰 Precio desde OVERRIDE: {recurso.get('precio_override', 0)}")
        return recurso.get("precio_override", 0)
    
    # PRIORIDAD 2: Si no tiene override, usar precio compartido
    # Primero intentar con id_precio_recurso (microservicio)
    id_precio_recurso = recurso.get("id_precio_recurso")
    if id_precio_recurso:
        if id_precio_recurso in precios_compartidos:
            precio_encontrado = precios_compartidos[id_precio_recurso]
            if debug:
                print(f"      💰 Precio desde id_precio_recurso={id_precio_recurso}: {precio_encontrado}")
            return precio_encontrado
        elif debug:
            print(f"      ⚠️ id_precio_recurso={id_precio_recurso} NO encontrado en precios_compartidos (tiene {len(precios_compartidos)} precios)")
    
    # Si no tiene id_precio_recurso, intentar con id_rec_comp_apu (monolito)
    id_rec_comp_apu = recurso.get("id_rec_comp_apu")
    if id_rec_comp_apu:
        # Intentar con la clave directa
        if id_rec_comp_apu in precios_compartidos:
            precio_encontrado = precios_compartidos[id_rec_comp_apu]
            if debug:
                print(f"      💰 Precio desde id_rec_comp_apu={id_rec_comp_apu}: {precio_encontrado}")
            return precio_encontrado
        # Intentar con la clave simulada PRP_
        clave_simulada = f"PRP_{id_rec_comp_apu}"
        if clave_simulada in precios_compartidos:
            precio_encontrado = precios_compartidos[clave_simulada]
            if debug:
                print(f"      💰 Precio desde clave_simulada={clave_simulada}: {precio_encontrado}")
            return precio_encontrado
        elif debug:
            print(f"      ⚠️ id_rec_comp_apu={id_rec_comp_apu} NO encontrado en precios_compartidos")
    
    # PRIORIDAD 3: Usar precio del monolito si está disponible
    if precio_monolito is not None and precio_monolito > 0:
        if debug:
            print(f"      💰 Precio desde precio_monolito: {precio_monolito}")
        return precio_monolito
    
    # PRIORIDAD 4: Si no hay precio compartido, intentar calcular desde parcial guardado
    parcial = recurso.get("parcial")
    if parcial is not None and parcial > 0:
        tipo_recurso = recurso.get("tipo_recurso", "MATERIAL")
        cantidad = recurso.get("cantidad", 0)
        desperdicio = recurso.get("desperdicio_porcentaje", 0)
        cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
        unidad_medida = recurso.get("unidad_medida", "").lower()
        
        # Para MANO_OBRA, solo usar fórmula con cuadrilla si la unidad es "hh"
        if tipo_recurso == "MANO_OBRA" and unidad_medida == "hh" and rendimiento > 0 and jornada > 0:
            # Despejar precio desde parcial: Precio = Parcial / ((1 / Rendimiento) × Jornada × Cuadrilla)
            cuadrilla = recurso.get("cuadrilla", 1)
            divisor = (1 / rendimiento) * jornada * cuadrilla
            if divisor > 0:
                return parcial / divisor
        elif tipo_recurso == "MANO_OBRA":
            # Para MANO_OBRA con otras unidades, usar cantidad directamente (sin desperdicio)
            if cantidad > 0:
                return parcial / cantidad
        elif cantidad_con_desperdicio > 0:
            return parcial / cantidad_con_desperdicio
    
    return 0

def calcular_suma_parciales_mano_obra(
    recursos: List[Dict],
    rendimiento: float,
    jornada: float,
    precios_compartidos: Dict[str, float],
    mapa_precios_monolito: Dict[str, Dict]
) -> float:
    """Calcula la suma de parciales de Mano de Obra (para EQUIPO con %mo)"""
    suma = 0
    for recurso in recursos:
        unidad_medida = recurso.get("unidad_medida", "").lower()
        if unidad_medida == "hh":
            if not rendimiento or rendimiento <= 0:
                continue
            if not jornada or jornada <= 0:
                continue
            
            id_rec_comp_apu = recurso.get("id_rec_comp_apu", "")
            precio_info = mapa_precios_monolito.get(id_rec_comp_apu, {})
            precio_monolito = precio_info.get("precio", 0) if isinstance(precio_info, dict) else 0
            precio = calcular_precio_recurso(recurso, precios_compartidos, rendimiento, jornada, precio_monolito)
            cuadrilla = recurso.get("cuadrilla", 1)
            parcial_mo = (1 / rendimiento) * jornada * cuadrilla * precio
            suma += parcial_mo
    return suma

def calcular_parcial_recurso(
    recurso: Dict,
    rendimiento: float,
    jornada: float,
    precios_compartidos: Dict[str, float],
    suma_hh_mano_obra: Optional[float] = None,
    precio_monolito: Optional[float] = None
) -> float:
    """
    Calcula el parcial de un recurso individual
    Replica la lógica del editor
    """
    # Si es una subpartida, usar precio_unitario_subpartida
    id_partida_subpartida = recurso.get("id_partida_subpartida")
    if id_partida_subpartida:
        precio_unitario_subpartida = recurso.get("precio_unitario_subpartida")
        if precio_unitario_subpartida is not None:
            return round_to_two(recurso.get("cantidad", 0) * precio_unitario_subpartida)
        return 0
    
    # Calcular precio usando lógica de prioridades
    precio = calcular_precio_recurso(recurso, precios_compartidos, rendimiento, jornada, precio_monolito)
    unidad_medida = recurso.get("unidad_medida", "").lower()
    
    # PRIMERO: Verificar unidades especiales (independientemente del tipo_recurso)
    # Si tiene unidad "%mo", calcular basándose en la sumatoria de HH de recursos con unidad "hh"
    if unidad_medida == "%mo":
        if suma_hh_mano_obra is None:
            return 0
        return round_to_two(suma_hh_mano_obra * (recurso.get("cantidad", 0) / 100))
    
    # Si tiene unidad "hh" (horas hombre), usar cálculo con cuadrilla
    if unidad_medida == "hh":
        if not rendimiento or rendimiento <= 0:
            return 0
        if not jornada or jornada <= 0:
            return 0
        cuadrilla = recurso.get("cuadrilla", 1)
        return round_to_two((1 / rendimiento) * jornada * cuadrilla * precio)
    
    # Si tiene unidad "hm" (horas máquina), usar cálculo con cuadrilla
    if unidad_medida == "hm":
        if not rendimiento or rendimiento <= 0:
            return 0
        if not jornada or jornada <= 0:
            return 0
        cuadrilla = recurso.get("cuadrilla", 1)
        return round_to_two((1 / rendimiento) * jornada * cuadrilla * precio)
    
    # Para otros casos, usar lógica según tipo_recurso
    tipo_recurso = recurso.get("tipo_recurso", "MATERIAL")
    cantidad = recurso.get("cantidad", 0)
    
    if tipo_recurso == "MATERIAL":
        desperdicio = recurso.get("desperdicio_porcentaje", 0)
        cantidad_con_desperdicio = cantidad * (1 + desperdicio / 100)
        return round_to_two(cantidad_con_desperdicio * precio)
    elif tipo_recurso in ["MANO_OBRA", "EQUIPO", "SUBCONTRATO"]:
        return round_to_two(cantidad * precio)
    else:
        return round_to_two(cantidad * precio)

def calcular_costo_directo_apu(
    apu: Dict,
    precios_compartidos: Dict[str, float],
    mapa_precios_monolito: Dict[str, Dict],
    rendimiento: float,
    jornada: float
) -> float:
    """
    Calcula el costo_directo de un APU (suma de todos los parciales)
    Replica la lógica del editor
    """
    recursos = apu.get("recursos", [])
    
    # Primero calcular suma de HH de MO (para EQUIPO con %mo)
    suma_hh = calcular_suma_parciales_mano_obra(recursos, rendimiento, jornada, precios_compartidos, mapa_precios_monolito)
    
    # Calcular parcial de cada recurso
    parciales = []
    for recurso in recursos:
        id_rec_comp_apu = recurso.get("id_rec_comp_apu", "")
        precio_monolito = None
        if id_rec_comp_apu:
            precio_info = mapa_precios_monolito.get(id_rec_comp_apu, {})
            if isinstance(precio_info, dict):
                precio_monolito = precio_info.get("precio", 0)
            elif precio_info:
                precio_monolito = precio_info
        
        parcial = calcular_parcial_recurso(
            recurso, rendimiento, jornada, precios_compartidos, suma_hh, precio_monolito
        )
        parciales.append(parcial)
    
    # Sumar todos los parciales
    return round_to_two(sum(parciales))

# ============================================
# FUNCIONES DE CONSTRUCCIÓN DE ESTRUCTURA
# ============================================

def construir_arbol_jerarquico(titulos: List[Dict], partidas: List[Dict]) -> Tuple[Dict, Dict]:
    """Construye árbol jerárquico de títulos y partidas"""
    arbol_titulos = {}
    arbol_partidas = {}
    
    # Mapear títulos por id_titulo
    for titulo in titulos:
        id_titulo = titulo.get("id_titulo")
        if id_titulo:
            arbol_titulos[id_titulo] = {
                "titulo": titulo,
                "hijos_titulos": [],
                "partidas": []
            }
    
    # Mapear partidas por id_titulo (en monolito, partidas usan id_titulo)
    for partida in partidas:
        id_titulo = partida.get("id_titulo")
        if id_titulo and id_titulo in arbol_titulos:
            arbol_titulos[id_titulo]["partidas"].append(partida)
    
    # Construir relaciones padre-hijo para títulos
    for titulo in titulos:
        id_titulo = titulo.get("id_titulo")
        id_titulo_padre = titulo.get("id_titulo_padre")
        
        if id_titulo_padre and id_titulo_padre in arbol_titulos:
            arbol_titulos[id_titulo_padre]["hijos_titulos"].append(id_titulo)
    
    return arbol_titulos, arbol_partidas

def obtener_raices(arbol_titulos: Dict) -> List[str]:
    """Obtiene los IDs de los títulos raíz (sin padre)"""
    raices = []
    for id_titulo, nodo in arbol_titulos.items():
        titulo = nodo["titulo"]
        if not titulo.get("id_titulo_padre"):
            raices.append(id_titulo)
    return sorted(raices, key=lambda id_t: arbol_titulos[id_t]["titulo"].get("orden", 0))

# ============================================
# FUNCIÓN DE VISUALIZACIÓN ASCII
# ============================================

def generar_estructura_ascii(
    arbol_titulos: Dict,
    arbol_partidas: Dict,
    mapa_partidas: Dict[str, List[Dict]],
    mapa_apus: Dict[str, List[Dict]],
    mapa_precios_monolito: Dict[str, Dict],
    precios_compartidos: Dict[str, float],
    mapa_unidades: Dict[ObjectId, str],
    mapa_recursos: Dict[str, Dict],
    mapa_recurso_comp_apu: Dict[str, Dict],
    mapa_id_a_recurso_id: Dict[str, str],
    mapa_detalle_partida: Dict[str, Dict],
    mapa_recurso_id_a_precio_id: Dict[str, str],
    raices: List[str],
    nivel: int = 0,
    prefijo: str = ""
) -> str:
    """Genera estructura ASCII con títulos y partidas incluyendo unidad, metrado y precio"""
    resultado = []
    
    for idx, id_raiz in enumerate(raices):
        es_ultimo = idx == len(raices) - 1
        nodo = arbol_titulos[id_raiz]
        titulo = nodo["titulo"]
        
        # Prefijo para el título
        prefijo_actual = "└── " if es_ultimo else "├── "
        prefijo_siguiente = "    " if es_ultimo else "│   "
        
        # Información del título
        numero_item = titulo.get("numero_item", titulo.get("item", ""))
        descripcion = obtener_primeras_palabras(titulo.get("descripcion", ""), 6)
        total_parcial = titulo.get("total_parcial", titulo.get("parcial", 0))
        
        # Línea del título
        linea_titulo = f"{prefijo}{prefijo_actual}📋 [{numero_item}] {descripcion}"
        if total_parcial > 0:
            linea_titulo += f" | Total: {formatear_precio(total_parcial)}"
        resultado.append(linea_titulo)
        
        # Partidas del título
        partidas_titulo = sorted(
            nodo["partidas"],
            key=lambda p: p.get("orden", p.get("item", ""))
        )
        
        for idx_partida, partida in enumerate(partidas_titulo):
            es_ultima_partida = idx_partida == len(partidas_titulo) - 1
            tiene_hermanos_titulos = len(nodo["hijos_titulos"]) > 0
            
            # Determinar prefijo para partida
            if es_ultimo and not tiene_hermanos_titulos:
                prefijo_partida = "    " if es_ultima_partida else "│   "
            else:
                prefijo_partida = "│   " if not es_ultima_partida else "    "
            
            prefijo_partida_actual = "└── " if es_ultima_partida else "├── "
            
            # Información de la partida
            id_titulo_partida = partida.get("id_titulo")
            numero_item_partida = partida.get("numero_item", partida.get("item", ""))
            descripcion_partida = obtener_primeras_palabras(partida.get("descripcion", ""), 5)
            
            # Obtener unidad y metrado desde detalle_partida
            detalle = mapa_detalle_partida.get(id_titulo_partida, {})
            unidad_id = detalle.get("unidad_id")
            unidad = "UND"
            if unidad_id:
                try:
                    unidad_id_obj = ObjectId(unidad_id) if isinstance(unidad_id, str) else unidad_id
                    unidad = mapa_unidades.get(unidad_id_obj, "UND")
                except:
                    unidad = "UND"
            
            metrado = detalle.get("metrado", 0)
            rendimiento = detalle.get("rendimiento", 1.0)
            jornada = detalle.get("jornada", 8.0)
            
            # Obtener APU de la partida
            composiciones_apu = mapa_apus.get(id_titulo_partida, [])
            tiene_apu = len(composiciones_apu) > 0
            
            # Calcular precio_unitario y parcial_partida
            precio_unitario = 0
            parcial = 0
            
            if tiene_apu:
                # Construir APU desde composiciones
                recursos_apu = []
                for composicion in composiciones_apu:
                    id_rec_comp_apu_raw = composicion.get("id_rec_comp_apu")
                    if not id_rec_comp_apu_raw:
                        continue
                    # Normalizar id_rec_comp_apu (puede ser ObjectId o string)
                    from bson import ObjectId
                    if isinstance(id_rec_comp_apu_raw, ObjectId):
                        id_rec_comp_apu = str(id_rec_comp_apu_raw)
                    else:
                        id_rec_comp_apu = str(id_rec_comp_apu_raw)
                    recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                    
                    if not recurso_comp_apu:
                        continue
                    
                    recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                    if not recurso_id_from_comp:
                        continue
                    
                    # Convertir _id a recurso_id
                    recurso_id_str = mapa_id_a_recurso_id.get(str(recurso_id_from_comp), str(recurso_id_from_comp))
                    recurso_info = mapa_recursos.get(recurso_id_str, {})
                    
                    # Obtener unidad
                    unidad_id_recurso = recurso_comp_apu.get("unidad_id") or recurso_info.get("unidad_id")
                    unidad_recurso = "UND"
                    if unidad_id_recurso:
                        try:
                            unidad_id_obj = ObjectId(unidad_id_recurso) if isinstance(unidad_id_recurso, str) else unidad_id_recurso
                            unidad_recurso = mapa_unidades.get(unidad_id_obj, "UND")
                        except:
                            unidad_recurso = "UND"
                    
                    # Calcular cantidad según unidad
                    cantidad = composicion.get("cantidad", 0)
                    cuadrilla = composicion.get("cuadrilla", 1)
                    if unidad_recurso.lower() in ["hh", "hm"]:
                        if rendimiento > 0:
                            cantidad = round((jornada * cuadrilla) / rendimiento, 4)
                    
                    # Obtener precio del monolito
                    precio_info_monolito = mapa_precios_monolito.get(id_rec_comp_apu, {})
                    precio_monolito = precio_info_monolito.get("precio", 0) if isinstance(precio_info_monolito, dict) else 0
                    
                    # Obtener id_precio_recurso desde el mapeo (igual que el script de migración)
                    id_precio_recurso = mapa_recurso_id_a_precio_id.get(recurso_id_str)
                    
                    # DEBUG: Log primeros recursos para verificar mapeo
                    if len(recursos_apu) < 3:
                        print(f"   🔍 DEBUG Recurso APU #{len(recursos_apu)+1}:")
                        print(f"      id_rec_comp_apu={id_rec_comp_apu}")
                        print(f"      recurso_id_from_comp={recurso_id_from_comp}")
                        print(f"      recurso_id_str={recurso_id_str}")
                        print(f"      id_precio_recurso={id_precio_recurso}")
                        print(f"      precio_monolito={precio_monolito}")
                        print(f"      ¿Está en mapa? {recurso_id_str in mapa_recurso_id_a_precio_id}")
                    
                    recurso_apu = {
                        "id_rec_comp_apu": id_rec_comp_apu,
                        "codigo_recurso": recurso_info.get("codigo", ""),
                        "descripcion": recurso_comp_apu.get("nombre", recurso_info.get("descripcion", "")),
                        "tipo_recurso": recurso_info.get("tipo", "MATERIAL"),
                        "unidad_medida": unidad_recurso,
                        "cantidad": cantidad,
                        "desperdicio_porcentaje": recurso_info.get("desperdicio", 0),
                        "cuadrilla": cuadrilla,
                        "parcial": composicion.get("parcial", 0),
                        "precio_monolito": precio_monolito,
                        "id_precio_recurso": id_precio_recurso  # ID real del microservicio
                    }
                    recursos_apu.append(recurso_apu)
                
                # Calcular costo directo del APU
                apu_dict = {
                    "recursos": recursos_apu,
                    "rendimiento": rendimiento,
                    "jornada": jornada
                }
                precio_unitario = calcular_costo_directo_apu(
                    apu_dict, precios_compartidos, mapa_precios_monolito, rendimiento, jornada
                )
                parcial = round_to_two(metrado * precio_unitario)
            
            # Línea de la partida
            linea_partida = f"{prefijo}{prefijo_partida}{prefijo_partida_actual}📦 [{numero_item_partida}] {descripcion_partida}"
            linea_partida += f" | Und: {unidad} | Met: {formatear_numero(metrado)} | PU: {formatear_precio(precio_unitario)}"
            if parcial > 0:
                linea_partida += f" | Parcial: {formatear_precio(parcial)}"
            if tiene_apu:
                linea_partida += f" | APU: {len(composiciones_apu)} recursos"
            resultado.append(linea_partida)
            
            # Mostrar APU completo con todos sus recursos (como en el editor)
            if tiene_apu and recursos_apu:
                prefijo_apu = prefijo + prefijo_partida + ("    " if es_ultima_partida else "│   ")
                resultado.append(f"{prefijo_apu}    ┌─ APU: Rend={rendimiento}, Jorn={jornada}h, Recursos={len(recursos_apu)}")
                
                # Mostrar cada recurso del APU
                for idx_recurso, recurso in enumerate(recursos_apu):
                    es_ultimo_recurso = idx_recurso == len(recursos_apu) - 1
                    prefijo_recurso_actual = "    └─ " if es_ultimo_recurso else "    ├─ "
                    
                    # Calcular precio y parcial del recurso
                    # Usar id_precio_recurso del recurso (ya viene del mapeo)
                    # DEBUG: Solo para los primeros 3 recursos
                    debug_precio = idx_recurso < 3
                    precio_recurso = calcular_precio_recurso(
                        recurso, precios_compartidos, rendimiento, jornada, recurso.get("precio_monolito"), debug=debug_precio
                    )
                    if debug_precio:
                        print(f"      ✅ Precio final calculado: {precio_recurso}")
                    
                    suma_hh = calcular_suma_parciales_mano_obra(
                        recursos_apu, rendimiento, jornada, precios_compartidos, mapa_precios_monolito
                    )
                    parcial_recurso = calcular_parcial_recurso(
                        recurso, rendimiento, jornada, precios_compartidos, suma_hh, recurso.get("precio_monolito")
                    )
                    
                    # Mostrar recurso
                    linea_recurso = f"{prefijo_apu}{prefijo_recurso_actual}[{recurso.get('tipo_recurso', 'MATERIAL')}] {recurso.get('codigo_recurso', '')} - {obtener_primeras_palabras(recurso.get('descripcion', ''), 3)}"
                    linea_recurso += f" | Und: {recurso.get('unidad_medida', 'UND')} | Cant: {formatear_numero(recurso.get('cantidad', 0))}"
                    if recurso.get('desperdicio_porcentaje', 0) > 0:
                        linea_recurso += f" | Desp: {recurso.get('desperdicio_porcentaje', 0)}%"
                    if recurso.get('cuadrilla', 1) > 1:
                        linea_recurso += f" | Cuad: {recurso.get('cuadrilla', 1)}"
                    linea_recurso += f" | Precio: {formatear_precio(precio_recurso)} | Parcial: {formatear_precio(parcial_recurso)}"
                    resultado.append(linea_recurso)
                
                # Mostrar costo directo del APU
                costo_directo = calcular_costo_directo_apu(
                    apu_dict, precios_compartidos, mapa_precios_monolito, rendimiento, jornada
                )
                resultado.append(f"{prefijo_apu}    └─ Costo Directo APU: {formatear_precio(costo_directo)}")
        
        # Títulos hijos (recursivo)
        hijos_titulos = sorted(
            nodo["hijos_titulos"],
            key=lambda id_t: arbol_titulos[id_t]["titulo"].get("orden", 0)
        )
        
        if hijos_titulos:
            resultado.append(
                generar_estructura_ascii(
                    arbol_titulos,
                    arbol_partidas,
                    mapa_partidas,
                    mapa_apus,
                    mapa_precios_monolito,
                    precios_compartidos,
                    mapa_unidades,
                    mapa_recursos,
                    mapa_recurso_comp_apu,
                    mapa_id_a_recurso_id,
                    mapa_detalle_partida,
                    mapa_recurso_id_a_precio_id,
                    hijos_titulos,
                    nivel + 1,
                    prefijo + prefijo_siguiente
                )
            )
    
    return "\n".join(resultado)

# ============================================
# FUNCIÓN PRINCIPAL DE PROCESAMIENTO
# ============================================

def procesar_presupuesto(
    id_presupuesto_padre: str,
    id_presupuesto_hijo: str,
    id_proyecto: str
) -> Tuple[Dict, str]:
    """Procesa un presupuesto y genera estructura ASCII con cálculos del editor"""
    print(f"\n📦 Cargando datos del monolito para presupuesto {id_presupuesto_padre} -> {id_presupuesto_hijo}...")
    
    # Cargar datos globales del monolito
    mapa_unidades = cargar_unidades_monolito()
    mapa_tipos, mapa_tipos_info = cargar_tipos_costo_recurso()
    mapa_recursos, mapa_id_a_recurso_id = cargar_recursos_monolito(mapa_tipos)
    mapa_recurso_comp_apu = cargar_recurso_composicion_apu_monolito()
    mapa_detalle_partida = cargar_detalle_partida_monolito()
    mapa_precios_proyecto = cargar_precios_por_proyecto()
    
    # Cargar datos específicos del presupuesto
    titulos = cargar_titulos_monolito(id_presupuesto_padre)
    partidas = cargar_partidas_monolito(id_presupuesto_padre)
    
    if not titulos:
        return {"error": "No se encontraron títulos"}, ""
    
    # Obtener IDs de partidas para cargar composiciones APU
    ids_partidas = [p.get("id_titulo") for p in partidas if p.get("id_titulo")]
    mapa_apus = cargar_composiciones_apu_monolito(ids_partidas)
    
    # Obtener precios del proyecto desde el monolito
    precios_proyecto_monolito = mapa_precios_proyecto.get(id_proyecto, {})
    print(f"🔍 DEBUG: id_proyecto={id_proyecto}, precios_proyecto_monolito tiene {len(precios_proyecto_monolito)} precios")
    if len(precios_proyecto_monolito) > 0:
        # Mostrar primeros 3 precios como ejemplo y verificar mapeo
        ejemplos = list(precios_proyecto_monolito.items())[:3]
        for id_rec_comp_apu_ej, precio_info_ej in ejemplos:
            precio_ej = precio_info_ej.get("precio", 0) if isinstance(precio_info_ej, dict) else 0
            # Verificar si existe en mapa_recurso_comp_apu
            existe_en_mapa = id_rec_comp_apu_ej in mapa_recurso_comp_apu
            print(f"   📋 Ejemplo precio monolito: id_rec_comp_apu={id_rec_comp_apu_ej}, precio={precio_ej}, ¿existe en mapa? {existe_en_mapa}")
            if existe_en_mapa:
                recurso_comp_ej = mapa_recurso_comp_apu[id_rec_comp_apu_ej]
                recurso_id_ej = recurso_comp_ej.get("recurso_id")
                print(f"      → recurso_id={recurso_id_ej}, tipo={type(recurso_id_ej)}")
    
    # Cargar precios compartidos REALES del microservicio para este presupuesto hijo
    # Esto replica exactamente lo que hace el script de migración
    precios_compartidos = {}  # id_precio_recurso -> precio
    mapa_recurso_id_a_precio_id = {}  # recurso_id (string) -> id_precio_recurso
    
    try:
        print(f"🔍 DEBUG: Buscando precios en microservicio para id_presupuesto_hijo={id_presupuesto_hijo}")
        precios_microservicio = db_microservicio["precios_recurso_presupuesto"].find({
            "id_presupuesto": id_presupuesto_hijo
        })
        
        count_ms = 0
        for precio_ms in precios_microservicio:
            count_ms += 1
            id_precio_recurso = precio_ms.get("id_precio_recurso")
            recurso_id = precio_ms.get("recurso_id")
            precio_valor = precio_ms.get("precio", 0)
            
            if id_precio_recurso and precio_valor > 0:
                # Mapeo directo: id_precio_recurso -> precio
                precios_compartidos[id_precio_recurso] = precio_valor
                
                # Mapeo recurso_id -> id_precio_recurso (para buscar desde recursos del APU)
                if recurso_id:
                    recurso_id_str = str(recurso_id)
                    mapa_recurso_id_a_precio_id[recurso_id_str] = id_precio_recurso
                    if count_ms <= 3:  # Log primeros 3
                        print(f"   📋 Ejemplo precio MS: recurso_id={recurso_id_str}, id_precio_recurso={id_precio_recurso}, precio={precio_valor}")
        
        print(f"✅ Cargados {len(precios_compartidos)} precios compartidos del microservicio (de {count_ms} documentos encontrados)")
        print(f"✅ Mapeo recurso_id->precio_id: {len(mapa_recurso_id_a_precio_id)} recursos")
    except Exception as e:
        print(f"⚠️ Error cargando precios del microservicio: {e}")
        import traceback
        traceback.print_exc()
    
    # ACTUALIZAR precios existentes del microservicio con precios del monolito (si son diferentes)
    # Esto replica la lógica del migrador que sobrescribe precios existentes
    if precios_compartidos and precios_proyecto_monolito:
        print(f"\n🔄 ACTUALIZANDO precios existentes con precios del monolito...")
        precios_actualizados = 0
        precios_sin_cambio = 0
        
        for id_rec_comp_apu_raw, precio_info in precios_proyecto_monolito.items():
            if isinstance(precio_info, dict):
                precio_monolito = precio_info.get("precio", 0)
                if precio_monolito > 0:
                    # Normalizar id_rec_comp_apu
                    from bson import ObjectId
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
                    recurso_id_str = mapa_id_a_recurso_id.get(str(recurso_id_from_comp), str(recurso_id_from_comp))
                    
                    # Buscar precio en microservicio usando AMBOS formatos:
                    # 1. ObjectId original como string (formato del microservicio)
                    recurso_id_objectid_str = str(recurso_id_from_comp)
                    # 2. Número convertido (formato del mapa)
                    recurso_id_numero_str = str(recurso_id_str)
                    
                    id_precio_recurso_existente = None
                    precio_anterior = 0
                    
                    # Intentar primero con ObjectId original (formato más común en microservicio)
                    if recurso_id_objectid_str in mapa_recurso_id_a_precio_id:
                        id_precio_recurso_existente = mapa_recurso_id_a_precio_id[recurso_id_objectid_str]
                        precio_anterior = precios_compartidos.get(id_precio_recurso_existente, 0)
                    # Si no se encuentra, intentar con el número convertido
                    elif recurso_id_numero_str in mapa_recurso_id_a_precio_id:
                        id_precio_recurso_existente = mapa_recurso_id_a_precio_id[recurso_id_numero_str]
                        precio_anterior = precios_compartidos.get(id_precio_recurso_existente, 0)
                    
                    # Si encontramos un precio existente, verificar si necesita actualización
                    if id_precio_recurso_existente:
                        # Si el precio del monolito es diferente, actualizar
                        if abs(precio_anterior - precio_monolito) > 0.01:
                            precios_compartidos[id_precio_recurso_existente] = precio_monolito
                            precios_actualizados += 1
                            if precios_actualizados <= 3:
                                recurso_id_str_display = str(recurso_id_str)[:8] if recurso_id_str else "N/A"
                                print(f"   ✅ Actualizado: recurso_id={recurso_id_str_display}..., precio anterior={precio_anterior:.2f} -> precio monolito={precio_monolito:.2f}")
                        else:
                            precios_sin_cambio += 1
        
        print(f"   📊 Resumen actualización: {precios_actualizados} actualizados, {precios_sin_cambio} sin cambio")
        print(f"   ✅ Total precios_compartidos después de actualización: {len(precios_compartidos)}")
        
        # También agregar precios del monolito que NO existen en el microservicio
        print(f"\n➕ Agregando precios del monolito que no existen en microservicio...")
        precios_agregados = 0
        contador_precio_temp = len(precios_compartidos) + 1
        
        for id_rec_comp_apu_raw, precio_info in precios_proyecto_monolito.items():
            if isinstance(precio_info, dict):
                precio = precio_info.get("precio", 0)
                if precio > 0:
                    # Normalizar id_rec_comp_apu
                    from bson import ObjectId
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
                    recurso_id_str = mapa_id_a_recurso_id.get(str(recurso_id_from_comp), str(recurso_id_from_comp))
                    
                    # Si este recurso NO tiene precio en el microservicio, agregarlo
                    if recurso_id_str not in mapa_recurso_id_a_precio_id:
                        # Generar id_precio_recurso simulado
                        id_precio_recurso_temp = f"PRP{contador_precio_temp:010d}"
                        contador_precio_temp += 1
                        
                        # Crear mapeo recurso_id -> id_precio_recurso
                        mapa_recurso_id_a_precio_id[recurso_id_str] = id_precio_recurso_temp
                        
                        # Agregar precio usando id_precio_recurso como clave
                        precios_compartidos[id_precio_recurso_temp] = precio
                        
                        # También agregar con id_rec_comp_apu para compatibilidad
                        precios_compartidos[id_rec_comp_apu] = precio
                        
                        precios_agregados += 1
                        if precios_agregados <= 3:
                            recurso_id_str_display = str(recurso_id_str)[:8] if recurso_id_str else "N/A"
                            print(f"   ✅ Agregado: recurso_id={recurso_id_str_display}..., precio={precio:.2f}")
        
        print(f"   📊 Precios agregados del monolito: {precios_agregados}")
        print(f"   ✅ Total precios_compartidos después de agregar: {len(precios_compartidos)}")
    
    # Si no hay precios en el microservicio, usar precios del monolito como fallback
    # PERO crear el mapeo correcto recurso_id -> id_precio_recurso simulando los IDs reales
    if not precios_compartidos:
        print("⚠️ No hay precios en microservicio, usando precios del monolito como fallback")
        # Crear mapeo recurso_id -> id_precio_recurso usando los precios del monolito
        # Esto replica el comportamiento del script de migración
        contador_precio_temp = 1
        precios_mapeados = 0
        precios_sin_recurso_comp = 0
        precios_sin_recurso_id = 0
        
        for id_rec_comp_apu_raw, precio_info in precios_proyecto_monolito.items():
            if isinstance(precio_info, dict):
                precio = precio_info.get("precio", 0)
                if precio > 0:
                    # Normalizar id_rec_comp_apu (puede venir como string o ObjectId)
                    from bson import ObjectId
                    if isinstance(id_rec_comp_apu_raw, ObjectId):
                        id_rec_comp_apu = str(id_rec_comp_apu_raw)
                    else:
                        id_rec_comp_apu = str(id_rec_comp_apu_raw)
                    
                    # Obtener recurso_id desde recurso_composicion_apu
                    recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                    if not recurso_comp_apu:
                        # Intentar también con diferentes formatos de normalización
                        # A veces el ObjectId se guarda como string de diferentes maneras
                        id_rec_comp_apu_alt = None
                        try:
                            if isinstance(id_rec_comp_apu_raw, ObjectId):
                                id_rec_comp_apu_alt = str(id_rec_comp_apu_raw)
                            else:
                                # Intentar convertir a ObjectId y luego a string
                                id_rec_comp_apu_alt = str(ObjectId(id_rec_comp_apu_raw))
                        except:
                            pass
                        
                        if id_rec_comp_apu_alt and id_rec_comp_apu_alt != id_rec_comp_apu:
                            recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu_alt)
                            if recurso_comp_apu:
                                id_rec_comp_apu = id_rec_comp_apu_alt
                        
                        if not recurso_comp_apu:
                            precios_sin_recurso_comp += 1
                            if precios_sin_recurso_comp <= 3:
                                print(f"   ⚠️ No se encontró recurso_comp_apu para id_rec_comp_apu={id_rec_comp_apu} (raw={id_rec_comp_apu_raw}, tipo={type(id_rec_comp_apu_raw)})")
                            continue
                    
                    recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                    if not recurso_id_from_comp:
                        precios_sin_recurso_id += 1
                        if precios_sin_recurso_id <= 3:
                            print(f"   ⚠️ recurso_comp_apu {id_rec_comp_apu} no tiene recurso_id")
                        continue
                    
                    # Convertir _id a recurso_id usando el mapa
                    recurso_id_str = mapa_id_a_recurso_id.get(str(recurso_id_from_comp), str(recurso_id_from_comp))
                    
                    # Generar id_precio_recurso simulado (igual formato que el real)
                    id_precio_recurso_temp = f"PRP{contador_precio_temp:010d}"
                    contador_precio_temp += 1
                    
                    # Crear mapeo recurso_id -> id_precio_recurso
                    mapa_recurso_id_a_precio_id[recurso_id_str] = id_precio_recurso_temp
                    
                    # Agregar precio usando id_precio_recurso como clave
                    precios_compartidos[id_precio_recurso_temp] = precio
                    
                    # También agregar con id_rec_comp_apu para compatibilidad
                    precios_compartidos[id_rec_comp_apu] = precio
                    
                    precios_mapeados += 1
                    if precios_mapeados <= 3:
                        print(f"   ✅ Mapeado: recurso_id={recurso_id_str} -> {id_precio_recurso_temp}, precio={precio}")
        
        print(f"   📊 Resumen mapeo: {precios_mapeados} mapeados, {precios_sin_recurso_comp} sin recurso_comp, {precios_sin_recurso_id} sin recurso_id")
        print(f"   ✅ Total precios_compartidos después del mapeo: {len(precios_compartidos)}")
        print(f"   ✅ Total mapeo recurso_id->precio_id: {len(mapa_recurso_id_a_precio_id)}")
    
    # PASO 2: GARANTIZAR que TODOS los recursos usados en los APUs tengan precio compartido
    # (igual que el migrador - línea 755-794 de apus_precios_generar_json.py)
    print(f"\n🔍 PASO 2: Identificando recursos usados en APUs sin precio compartido...")
    recursos_unicos_apus = set()
    for id_partida, composiciones_apu in mapa_apus.items():
        for composicion in composiciones_apu:
            id_rec_comp_apu_raw = composicion.get("id_rec_comp_apu")
            if not id_rec_comp_apu_raw:
                continue
            # Normalizar id_rec_comp_apu
            from bson import ObjectId
            if isinstance(id_rec_comp_apu_raw, ObjectId):
                id_rec_comp_apu = str(id_rec_comp_apu_raw)
            else:
                id_rec_comp_apu = str(id_rec_comp_apu_raw)
            
            recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
            if recurso_comp_apu:
                recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                if recurso_id_from_comp:
                    recurso_id_str = mapa_id_a_recurso_id.get(str(recurso_id_from_comp), str(recurso_id_from_comp))
                    recursos_unicos_apus.add(recurso_id_str)
    
    print(f"   📋 Recursos únicos usados en APUs: {len(recursos_unicos_apus)}")
    
    # Identificar recursos sin precio
    recursos_sin_precio = []
    for recurso_id_str in recursos_unicos_apus:
        # Verificar si ya tiene precio compartido
        tiene_precio = False
        if recurso_id_str in mapa_recurso_id_a_precio_id:
            id_precio_recurso = mapa_recurso_id_a_precio_id[recurso_id_str]
            if id_precio_recurso in precios_compartidos:
                tiene_precio = True
        
        if not tiene_precio:
            recursos_sin_precio.append(recurso_id_str)
    
    print(f"   ⚠️ Recursos sin precio compartido: {len(recursos_sin_precio)}")
    
    # Crear precios para recursos sin precio (usando parcial guardado o valor por defecto)
    if recursos_sin_precio:
        print(f"   🔧 Creando precios compartidos para {len(recursos_sin_precio)} recursos sin precio...")
        contador_sin_precio = contador_precio_temp if 'contador_precio_temp' in locals() else len(precios_compartidos) + 1
        
        for recurso_id_str in recursos_sin_precio[:10]:  # Limitar a primeros 10 para no saturar logs
            # Buscar el recurso en las composiciones para obtener parcial guardado
            precio_desde_parcial = None
            for id_partida, composiciones_apu in mapa_apus.items():
                for composicion in composiciones_apu:
                    id_rec_comp_apu_raw = composicion.get("id_rec_comp_apu")
                    if not id_rec_comp_apu_raw:
                        continue
                    # Normalizar id_rec_comp_apu
                    from bson import ObjectId
                    if isinstance(id_rec_comp_apu_raw, ObjectId):
                        id_rec_comp_apu = str(id_rec_comp_apu_raw)
                    else:
                        id_rec_comp_apu = str(id_rec_comp_apu_raw)
                    
                    recurso_comp_apu = mapa_recurso_comp_apu.get(id_rec_comp_apu)
                    if recurso_comp_apu:
                        recurso_id_from_comp = recurso_comp_apu.get("recurso_id")
                        if recurso_id_from_comp:
                            recurso_id_comp_str = mapa_id_a_recurso_id.get(str(recurso_id_from_comp), str(recurso_id_from_comp))
                            if recurso_id_comp_str == recurso_id_str:
                                    # Encontrar el recurso, usar parcial guardado si existe
                                    parcial_guardado = composicion.get("parcial", 0)
                                    cantidad = composicion.get("cantidad", 0)
                                    if parcial_guardado > 0 and cantidad > 0:
                                        precio_desde_parcial = parcial_guardado / cantidad
                                        break
                if precio_desde_parcial:
                    break
            
            # Usar precio desde parcial o valor por defecto
            precio_final = precio_desde_parcial if precio_desde_parcial and precio_desde_parcial > 0 else 0.01  # Valor mínimo
            
            # Generar id_precio_recurso
            id_precio_recurso_temp = f"PRP{contador_sin_precio:010d}"
            contador_sin_precio += 1
            
            # Crear mapeo y precio
            mapa_recurso_id_a_precio_id[recurso_id_str] = id_precio_recurso_temp
            precios_compartidos[id_precio_recurso_temp] = precio_final
            
            if len(recursos_sin_precio) <= 10:
                print(f"      ✅ Creado precio para recurso_id={recurso_id_str}: {id_precio_recurso_temp} = {precio_final}")
        
        if len(recursos_sin_precio) > 10:
            print(f"      ... y {len(recursos_sin_precio) - 10} recursos más con precio creado")
        
        print(f"   ✅ Total precios_compartidos después de PASO 2: {len(precios_compartidos)}")
        print(f"   ✅ Total mapeo recurso_id->precio_id después de PASO 2: {len(mapa_recurso_id_a_precio_id)}")
    
    # Construir árbol jerárquico
    arbol_titulos, arbol_partidas = construir_arbol_jerarquico(titulos, partidas)
    
    # Crear mapa de partidas por id_titulo para acceso rápido
    mapa_partidas_por_titulo = {}
    for partida in partidas:
        id_titulo = partida.get("id_titulo")
        if id_titulo:
            if id_titulo not in mapa_partidas_por_titulo:
                mapa_partidas_por_titulo[id_titulo] = []
            mapa_partidas_por_titulo[id_titulo].append(partida)
    
    # Obtener raíces
    raices = obtener_raices(arbol_titulos)
    
    # Generar estructura ASCII
    estructura_ascii = generar_estructura_ascii(
        arbol_titulos,
        arbol_partidas,
        mapa_partidas_por_titulo,
        mapa_apus,
        precios_proyecto_monolito,
        precios_compartidos,
        mapa_unidades,
        mapa_recursos,
        mapa_recurso_comp_apu,
        mapa_id_a_recurso_id,
        mapa_detalle_partida,
        mapa_recurso_id_a_precio_id,
        raices
    )
    
    # Estadísticas
    total_titulos = len(titulos)
    total_partidas = len(partidas)
    total_apus = sum(len(composiciones) for composiciones in mapa_apus.values())
    partidas_con_apu = len(mapa_apus)
    total_precios = len(precios_compartidos)
    
    resultado = {
        "error": None,
        "titulos": total_titulos,
        "partidas": total_partidas,
        "apus": total_apus,
        "partidas_con_apu": partidas_con_apu,
        "precios_compartidos": total_precios
    }
    
    return resultado, estructura_ascii

# ============================================
# FUNCIÓN MAIN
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

def main():
    # Crear archivo de salida
    from datetime import datetime
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre_archivo = f"test_apus_precios_{timestamp}.txt"
    archivo_salida = open(nombre_archivo, "w", encoding="utf-8")
    
    # Guardar stdout original
    stdout_original = sys.stdout
    
    # Redirigir stdout para capturar toda la salida
    tee = TeeOutput(archivo_salida)
    sys.stdout = tee
    
    def print_and_save(*args, **kwargs):
        """Imprime en consola y guarda en archivo (ahora todo se guarda automáticamente)"""
        print(*args, **kwargs)
    
    try:
        print_and_save("=" * 100)
        print_and_save("🧪 TEST DE ESTRUCTURA CON APUs Y PRECIOS (DESDE MONOLITO)")
        print_and_save("=" * 100)
        print_and_save(f"📄 Salida guardada en: {nombre_archivo}")
        print_and_save()
        
        # Obtener mapa de presupuestos padre -> hijo
        mapa_presupuestos_hijo = obtener_mapa_presupuestos_hijo()
        if not mapa_presupuestos_hijo:
            print_and_save("❌ ERROR: No se pudo crear mapa de presupuestos hijo activo. Abortando.")
            archivo_salida.close()
            return
        
        # Obtener lista de presupuestos a procesar
        if ID_PRESUPUESTO_PRUEBA:
            if ID_PRESUPUESTO_PRUEBA not in mapa_presupuestos_hijo:
                print_and_save(f"❌ ERROR: Presupuesto padre {ID_PRESUPUESTO_PRUEBA} no encontrado")
                archivo_salida.close()
                return
            ids_presupuestos_padre = [ID_PRESUPUESTO_PRUEBA]
            print_and_save(f"🧪 MODO PRUEBA: Procesando presupuesto PADRE {ID_PRESUPUESTO_PRUEBA}\n")
        else:
            ids_presupuestos_padre = list(mapa_presupuestos_hijo.keys())
            print_and_save(f"📋 Procesando TODOS los presupuestos: {len(ids_presupuestos_padre)}\n")
        
        # Procesar cada presupuesto
        total_presupuestos = 0
        total_titulos = 0
        total_partidas = 0
        total_apus = 0
        
        for idx, id_presupuesto_padre in enumerate(ids_presupuestos_padre, 1):
            id_presupuesto_hijo = mapa_presupuestos_hijo.get(id_presupuesto_padre)
            if not id_presupuesto_hijo:
                continue
            
            # Obtener id_proyecto desde el presupuesto hijo
            id_proyecto = obtener_id_proyecto_desde_presupuesto(id_presupuesto_hijo)
            if not id_proyecto:
                print_and_save(f"   ⚠️ Presupuesto {id_presupuesto_hijo} no tiene proyecto asociado")
                continue
            
            # Obtener nombre del presupuesto
            presupuesto = db_microservicio["presupuestos"].find_one(
                {"id_presupuesto": id_presupuesto_hijo},
                {"nombre_presupuesto": 1}
            )
            nombre_presupuesto = presupuesto.get("nombre_presupuesto", id_presupuesto_hijo) if presupuesto else id_presupuesto_hijo
            
            print_and_save(f"[{idx}/{len(ids_presupuestos_padre)}] 📦 Procesando: {id_presupuesto_padre} -> {id_presupuesto_hijo} - {nombre_presupuesto}")
            
            # Procesar presupuesto
            resultado, estructura_ascii = procesar_presupuesto(
                id_presupuesto_padre, id_presupuesto_hijo, id_proyecto
            )
            
            if resultado["error"]:
                print_and_save(f"   ❌ Error: {resultado['error']}\n")
                continue
            
            # Mostrar estadísticas
            print_and_save(f"   ✅ {resultado['titulos']} títulos, {resultado['partidas']} partidas, {resultado['apus']} recursos APU ({resultado['partidas_con_apu']} partidas con APU), {resultado['precios_compartidos']} precios del proyecto")
            
            # Mostrar estructura ASCII
            if estructura_ascii:
                print_and_save("\n" + "─" * 100)
                print_and_save("ESTRUCTURA:")
                print_and_save("─" * 100)
                print_and_save(estructura_ascii)
                print_and_save("─" * 100)
            
            total_presupuestos += 1
            total_titulos += resultado["titulos"]
            total_partidas += resultado["partidas"]
            total_apus += resultado["apus"]
            
            print_and_save()
        
        # Resumen final
        print_and_save("\n" + "=" * 100)
        print_and_save("📊 RESUMEN FINAL")
        print_and_save("=" * 100)
        print_and_save(f"✅ Presupuestos procesados: {total_presupuestos}")
        print_and_save(f"📋 Total títulos: {total_titulos}")
        print_and_save(f"📋 Total partidas: {total_partidas}")
        print_and_save(f"💵 Total recursos APU: {total_apus}")
        print_and_save("\n✅ Verificación completada\n")
        
    except Exception as e:
        print_and_save(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        archivo_salida.write(traceback.format_exc() + "\n")
    finally:
        # Restaurar stdout original
        sys.stdout = stdout_original
        cliente_monolito.close()
        cliente_microservicio.close()
        print("✅ Conexiones cerradas")
        print(f"📄 Archivo guardado: {nombre_archivo}\n")
        archivo_salida.close()

# Ejecutar
if __name__ == "__main__":
    main()
