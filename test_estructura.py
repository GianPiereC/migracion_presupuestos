# ============================================
# SCRIPT DE PRUEBA: VISUALIZACIÓN DE ESTRUCTURA
# Lee títulos del monolito y muestra estructura jerárquica en ASCII
# NO GUARDA EN BD - Solo para verificar antes de migrar
# ============================================

from pymongo import MongoClient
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

# ============================================
# CONFIGURACIÓN DE PRUEBA
# ============================================
# Para probar con un solo presupuesto, especifica el ID:
# ID_PRESUPUESTO_PRUEBA = "PTO0000000108"
# Para procesar TODOS los presupuestos, deja vacío:
ID_PRESUPUESTO_PRUEBA = ""  # Vacío = procesar todos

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
        
        # Es huérfano SOLO si tiene padre pero el padre no existe
        es_huerfano = (
            id_titulo_padre is not None and 
            id_titulo_padre not in elementos_existentes
        )
        
        if es_huerfano:
            elementos_huerfanos.append(elemento)
        else:
            elementos_con_padre.append(elemento)
    
    return elementos_con_padre, elementos_huerfanos

def construir_arbol_jerarquico(elementos: List[Dict]) -> Dict:
    """
    Construye un árbol jerárquico en memoria a partir de los elementos
    Retorna: {id_elemento: {elemento, hijos: []}}
    """
    # Crear mapa de todos los elementos
    mapa_elementos = {e["id_titulo"]: e for e in elementos}
    
    # Crear estructura de árbol
    arbol = {}
    raices = []
    
    # Inicializar todos los elementos en el árbol
    for elemento in elementos:
        arbol[elemento["id_titulo"]] = {
            "elemento": elemento,
            "hijos": []
        }
    
    # Construir relaciones padre-hijo
    for elemento in elementos:
        id_padre = elemento.get("id_titulo_padre")
        
        if id_padre is None:
            # Es raíz
            raices.append(elemento["id_titulo"])
        else:
            # Tiene padre - agregar como hijo
            if id_padre in arbol:
                arbol[id_padre]["hijos"].append(elemento["id_titulo"])
            else:
                # Padre no existe - es huérfano (pero ya fue filtrado)
                pass
    
    # Función recursiva para reordenar por hermanos (orden empieza en 1 para cada grupo)
    def reordenar_hermanos(id_elemento: str, orden_base: int = 1):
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
            nuevo_orden = orden_base + i
            arbol[id_hijo]["elemento"]["orden_nuevo"] = nuevo_orden
            # Recursivamente reordenar los hijos de este hijo (empezando desde 1)
            reordenar_hermanos(id_hijo, 1)
    
    # Ordenar raíces por orden original
    raices.sort(key=lambda id_raiz: arbol[id_raiz]["elemento"].get("orden", 0))
    
    # Reordenar todos los niveles (orden por hermanos, empezando desde 1)
    for i, id_raiz in enumerate(raices):
        arbol[id_raiz]["elemento"]["orden_nuevo"] = i + 1
        reordenar_hermanos(id_raiz, 1)
    
    # Función recursiva para calcular numero_item dinámicamente (formato 1.1.1 SIN ceros)
    def calcular_numero_item(id_elemento: str, numero_padre: str = "") -> str:
        """Calcula numero_item dinámicamente basado en la jerarquía y orden_nuevo"""
        if id_elemento not in arbol:
            return ""
        
        elemento = arbol[id_elemento]["elemento"]
        orden_nuevo = elemento.get("orden_nuevo", elemento.get("orden", 1))
        
        # Formatear SIN ceros a la izquierda (1, 2, etc.)
        numero_secuencia = str(orden_nuevo)
        
        if numero_padre:
            # Tiene padre: concatenar
            numero_item = f"{numero_padre}.{numero_secuencia}"
        else:
            # Es raíz: solo el número
            numero_item = numero_secuencia
        
        # Guardar numero_item calculado
        elemento["numero_item_nuevo"] = numero_item
        
        # Calcular para hijos recursivamente
        hijos = arbol[id_elemento]["hijos"]
        # Ordenar hijos por orden_nuevo
        hijos_ordenados = sorted(hijos, key=lambda id_hijo: arbol[id_hijo]["elemento"].get("orden_nuevo", 0))
        
        for id_hijo in hijos_ordenados:
            calcular_numero_item(id_hijo, numero_item)
    
    # Calcular numero_item para todas las raíces
    for id_raiz in raices:
        calcular_numero_item(id_raiz, "")
    
    return {"arbol": arbol, "raices": raices}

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
        nodo = arbol[id_nodo]
        elemento = nodo["elemento"]
        
        # Obtener datos
        item_original = elemento.get("item", "")  # Item original del monolito (solo referencia)
        numero_item_nuevo = elemento.get("numero_item_nuevo", item_original)  # Item dinámico calculado
        orden_original = elemento.get("orden", 0)
        orden_nuevo = elemento.get("orden_nuevo", orden_original)  # Usar orden_nuevo (por hermanos)
        tipo = elemento.get("tipo", "")
        descripcion = obtener_primeras_palabras(elemento.get("descripcion", ""), 3)
        
        # Construir línea con indentación
        simbolo = "└── " if es_ultimo else "├── "
        # Mostrar numero_item_nuevo (dinámico) y orden_nuevo (por hermanos) - estos son los que se guardarán
        linea = f"{prefijo}{simbolo}{numero_item_nuevo:<15} {str(orden_nuevo):<12} {tipo:<10} {descripcion:<50}"
        resultado.append(linea)
        
        # Procesar hijos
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
# FUNCIÓN PRINCIPAL
# ============================================

