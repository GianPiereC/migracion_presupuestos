# ============================================
# SCRIPT DE MIGRACIÓN ROBUSTO: MONOLITO → MICROSERVICIO
# Fase 1: Proyectos y Presupuestos
# Con validaciones exhaustivas y manejo de errores
# CON PREVENCIÓN DE COLISIONES DE IDs
# ============================================


from pymongo import MongoClient
from datetime import datetime
from typing import Dict, List, Optional, Tuple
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

print(f"📊 Base de datos monolito: {MONOLITO_DB}")
print(f"📊 Base de datos microservicio: {MICROSERVICIO_DB}\n")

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

def generar_siguiente_id(collection, prefijo: str, campo_id: str) -> str:
    """Genera el siguiente ID secuencial con validación"""
    try:
        ultimo = collection.find_one(
            {campo_id: {"$regex": f"^{prefijo}"}},
            sort=[(campo_id, -1)]
        )
        
        if not ultimo:
            numero = 1
        else:
            ultimo_id = ultimo[campo_id]
            if not ultimo_id.startswith(prefijo):
                raise ValueError(f"ID inválido: {ultimo_id}")
            numero = int(ultimo_id.replace(prefijo, "")) + 1
        
        nuevo_id = f"{prefijo}{str(numero).zfill(10)}"
        
        # Verificar que no existe
        existe = collection.find_one({campo_id: nuevo_id})
        if existe:
            raise ValueError(f"ID generado ya existe: {nuevo_id}")
        
        return nuevo_id
    except Exception as e:
        print(f"⚠️ Error generando ID {prefijo}: {e}")
        raise

def generar_siguiente_id_seguro(collection, prefijo: str, campo_id: str, ids_originales_monolito: set) -> str:
    """Genera el siguiente ID secuencial evitando colisiones con IDs originales del monolito"""
    try:
        # 1. Obtener todos los IDs existentes en destino
        ids_destino = set()
        for doc in collection.find({}, {campo_id: 1}):
            if campo_id in doc:
                ids_destino.add(doc[campo_id])
        
        # 2. Combinar con IDs originales del monolito (para evitar colisiones futuras)
        todos_los_ids = ids_destino.union(ids_originales_monolito)
        
        # 3. Encontrar el máximo número entre TODOS los IDs (destino + monolito)
        max_numero = 0
        for id_existente in todos_los_ids:
            if id_existente.startswith(prefijo):
                try:
                    numero = int(id_existente.replace(prefijo, ""))
                    if numero > max_numero:
                        max_numero = numero
                except:
                    continue
        
        # 4. Generar siguiente ID (mayor que el máximo de ambos)
        siguiente_numero = max_numero + 1
        nuevo_id = f"{prefijo}{str(siguiente_numero).zfill(10)}"
        
        # 5. Verificación adicional (no debería ser necesario, pero por seguridad)
        if nuevo_id in todos_los_ids:
            siguiente_numero += 1
            nuevo_id = f"{prefijo}{str(siguiente_numero).zfill(10)}"
        
        return nuevo_id
    except Exception as e:
        print(f"⚠️ Error generando ID {prefijo}: {e}")
        raise

def obtener_fecha_actual() -> str:
    """Retorna fecha actual en formato ISO"""
    return datetime.now().isoformat()

def validar_proyecto(proyecto: dict) -> Tuple[bool, str]:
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
    
    return True, "OK"

def validar_presupuesto(presupuesto: dict) -> Tuple[bool, str]:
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
    
    proyecto_existe = db_microservicio["proyectos"].find_one({
        "id_proyecto": presupuesto['id_proyecto']
    })
    if not proyecto_existe:
        return False, f"Proyecto no existe en destino: {presupuesto['id_proyecto']}"
    
    return True, "OK"

# ============================================
# LIMPIAR COLECCIÓN DE PRESUPUESTOS
# ============================================

