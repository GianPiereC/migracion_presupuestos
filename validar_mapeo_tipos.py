# ============================================
# SCRIPT DE VALIDACIÓN COMPLETA DE MAPEO DE RECURSOS
# Muestra todos los recursos y cómo se mapean según la lógica del script principal
# ============================================

from pymongo import MongoClient
from bson import ObjectId
import json

# ============================================
# CONFIGURACIÓN
# ============================================

MONOLITO_URI = "mongodb+srv://rramos:i6ayjanM0U7KyGwa@cluster0.xinqt.mongodb.net/inacons2?retryWrites=true&w=majority"

def extraer_nombre_db(uri: str) -> str:
    """Extrae el nombre de la base de datos de la URI"""
    try:
        from urllib.parse import urlparse
        parsed = urlparse(uri)
        path = parsed.path.strip('/')
        if '?' in path:
            path = path.split('?')[0]
        return path if path else 'test'
    except Exception as e:
        print(f"Error extrayendo nombre de DB: {e}")
        return 'test'

MONOLITO_DB = extraer_nombre_db(MONOLITO_URI)

print("VALIDACION COMPLETA DE MAPEO DE RECURSOS")
print("=" * 80)
print(f"Base de datos: {MONOLITO_DB}")
print(f"FORMATO: NOMBRE_RECURSO | CODIGO_RECURSO | ID_TIPO_COSTO | TIPO_MAPEADO")
print("=" * 80)

# ============================================
# CONEXION
# ============================================

try:
    cliente = MongoClient(MONOLITO_URI, serverSelectionTimeoutMS=5000)
    db = cliente[MONOLITO_DB]
    cliente.admin.command('ping')
    print("Conexion exitosa\n")
except Exception as e:
    print(f"Error de conexion: {e}")
    exit(1)

# ============================================
# FUNCIONES DE MAPEO (COPIADAS DEL SCRIPT PRINCIPAL)
# ============================================

def mapear_tipo_recurso(nombre: str, codigo: str) -> str:
    """Replica EXACTAMENTE la lógica de mapeo del script apus_precios_generar_json.py"""
    nombre = nombre.upper().strip()
    codigo = codigo.upper().strip()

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

    return tipo_recurso

# ============================================
# CARGA DE DATOS
# ============================================

print("Cargando tipos de costo recurso...")
tipos_costo = list(db["tipo_costo_recurso"].find({}))
mapa_tipos = {str(t['_id']): t for t in tipos_costo}
print(f"Cargados {len(tipos_costo)} tipos de costo recurso\n")

print("REVISANDO TODOS LOS TIPOS DE COSTO RECURSO:")
print("-" * 80)
for tipo in tipos_costo:
    tipo_id = str(tipo.get("_id"))
    nombre = tipo.get("nombre", "").upper().strip()
    codigo = tipo.get("codigo", "").upper().strip()

    # Verificar cómo se mapea
    tipo_mapeado = mapear_tipo_recurso(nombre, codigo)

    # Verificar si debería ser diferente
    problema = ""
    if nombre == "MATERIALES" and tipo_mapeado == "MATERIAL":
        problema = "[OK - CORRECTO]"
    elif nombre == "EQUIPO" and tipo_mapeado == "EQUIPO":
        problema = "[OK - CORRECTO]"
    elif nombre == "SUB-PARTIDAS" and tipo_mapeado == "SUBCONTRATO":
        problema = "[OK - CORRECTO]"
    elif nombre == "SUB-CONTRATOS" and tipo_mapeado == "SUBCONTRATO":
        problema = "[OK - CORRECTO]"
    elif nombre == "MANO DE OBRA" and tipo_mapeado == "MANO_OBRA":
        problema = "[OK - CORRECTO]"
    elif nombre == "OTROS" and tipo_mapeado == "MATERIAL":
        problema = "[OK - POR DEFECTO]"
    else:
        problema = "[REVISAR - POSIBLE ERROR]"

    print(f"{tipo_id} | {nombre:<15} | {codigo:<5} | {tipo_mapeado:<12} | {problema}")