def procesar_presupuesto(id_presupuesto: str) -> Dict:
    """Procesa un presupuesto y retorna estadísticas"""
    resultado = {
        "id_presupuesto": id_presupuesto,
        "total": 0,
        "titulos": 0,
        "partidas": 0,
        "con_padre": 0,
        "huerfanos": 0,
        "raices": 0,
        "error": None
    }
    
    try:
        # 1. Obtener presupuesto padre y hijo activo
        presupuesto_padre = db_microservicio["presupuestos"].find_one({
            "id_presupuesto": id_presupuesto,
            "es_padre": True
        })
        
        if not presupuesto_padre:
            resultado["error"] = f"No se encontró presupuesto padre {id_presupuesto}"
            return resultado
        
        id_presupuesto_hijo = presupuesto_padre.get("id_presupuesto_meta_vigente")
        if not id_presupuesto_hijo:
            resultado["error"] = f"Presupuesto padre {id_presupuesto} no tiene hijo activo"
            return resultado
        
        # 2. Obtener todos los títulos/partidas del monolito
        titulos_presupuesto = list(db_monolito["titulo"].find({
            "id_presupuesto": id_presupuesto
        }))
        
        if not titulos_presupuesto:
            resultado["error"] = f"No hay títulos/partidas en el monolito"
            return resultado
        
        resultado["total"] = len(titulos_presupuesto)
        resultado["titulos"] = sum(1 for e in titulos_presupuesto if e.get("tipo") == "TITULO")
        resultado["partidas"] = sum(1 for e in titulos_presupuesto if e.get("tipo") == "PARTIDA")
        
        # 3. Identificar huérfanos
        elementos_con_padre, elementos_huerfanos = identificar_huerfanos(titulos_presupuesto)
        resultado["con_padre"] = len(elementos_con_padre)
        resultado["huerfanos"] = len(elementos_huerfanos)
        
        # 4. Construir árbol básico
        arbol_data_temp = construir_arbol_jerarquico(elementos_con_padre)
        num_raices_existentes = len(arbol_data_temp['raices'])
        
        # 5. Si hay huérfanos, agregarlos al árbol
        elementos_para_arbol = elementos_con_padre.copy()
        if elementos_huerfanos:
            primer_huerfano = elementos_huerfanos[0]
            item_original = primer_huerfano.get('item', '')
            descripcion_original = primer_huerfano.get('descripcion', 'Sin descripción')
            
            titulo_raiz_huerfanos = {
                "id_titulo": "TITULO_RAIZ_HUERFANOS",
                "id_titulo_padre": None,
                "tipo": "TITULO",
                "item": str(num_raices_existentes + 1),
                "descripcion": f"(item anterior {item_original}) - {descripcion_original}",
                "orden": 999999,
                "nivel": 1,
                "parcial": sum(h.get("parcial", 0) for h in elementos_huerfanos)
            }
            
            elementos_para_arbol.append(titulo_raiz_huerfanos)
            for huerfano in elementos_huerfanos:
                huerfano["id_titulo_padre"] = "TITULO_RAIZ_HUERFANOS"
                elementos_para_arbol.append(huerfano)
        
        # 6. Construir árbol completo
        arbol_data = construir_arbol_jerarquico(elementos_para_arbol)
        resultado["raices"] = len(arbol_data['raices'])
        
    except Exception as e:
        resultado["error"] = str(e)
    
    return resultado

