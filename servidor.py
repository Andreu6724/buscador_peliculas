"""Servidor TCP: usa las funciones de peliculas.py (sin modificarlas) y responde en JSON.

Protocolo (una petición por conexión, como en L8):
    BUSCAR;modo;texto     modo = titulo | genero | director
                          -> ranking filtrado (hasta 100) + motivos de descarte
    DETALLE;tmdb_id       -> nota de Filmaffinity (scraping) y banda sonora (Spotify)
"""
import json
import threading
import time
from socket import socket, AF_INET, SOCK_STREAM

import peliculas as p          

PUERTO = 10000
CACHE = {}                     
LOCK_FA = threading.Lock()     
CACHE_OMDB = {}                


def buscar_ranking(modo, texto):
    ids, director = p.buscar(modo, texto)
    brutas = []
    for id_tmdb in ids:
        ficha = p.ficha_tmdb(id_tmdb)
        if not ficha:
            continue
        if ficha["imdb_id"]:
            if ficha["imdb_id"] not in CACHE_OMDB:
                CACHE_OMDB[ficha["imdb_id"]] = p.nota_omdb(ficha["imdb_id"])
            o = CACHE_OMDB[ficha["imdb_id"]]
            ficha["nota_imdb"], ficha["votos_imdb"] = o["nota"], o["votos"]
        else:
            ficha["nota_imdb"] = ficha["votos_imdb"] = "N/A"
        brutas.append(ficha)

    ranking, motivos = p.filtrar(brutas, director, texto if modo == "titulo" else None)
    for peli in ranking:
        CACHE[str(peli["tmdb_id"])] = peli
    antes = [{k: b[k] for k in ("titulo", "nota_tmdb", "votos_tmdb", "nota_imdb", "votos_imdb")}
             for b in brutas[:5]]
    return {"ok": True, "total_tmdb": len(ids), "total_brutas": len(brutas),
            "antes": antes, "ranking": ranking, "motivos": dict(motivos)}


def detalle(id_tmdb):
    peli = CACHE.get(id_tmdb)
    if peli is None:
        return {"ok": False, "error": "Película desconocida: haz antes una búsqueda"}
    with LOCK_FA:                  
        fa = p.filmaffinity(peli["titulo"], peli["anyo"])
        time.sleep(1)
    bso = p.banda_sonora(p.token_spotify(), peli["titulo_original"])
    return {"ok": True, "filmaffinity": fa, "banda_sonora": bso}


def procesar(peticion):
    partes = peticion.split(";")
    if partes[0].upper() == "BUSCAR" and len(partes) >= 3 and partes[1] in ("titulo", "genero", "director"):
        return buscar_ranking(partes[1], ";".join(partes[2:]))
    if partes[0].upper() == "DETALLE" and len(partes) == 2:
        return detalle(partes[1])
    return {"ok": False, "error": "Petición no válida"}


def atender_cliente(socket_conexion, direccion):
    try:
        peticion = socket_conexion.recv(4096).decode().rstrip("\r\n")
        print(f"{direccion} -> {peticion}")
        try:
            respuesta = procesar(peticion)
        except Exception as e:
            respuesta = {"ok": False, "error": type(e).__name__}
        socket_conexion.sendall((json.dumps(respuesta, ensure_ascii=False) + "\n").encode())
    finally:
        socket_conexion.close()


def main():
    socket_servidor = socket(AF_INET, SOCK_STREAM)
    socket_servidor.bind(("", PUERTO))
    socket_servidor.listen()
    print(f"Servidor escuchando en el puerto {PUERTO}")
    while True:
        socket_conexion, direccion = socket_servidor.accept()
        threading.Thread(target=atender_cliente, args=(socket_conexion, direccion),
                         daemon=True).start()



if __name__ == "__main__":
    main()
