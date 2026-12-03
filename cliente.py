"""Cliente TCP: pide al servidor y muestra el resultado igual que peliculas.py."""
import json
import sys
from socket import socket, AF_INET, SOCK_STREAM

HOST = sys.argv[1] if len(sys.argv) > 1 else "localhost"
PUERTO = 10000
DETALLE = 10


def texto_filmaffinity(fa):
    """Muestra la nota solo si la película encontrada coincide en año."""
    if not fa:
        return "no disponible"
    if fa["anyo_ok"]:
        return fa["nota"]
    return "no verificada (el año no coincide, puede ser otra película)"


def enviar(peticion):
    s = socket(AF_INET, SOCK_STREAM)
    s.connect((HOST, PUERTO))
    s.sendall(peticion.encode())
    datos = b""
    while True:                      
        trozo = s.recv(4096)
        if not trozo:
            break
        datos += trozo
    s.close()
    return json.loads(datos.decode())


def main():
    print("Buscar por:  1) título   2) género   3) director")
    modo = {"1": "titulo", "2": "genero", "3": "director"}.get(input("Opción: ").strip())
    if modo is None:
        print("Opción no válida.")
        return
    texto = input("Texto a buscar: ").strip().replace(";", " ")

    print("\nEnviando petición al servidor...")
    r = enviar(f"BUSCAR;{modo};{texto}")
    if not r["ok"]:
        print("Error del servidor:", r["error"])
        return

    print(f"\nTMDb devuelve {r['total_tmdb']} películas.")
    print("\n=== ANTES DEL FILTRADO (5 primeros registros, tal como llegan) ===")
    for b in r["antes"]:
        print(f"  {b['titulo']}: TMDb={b['nota_tmdb']!r} ({b['votos_tmdb']!r} votos) | "
              f"IMDb={b['nota_imdb']!r} ({b['votos_imdb']!r} votos)")
    ranking = r["ranking"]
    print(f"\n=== DESPUÉS DEL FILTRADO: {r['total_brutas']} -> {len(ranking)} películas ===")
    for motivo, cuantas in r["motivos"].items():
        print(f"  descartadas por {motivo}: {cuantas}")
    if not ranking:
        return

    print("\n=== RANKING (media de TMDb e IMDb) ===")
    print(f"{'#':>3}  {'Título':<35} {'Año':>4}  {'TMDb':>5} {'IMDb':>5} {'Dif':>5}")
    for n, p in enumerate(ranking, 1):
        print(f"{n:>3}  {p['titulo'][:35]:<35} {p['anyo'] or '':>4}  "
              f"{p['nota_tmdb']:>5} {p['nota_imdb']:>5} {p['dif']:>5}")

    print(f"\n=== DETALLE DE LAS {min(DETALLE, len(ranking))} PRIMERAS ===")
    for n, p in enumerate(ranking[:DETALLE], 1):
        d = enviar(f"DETALLE;{p['tmdb_id']}")
        fa, bso = d.get("filmaffinity"), d.get("banda_sonora")
        print(f"\n{n}. {p['titulo']} ({p['anyo']}) - {', '.join(p['directores']) or 'director desconocido'}")
        print(f"   Géneros: {', '.join(p['generos'])}")
        print(f"   TMDb {p['nota_tmdb']} | IMDb {p['nota_imdb']} | "
              f"Filmaffinity {texto_filmaffinity(fa)}")
        print(f"   Plataformas (España): {', '.join(p['plataformas']) or 'no disponible'}")
        print(f"   Banda sonora: {bso['album'] + ' - ' + bso['artista'] + ' - ' + bso['enlace'] if bso else 'no encontrada'}")


if __name__ == "__main__":
    main()