def main():
    print("\n" + "=" * 100)
    print("🧪 VERIFICACIÓN DE ESTRUCTURA JERÁRQUICA - TODOS LOS PRESUPUESTOS")
    print("=" * 100 + "\n")
    
    try:
        # 1. Obtener todos los presupuestos padre migrados
        presupuestos_padre = list(db_microservicio["presupuestos"].find({
            "es_padre": True
        }, {"id_presupuesto": 1, "id_presupuesto_meta_vigente": 1}))
        
        if not presupuestos_padre:
            print("❌ No se encontraron presupuestos padre migrados")
            return
        
        # 2. Filtrar por ID_PRESUPUESTO_PRUEBA si está definido
        if ID_PRESUPUESTO_PRUEBA:
            presupuestos_padre = [p for p in presupuestos_padre if p["id_presupuesto"] == ID_PRESUPUESTO_PRUEBA]
            if not presupuestos_padre:
                print(f"❌ No se encontró presupuesto {ID_PRESUPUESTO_PRUEBA}")
                return
            print(f"🧪 MODO PRUEBA: Procesando solo presupuesto {ID_PRESUPUESTO_PRUEBA}\n")
        else:
            print(f"📋 Procesando TODOS los presupuestos: {len(presupuestos_padre)}\n")
        
        # 3. Procesar cada presupuesto
        total_presupuestos = 0
        total_titulos = 0
        total_partidas = 0
        total_huerfanos = 0
        presupuestos_con_errores = []
        presupuestos_con_huerfanos = []
        
        for presupuesto in presupuestos_padre:
            id_presupuesto = presupuesto["id_presupuesto"]
            resultado = procesar_presupuesto(id_presupuesto)
            
            total_presupuestos += 1
            
            if resultado["error"]:
                print(f"❌ Presupuesto '{id_presupuesto}': {resultado['error']}")
                presupuestos_con_errores.append(id_presupuesto)
            else:
                # Log simple: Presupuesto "X" con Y títulos, Z partidas, todo tiene padres
                if resultado["huerfanos"] > 0:
                    print(f"⚠️  Presupuesto '{id_presupuesto}': {resultado['titulos']} títulos, {resultado['partidas']} partidas, {resultado['huerfanos']} huérfanos (se agruparán en título raíz)")
                    presupuestos_con_huerfanos.append(id_presupuesto)
                else:
                    print(f"✅ Presupuesto '{id_presupuesto}': {resultado['titulos']} títulos, {resultado['partidas']} partidas, todo tiene padres y se considera en estructura")
                
                total_titulos += resultado["titulos"]
                total_partidas += resultado["partidas"]
                total_huerfanos += resultado["huerfanos"]
        
        # 4. Resumen final
        print("\n" + "=" * 100)
        print("📊 RESUMEN FINAL")
        print("=" * 100)
        print(f"✅ Presupuestos procesados: {total_presupuestos}")
        print(f"📋 Total títulos: {total_titulos}")
        print(f"📋 Total partidas: {total_partidas}")
        print(f"⚠️  Total huérfanos encontrados: {total_huerfanos}")
        print(f"❌ Presupuestos con errores: {len(presupuestos_con_errores)}")
        print(f"⚠️  Presupuestos con huérfanos: {len(presupuestos_con_huerfanos)}")
        
        if presupuestos_con_errores:
            print(f"\n❌ Presupuestos con errores:")
            for pto in presupuestos_con_errores:
                print(f"   - {pto}")
        
        if presupuestos_con_huerfanos:
            print(f"\n⚠️  Presupuestos con huérfanos (se crearán títulos raíz):")
            for pto in presupuestos_con_huerfanos:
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