def limpiar_presupuestos() -> int:
    """Elimina todos los presupuestos de la base de datos destino"""
    print("=" * 60)
    print("🧹 LIMPIANDO COLECCIÓN DE PRESUPUESTOS")
    print("=" * 60)
    
    coleccion = db_microservicio["presupuestos"]
    
    try:
        cantidad_antes = coleccion.count_documents({})
        print(f"📊 Presupuestos encontrados antes de limpiar: {cantidad_antes}")
        
        if cantidad_antes > 0:
            resultado = coleccion.delete_many({})
            eliminados = resultado.deleted_count
            
            cantidad_despues = coleccion.count_documents({})
            
            if cantidad_despues > 0:
                print(f"⚠️  ADVERTENCIA: Aún quedan {cantidad_despues} presupuestos")
                print("🔄 Intentando eliminar nuevamente...")
                resultado2 = coleccion.delete_many({})
                cantidad_final = coleccion.count_documents({})
                
                if cantidad_final > 0:
                    raise Exception(f"No se pudieron eliminar todos los presupuestos. Quedan {cantidad_final}")
                else:
                    print(f"✅ Eliminación completada en segundo intento")
            else:
                print(f"✅ Eliminados {eliminados} presupuestos correctamente")
            
            cantidad_verificacion = coleccion.count_documents({})
            if cantidad_verificacion != 0:
                raise Exception(f"ERROR: La colección no está vacía. Quedan {cantidad_verificacion} documentos")
            
            print(f"✅ Verificación: Colección vacía ({cantidad_verificacion} documentos)\n")
            return eliminados
        else:
            print("ℹ️  No hay presupuestos para eliminar (colección ya está vacía)")
            print("✅ Verificación: Colección vacía (0 documentos)\n")
            return 0
            
    except Exception as e:
        print(f"❌ Error limpiando presupuestos: {e}")
        import traceback
        traceback.print_exc()
        raise

# ============================================
# VERIFICAR INTEGRIDAD DE DATOS ORIGEN
# ============================================

def verificar_integridad_origen() -> Tuple[bool, List[str]]:
    """Verifica que no haya duplicados o datos inválidos en origen"""
    print("=" * 60)
    print("🔍 VERIFICANDO INTEGRIDAD DE DATOS ORIGEN")
    print("=" * 60)
    
    errores = []
    
    try:
        proyectos = list(db_monolito["proyecto"].find({}, {"id_proyecto": 1}))
        ids_proyectos = [p["id_proyecto"] for p in proyectos]
        ids_unicos = set(ids_proyectos)
        
        if len(ids_proyectos) != len(ids_unicos):
            duplicados = [id for id in ids_proyectos if ids_proyectos.count(id) > 1]
            errores.append(f"Proyectos duplicados: {set(duplicados)}")
        
        print(f"✅ Proyectos verificados: {len(proyectos)}")
    except Exception as e:
        errores.append(f"Error verificando proyectos: {e}")
    
    try:
        presupuestos = list(db_monolito["presupuesto"].find({}, {"id_presupuesto": 1, "id_proyecto": 1}))
        ids_presupuestos = [p["id_presupuesto"] for p in presupuestos]
        ids_unicos = set(ids_presupuestos)
        
        if len(ids_presupuestos) != len(ids_unicos):
            duplicados = [id for id in ids_presupuestos if ids_presupuestos.count(id) > 1]
            errores.append(f"Presupuestos duplicados: {set(duplicados)}")
        
        proyectos_ids = set(ids_proyectos)
        presupuestos_sin_proyecto = [
            p["id_presupuesto"] for p in presupuestos 
            if p.get("id_proyecto") not in proyectos_ids
        ]
        if presupuestos_sin_proyecto:
            errores.append(f"Presupuestos sin proyecto válido: {len(presupuestos_sin_proyecto)}")
        
        print(f"✅ Presupuestos verificados: {len(presupuestos)}")
    except Exception as e:
        errores.append(f"Error verificando presupuestos: {e}")
    
    if errores:
        print(f"\n❌ Errores encontrados: {len(errores)}")
        for error in errores:
            print(f"   - {error}")
        return False, errores
    else:
        print("✅ Integridad verificada: Sin errores\n")
        return True, []

# ============================================
# MIGRACIÓN DE PROYECTOS CON VALIDACIÓN
# ============================================