print(f"\nTOTAL: {len(tipos_costo)} tipos de costo recurso\n")

print("Cargando recursos...")
recursos = list(db["recursos"].find({}).limit(100))  # Mostrar al menos 100
print(f"Analizando {len(recursos)} recursos (limitado a 100 para mostrar)\n")

# BÚSQUEDA ESPECÍFICA DEL RECURSO CON ID DADO
id_buscado = "67b0c9ee1f4f9ce9cb09b096"
print(f"Buscando recurso específico con _id: {id_buscado}")
recurso_especifico = db["recursos"].find_one({"_id": ObjectId(id_buscado)})
if recurso_especifico:
    print(f"[ENCONTRADO] {recurso_especifico.get('descripcion', 'SIN DESCRIPCION')}")
    print(f"  Codigo: {recurso_especifico.get('codigo')}")
    print(f"  ID Tipo Costo: {recurso_especifico.get('tipo_costo_recurso_id')}")
    print(f"  Recurso ID: {recurso_especifico.get('recurso_id')}")

    # Aplicar la lógica de mapeo a este recurso específico
    tipo_info = mapa_tipos.get(recurso_especifico.get('tipo_costo_recurso_id', ''), {})
    nombre_tipo_costo = tipo_info.get("nombre", "TIPO_DESCONOCIDO")
    codigo_tipo_costo = tipo_info.get("codigo", "N/A")
    tipo_mapeado = mapear_tipo_recurso(nombre_tipo_costo, codigo_tipo_costo)

    # Aplicar corrección si es necesario
    if recurso_especifico.get('tipo_costo_recurso_id') == "670ee0b8226d77acef760957":
        tipo_mapeado = "EQUIPO"

    print(f"  -> Tipo mapeado: {tipo_mapeado}")
else:
    print(f"[NO ENCONTRADO] Recurso con _id {id_buscado}")

print()

# ============================================
# ANÁLISIS COMPLETO DE MAPEO
# ============================================

print("=" * 140)
print("MAPEO COMPLETO DE RECURSOS:")
print("=" * 140)
print("NOMBRE_RECURSO".ljust(25) + " | " + "CODIGO".ljust(10) + " | " + "ID_TIPO_COSTO".ljust(25) + " | " + "TIPO_MAPEADO")
print("-" * 140)

recursos_analizados = 0
recursos_corregidos = 0

for recurso in recursos:
    recurso_id = recurso.get("recurso_id", "N/A")
    descripcion = recurso.get("descripcion", "SIN_DESCRIPCION").strip()
    codigo_recurso = recurso.get("codigo", "N/A")
    tipo_costo_recurso_id = recurso.get("tipo_costo_recurso_id", "")

    # Obtener info del tipo costo recurso
    tipo_info = mapa_tipos.get(tipo_costo_recurso_id, {})
    nombre_tipo_costo = tipo_info.get("nombre", "TIPO_DESCONOCIDO")
    codigo_tipo_costo = tipo_info.get("codigo", "N/A")

    # Aplicar lógica de mapeo del script principal
    tipo_mapeado = mapear_tipo_recurso(nombre_tipo_costo, codigo_tipo_costo)

    # Aplicar CORRECCIÓN ESPECÍFICA (igual que en el script principal)
    if tipo_costo_recurso_id == "670ee0b8226d77acef760957":
        tipo_mapeado = "EQUIPO"
        recursos_corregidos += 1

    # Mostrar en formato tabla (mejor manejo de nombres largos)
    if len(descripcion) > 25:
        nombre_corto = descripcion[:22] + "..."
    else:
        nombre_corto = descripcion
    print(f"{nombre_corto:<25} | {codigo_recurso:<10} | {tipo_costo_recurso_id:<25} | {tipo_mapeado}")

    recursos_analizados += 1

print("-" * 140)
print(f"TOTAL RECURSOS ANALIZADOS: {recursos_analizados}")
print(f"RECURSOS CON CORRECCION ESPECIFICA: {recursos_corregidos}")
print(f"TIPOS DE COSTO DIFERENTES ENCONTRADOS: {len(set([r.get('tipo_costo_recurso_id', '') for r in recursos]))}")

# ============================================
# RESUMEN POR TIPO
# ============================================

print("\n" + "=" * 80)
print("ANALISIS: POR QUE SE MAPEAN COMO MATERIAL?")
print("=" * 80)

print("Buscando recursos que podrian estar mal mapeados...")
recursos_sospechosos = []

for recurso in recursos:
    descripcion = recurso.get("descripcion", "").upper().strip()
    tipo_costo_recurso_id = recurso.get("tipo_costo_recurso_id", "")
    tipo_info = mapa_tipos.get(tipo_costo_recurso_id, {})
    nombre_tipo_costo = tipo_info.get("nombre", "DESCONOCIDO")
    codigo_tipo_costo = tipo_info.get("codigo", "N/A")

    tipo_mapeado = mapear_tipo_recurso(nombre_tipo_costo, codigo_tipo_costo)
    if tipo_costo_recurso_id == "670ee0b8226d77acef760957":
        tipo_mapeado = "EQUIPO"

    # Verificar si el nombre del recurso sugiere un tipo diferente
    es_sospechoso = False
    razon = ""

    # Si se mapea como MATERIAL pero el nombre sugiere otra cosa
    if tipo_mapeado == "MATERIAL":
        if any(palabra in descripcion for palabra in ["EQUIPO", "MAQUINA", "HERRAMIENTA", "VEHICULO", "TRACTOR"]):
            es_sospechoso = True
            razon = "NOMBRE SUGIERE EQUIPO"
        elif any(palabra in descripcion for palabra in ["MANO", "OBRA", "PERSONAL", "OPERARIO", "TRABAJADOR"]):
            es_sospechoso = True
            razon = "NOMBRE SUGIERE MANO OBRA"
        elif any(palabra in descripcion for palabra in ["SUBCONTRATO", "SUBCONTRATISTA", "TERCERIZADO"]):
            es_sospechoso = True
            razon = "NOMBRE SUGIERE SUBCONTRATO"

    if es_sospechoso:
        recursos_sospechosos.append({
            "descripcion": recurso.get("descripcion", ""),
            "codigo": recurso.get("codigo", ""),
            "tipo_actual": tipo_mapeado,
            "tipo_costo": nombre_tipo_costo,
            "razon": razon
        })

if recursos_sospechosos:
    print(f"\nENCONTRADOS {len(recursos_sospechosos)} RECURSOS SOSPECHOSOS:")
    print("-" * 100)
    for i, rec in enumerate(recursos_sospechosos[:10], 1):  # Mostrar primeros 10
        print(f"{i}. {rec['descripcion'][:50]:<50} | {rec['codigo']:<10} | {rec['tipo_actual']:<10} | {rec['razon']}")
    if len(recursos_sospechosos) > 10:
        print(f"   ... y {len(recursos_sospechosos) - 10} más")
else:
    print("No se encontraron recursos sospechosos en la muestra.")

print("\n" + "=" * 80)
print("RESUMEN POR TIPO DE RECURSO MAPEADO:")
print("=" * 80)

conteo_tipos = {}
for recurso in recursos:
    tipo_costo_recurso_id = recurso.get("tipo_costo_recurso_id", "")
    tipo_info = mapa_tipos.get(tipo_costo_recurso_id, {})
    nombre_tipo_costo = tipo_info.get("nombre", "DESCONOCIDO")

    tipo_mapeado = mapear_tipo_recurso(nombre_tipo_costo, tipo_info.get("codigo", ""))
    if tipo_costo_recurso_id == "670ee0b8226d77acef760957":
        tipo_mapeado = "EQUIPO"

    if tipo_mapeado not in conteo_tipos:
        conteo_tipos[tipo_mapeado] = 0
    conteo_tipos[tipo_mapeado] += 1

for tipo, cantidad in sorted(conteo_tipos.items()):
    print(f"{tipo:<15}: {cantidad} recursos")

# ============================================
# LIMPIEZA
# ============================================

cliente.close()
print("\nValidacion completada.")