def migrar_proyectos() -> Tuple[int, int, List[str]]:
    """Migra todos los proyectos del monolito al microservicio"""
    print("=" * 60)
    print("📦 FASE 1: MIGRACIÓN DE PROYECTOS")
    print("=" * 60)
    
    coleccion_origen = db_monolito["proyecto"]
    coleccion_destino = db_microservicio["proyectos"]
    
    proyectos = list(coleccion_origen.find({}))
    total = len(proyectos)
    
    if total == 0:
        print("⚠️ No hay proyectos para migrar")
        return 0, 0, []
    
    print(f"📊 Proyectos encontrados: {total}")
    
    migrados = 0
    errores = 0
    errores_detalle = []
    
    for proyecto in proyectos:
        try:
            id_proyecto = proyecto.get("id_proyecto")
            
            es_valido, mensaje = validar_proyecto(proyecto)
            if not es_valido:
                errores += 1
                errores_detalle.append(f"Proyecto {id_proyecto}: {mensaje}")
                continue
            
            existe = coleccion_destino.find_one({"id_proyecto": id_proyecto})
            if existe:
                print(f"⏭️  Proyecto {id_proyecto} ya existe, omitiendo...")
                continue
            
            proyecto_destino = {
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
            
            resultado = coleccion_destino.insert_one(proyecto_destino)
            if not resultado.inserted_id:
                raise Exception("No se pudo insertar el proyecto")
            
            verificado = coleccion_destino.find_one({"id_proyecto": id_proyecto})
            if not verificado:
                raise Exception("Proyecto no encontrado después de insertar")
            
            migrados += 1
            
            if migrados % 10 == 0:
                print(f"  ✅ Migrados: {migrados}/{total}")
                
        except Exception as e:
            errores += 1
            error_msg = f"Proyecto {proyecto.get('id_proyecto', 'N/A')}: {str(e)}"
            errores_detalle.append(error_msg)
            print(f"❌ {error_msg}")
    
    print(f"\n✅ Proyectos migrados: {migrados}")
    print(f"❌ Errores: {errores}")
    print(f"📊 Total procesados: {total}\n")
    
    return migrados, errores, errores_detalle

# ============================================
# MIGRACIÓN DE PRESUPUESTOS CON VALIDACIÓN Y PREVENCIÓN DE COLISIONES
# ============================================

def migrar_presupuestos() -> Tuple[int, int, List[str]]:
    """Migra presupuestos creando estructura padre/hijo en fase BORRADOR para que pasen por todas las fases desde el inicio"""
    print("=" * 60)
    print("💰 FASE 2: MIGRACIÓN DE PRESUPUESTOS")
    print("=" * 60)
    
    coleccion_presupuestos_origen = db_monolito["presupuesto"]
    coleccion_presupuestos_destino = db_microservicio["presupuestos"]
    
    # ✅ VERIFICACIÓN: Asegurar que la colección está vacía
    cantidad_antes = coleccion_presupuestos_destino.count_documents({})
    if cantidad_antes > 0:
        print(f"⚠️  ADVERTENCIA: La colección tiene {cantidad_antes} presupuestos")
        print("🔄 Limpiando nuevamente...")
        limpiar_presupuestos()
        cantidad_despues = coleccion_presupuestos_destino.count_documents({})
        if cantidad_despues > 0:
            raise Exception(f"ERROR: No se pudo limpiar la colección. Quedan {cantidad_despues} documentos")
    
    presupuestos = list(coleccion_presupuestos_origen.find({}))
    total = len(presupuestos)
    
    if total == 0:
        print("⚠️ No hay presupuestos para migrar")
        return 0, 0, []
    
    print(f"📊 Presupuestos encontrados: {total}")
    
    # ✅ NUEVO: Obtener todos los IDs originales del monolito para evitar colisiones
    ids_originales_monolito = set()
    for presupuesto in presupuestos:
        id_original = presupuesto.get("id_presupuesto")
        if id_original:
            ids_originales_monolito.add(id_original)
    
    print(f"📋 IDs originales del monolito: {len(ids_originales_monolito)}")
    if len(ids_originales_monolito) > 0:
        max_id_original = max([int(id.replace("PTO", "")) for id in ids_originales_monolito if id.startswith("PTO")])
        print(f"📋 Máximo ID original: PTO{str(max_id_original).zfill(10)}")
        print(f"📋 Los hijos se generarán a partir de: PTO{str(max_id_original + 1).zfill(10)}\n")
    
    migrados_padres = 0
    migrados_hijos = 0
    errores = 0
    omitidos = 0
    errores_detalle = []
    
    for presupuesto in presupuestos:
        try:
            id_presupuesto_original = presupuesto.get("id_presupuesto")
            
            es_valido, mensaje = validar_presupuesto(presupuesto)
            if not es_valido:
                errores += 1
                errores_detalle.append(f"Presupuesto {id_presupuesto_original}: {mensaje}")
                continue
            
            # ✅ VERIFICACIÓN: Verificar si existe
            existe_cualquiera = coleccion_presupuestos_destino.find_one({
                "id_presupuesto": id_presupuesto_original
            })
            
            if existe_cualquiera:
                print(f"❌ ERROR: Presupuesto {id_presupuesto_original} existe pero debería estar vacío")
                print(f"   Esto indica que la limpieza no funcionó correctamente")
                errores += 1
                errores_detalle.append(f"Presupuesto {id_presupuesto_original}: Existe en destino (limpieza falló)")
                continue
            
            # Generar id_grupo_version
            try:
                id_grupo_version = generar_siguiente_id(
                    coleccion_presupuestos_destino,
                    "GRP",
                    "id_grupo_version"
                )
            except Exception as e:
                errores += 1
                errores_detalle.append(f"Presupuesto {id_presupuesto_original}: Error generando GRP - {e}")
                continue
            
            # CREAR PRESUPUESTO PADRE
            presupuesto_padre = {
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
            
            resultado_padre = coleccion_presupuestos_destino.insert_one(presupuesto_padre)
            if not resultado_padre.inserted_id:
                raise Exception("No se pudo insertar el presupuesto padre")
            
            padre_verificado = coleccion_presupuestos_destino.find_one({
                "id_presupuesto": id_presupuesto_original
            })
            if not padre_verificado:
                raise Exception("Presupuesto padre no encontrado después de insertar")
            
            migrados_padres += 1
            
            # CREAR PRESUPUESTO HIJO v1
            try:
                # ✅ CORRECCIÓN: Usar función segura que evita colisiones
                id_presupuesto_hijo = generar_siguiente_id_seguro(
                    coleccion_presupuestos_destino,
                    "PTO",
                    "id_presupuesto",
                    ids_originales_monolito  # Pasar IDs originales para evitar colisiones
                )
            except Exception as e:
                coleccion_presupuestos_destino.delete_one({"id_presupuesto": id_presupuesto_original})
                errores += 1
                errores_detalle.append(f"Presupuesto {id_presupuesto_original}: Error generando hijo - {e}")
                migrados_padres -= 1
                continue
            
            presupuesto_hijo = {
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
            
            resultado_hijo = coleccion_presupuestos_destino.insert_one(presupuesto_hijo)
            if not resultado_hijo.inserted_id:
                coleccion_presupuestos_destino.delete_one({"id_presupuesto": id_presupuesto_original})
                raise Exception("No se pudo insertar el presupuesto hijo")
            
            hijo_verificado = coleccion_presupuestos_destino.find_one({
                "id_presupuesto": id_presupuesto_hijo
            })
            if not hijo_verificado:
                coleccion_presupuestos_destino.delete_one({"id_presupuesto": id_presupuesto_original})
                raise Exception("Presupuesto hijo no encontrado después de insertar")
            
            migrados_hijos += 1
            
            # NOTA: No se actualiza id_presupuesto_meta_vigente porque el presupuesto está en fase BORRADOR
            # y debe pasar por todas las fases (BORRADOR -> LICITACION -> CONTRACTUAL -> META) desde el inicio
            
            if (migrados_padres + migrados_hijos) % 10 == 0:
                print(f"  ✅ Migrados: {migrados_padres} padres, {migrados_hijos} hijos")
                
        except Exception as e:
            errores += 1
            error_msg = f"Presupuesto {presupuesto.get('id_presupuesto', 'N/A')}: {str(e)}"
            errores_detalle.append(error_msg)
            print(f"❌ {error_msg}")
    
    print(f"\n✅ Presupuestos padre migrados: {migrados_padres}")
    print(f"✅ Presupuestos hijo v1 migrados: {migrados_hijos}")
    print(f"⏭️  Omitidos: {omitidos}")
    print(f"❌ Errores: {errores}")
    print(f"📊 Total procesados: {total}\n")
    
    return migrados_padres + migrados_hijos, errores, errores_detalle

# ============================================
# VERIFICAR INTEGRIDAD FINAL
# ============================================

def verificar_integridad_final() -> Tuple[bool, List[str]]:
    """Verifica la integridad de los datos migrados"""
    print("=" * 60)
    print("🔍 VERIFICANDO INTEGRIDAD FINAL")
    print("=" * 60)
    
    errores = []
    
    try:
        padres = list(db_microservicio["presupuestos"].find({
            "es_padre": True
        }))
        
        for padre in padres:
            id_presupuesto = padre["id_presupuesto"]
            hijo = db_microservicio["presupuestos"].find_one({
                "id_presupuesto_base": id_presupuesto,
                "version": 1
            })
            
            if not hijo:
                errores.append(f"Padre {id_presupuesto} no tiene hijo v1")
            # NOTA: id_presupuesto_meta_vigente solo se establece cuando el presupuesto está en fase META
            # Los presupuestos migrados están en fase BORRADOR, por lo que este campo será None
            elif padre.get("fase") == "META" and padre.get("id_presupuesto_meta_vigente") != hijo["id_presupuesto"]:
                errores.append(f"Padre {id_presupuesto} tiene referencia incorrecta al hijo")
        
        hijos = list(db_microservicio["presupuestos"].find({
            "es_padre": False,
            "version": 1
        }))
        
        for hijo in hijos:
            id_padre = hijo.get("id_presupuesto_base")
            if not id_padre:
                errores.append(f"Hijo {hijo['id_presupuesto']} no tiene referencia al padre")
            else:
                padre = db_microservicio["presupuestos"].find_one({
                    "id_presupuesto": id_padre,
                    "es_padre": True
                })
                if not padre:
                    errores.append(f"Hijo {hijo['id_presupuesto']} referencia padre inexistente: {id_padre}")
        
        print(f"✅ Padres verificados: {len(padres)}")
        print(f"✅ Hijos verificados: {len(hijos)}")
        
    except Exception as e:
        errores.append(f"Error en verificación: {e}")
    
    if errores:
        print(f"\n❌ Errores encontrados: {len(errores)}")
        for error in errores[:10]:
            print(f"   - {error}")
        return False, errores
    else:
        print("✅ Integridad verificada: Sin errores\n")
        return True, []

# ============================================
# EJECUCIÓN PRINCIPAL
# ============================================

def main():
    print("\n" + "=" * 60)
    print("🚀 INICIANDO MIGRACIÓN ROBUSTA")
    print("=" * 60 + "\n")
    
    inicio = datetime.now()
    errores_totales = []
    
    try:
        # 1. Verificar integridad de datos origen
        es_valido, errores_origen = verificar_integridad_origen()
        if not es_valido:
            print("❌ ERROR: Datos origen tienen problemas. Abortando migración.")
            errores_totales.extend(errores_origen)
            return
        
        # 2. Limpiar presupuestos antes de migrar
        print("⚠️  IMPORTANTE: Limpiando colección de presupuestos...")
        limpiar_presupuestos()
        
        cantidad_final = db_microservicio["presupuestos"].count_documents({})
        if cantidad_final > 0:
            raise Exception(f"ERROR CRÍTICO: La colección no está vacía después de limpiar. Quedan {cantidad_final} documentos")
        
        # 3. Migrar proyectos
        proyectos_migrados, errores_proyectos, errores_proyectos_detalle = migrar_proyectos()
        errores_totales.extend(errores_proyectos_detalle)
        
        # 4. Migrar presupuestos
        presupuestos_migrados, errores_presupuestos, errores_presupuestos_detalle = migrar_presupuestos()
        errores_totales.extend(errores_presupuestos_detalle)
        
        # 5. Verificar integridad final
        integridad_ok, errores_integridad = verificar_integridad_final()
        errores_totales.extend(errores_integridad)
        
        fin = datetime.now()
        duracion = (fin - inicio).total_seconds()
        
        # Reporte final
        print("=" * 60)
        print("📊 REPORTE FINAL")
        print("=" * 60)
        print(f"✅ Proyectos migrados: {proyectos_migrados}")
        print(f"✅ Presupuestos migrados: {presupuestos_migrados}")
        print(f"❌ Errores totales: {len(errores_totales)}")
        print(f"⏱️  Tiempo total: {duracion:.2f} segundos")
        
        if errores_totales:
            print(f"\n⚠️  DETALLES DE ERRORES ({len(errores_totales)}):")
            for i, error in enumerate(errores_totales[:20], 1):
                print(f"   {i}. {error}")
            if len(errores_totales) > 20:
                print(f"   ... y {len(errores_totales) - 20} más")
        
        if integridad_ok and len(errores_totales) == 0:
            print("\n✅ MIGRACIÓN COMPLETADA SIN ERRORES")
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