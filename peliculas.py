import os
import time
import unicodedata
from collections import Counter
from urllib.parse import urljoin
 
import requests
from bs4 import BeautifulSoup
 
try:
    from claves import (TMDB_API_KEY, OMDB_API_KEY,
                        SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET)
except ImportError:
    TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")
    OMDB_API_KEY = os.getenv("OMDB_API_KEY", "")
    SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "")
    SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "")
 
TMDB = "https://api.themoviedb.org/3"
FILMAFFINITY = "https://www.filmaffinity.com/es"
CABECERAS = {"User-Agent": "Mozilla/5.0 (proyecto universitario ATD)",
             "Accept-Language": "es"}
 
MIN_VOTOS = 500     
MAX_PELIS = 100     
DETALLE = 10        
MOSTRAR_FILTRADO = True 
 
 
def pedir(url, **kwargs):
    """GET con control de errores (como en la práctica L1)."""
    try:
        r = requests.get(url, timeout=10, **kwargs)
        r.raise_for_status()
        return r
    except requests.exceptions.RequestException as e:
        print(f"\n  [aviso] fallo consultando {url}: {type(e).__name__}")
        return None
 
 
def tmdb(ruta, **params):
    params.update({"api_key": TMDB_API_KEY, "language": "es-ES"})
    r = pedir(f"{TMDB}/{ruta}", params=params)
    return r.json() if r else None
 
 
def a_numero(valor):
    """Convierte 8.8, '8.8' o '2,500,000' a número. 'N/A' o vacío -> None."""
    try:
        return float(str(valor).replace(",", ""))
    except ValueError:
        return None
 
 
def normalizar(texto):
    """'Spider-Man: Lejos de casa' -> 'spidermanlejosdecasa'.
    Sin tildes, mayúsculas, espacios ni signos, para comparar textos."""
    texto = unicodedata.normalize("NFD", str(texto).lower())
    return "".join(c for c in texto if c.isalnum())
 
 

def id_genero(nombre):
    datos = tmdb("genre/movie/list")
    if not datos:
        return None
    for g in datos["genres"]:
        if nombre.lower() in g["name"].lower():
            return g["id"]
    print("Género no encontrado. Disponibles:",
          ", ".join(g["name"] for g in datos["genres"]))
    return None
 
 
def id_director(nombre):
    datos = tmdb("search/person", query=nombre)
    if not datos or not datos["results"]:
        print("Director no encontrado.")
        return None, None
    persona = datos["results"][0]
    return persona["id"], persona["name"]
 
 
def buscar(modo, texto):
    """Devuelve (lista de ids de TMDb, nombre del director o None)."""
    director = None
    if modo == "titulo":
        ruta, extra = "search/movie", {"query": texto}
    elif modo == "genero":
        gid = id_genero(texto)
        if gid is None:
            return [], None
        ruta, extra = "discover/movie", {"with_genres": gid, "sort_by": "vote_count.desc"}
    else:
        pid, director = id_director(texto)
        if pid is None:
            return [], None
        ruta, extra = "discover/movie", {"with_crew": pid, "sort_by": "vote_count.desc"}
 
    ids = []
    for pagina in range(1, 6):                     # 5 páginas x 20 = 100 películas
        datos = tmdb(ruta, page=pagina, **extra)
        if not datos or not datos["results"]:
            break
        ids += [p["id"] for p in datos["results"]]
        if pagina >= datos.get("total_pages", 1):
            break
    return ids, director
 
 

def ficha_tmdb(id_tmdb):
    d = tmdb(f"movie/{id_tmdb}", append_to_response="external_ids,credits,watch/providers")
    if not d:
        return None
    directores = [c["name"] for c in d.get("credits", {}).get("crew", [])
                  if c.get("job") == "Director"]
    en_espana = d.get("watch/providers", {}).get("results", {}).get("ES", {})
    plataformas = sorted({p["provider_name"] for p in en_espana.get("flatrate", [])})
    return {
        "tmdb_id": id_tmdb,
        "titulo": d.get("title"),
        "titulo_original": d.get("original_title"),
        "anyo": (d.get("release_date") or "")[:4],
        "generos": [g["name"] for g in d.get("genres", [])],
        "directores": directores,
        "nota_tmdb": d.get("vote_average"),
        "votos_tmdb": d.get("vote_count"),
        "imdb_id": d.get("external_ids", {}).get("imdb_id"),
        "plataformas": plataformas,
    }
 
 

def nota_omdb(imdb_id):
    r = pedir("https://www.omdbapi.com/", params={"apikey": OMDB_API_KEY, "i": imdb_id})
    datos = r.json() if r else {}
    if datos.get("Response") == "True":
        return {"nota": datos.get("imdbRating"), "votos": datos.get("imdbVotes")}
    return {"nota": "N/A", "votos": "N/A"}
 
 

def filtrar(brutas, director=None, titulo=None):
    """Limpia, descarta datos no válidos y ordena. Devuelve (ranking, motivos de descarte)."""
    motivos = Counter()
    vistos = set()
    limpias = []
    for p in brutas:
        if titulo and normalizar(titulo) not in normalizar(p["titulo"]) \
                and normalizar(titulo) not in normalizar(p["titulo_original"]):
            motivos["no coincide con el título buscado"] += 1
            continue
        if director and director.lower() not in [d.lower() for d in p["directores"]]:
            motivos["no es del director buscado"] += 1
            continue
        if not p["imdb_id"]:
            motivos["sin imdb_id"] += 1
            continue
        if p["imdb_id"] in vistos:
            motivos["duplicada"] += 1
            continue
        vistos.add(p["imdb_id"])
 
        t, i = a_numero(p["nota_tmdb"]), a_numero(p["nota_imdb"])
        vt, vi = a_numero(p["votos_tmdb"]), a_numero(p["votos_imdb"])
        if not t or not i:
            motivos["sin valoración (N/A o 0)"] += 1
            continue
        if (vt or 0) < MIN_VOTOS or (vi or 0) < MIN_VOTOS:
            motivos[f"menos de {MIN_VOTOS} votos"] += 1
            continue
 
        limpias.append({**p,
                        "nota_tmdb": round(t, 1), "nota_imdb": i,
                        "votos_tmdb": int(vt), "votos_imdb": int(vi),
                        "anyo": int(p["anyo"]) if p["anyo"].isdigit() else None,
                        "media": round((t + i) / 2, 2),
                        "dif": round(abs(t - i), 2)})
    limpias.sort(key=lambda p: p["media"], reverse=True)
    return limpias[:MAX_PELIS], motivos
 
 

def token_spotify():
    if not SPOTIFY_CLIENT_ID or not SPOTIFY_CLIENT_SECRET:
        return None
    try:
        r = requests.post("https://accounts.spotify.com/api/token",
                          data={"grant_type": "client_credentials"},
                          auth=(SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET), timeout=10)
        r.raise_for_status()
        return r.json()["access_token"]
    except (requests.exceptions.RequestException, KeyError) as e:
        print(f"  [aviso] no se pudo autenticar en Spotify: {type(e).__name__}")
        return None
 
 
def banda_sonora(token, titulo_original):
    if not token:
        return None
    r = pedir("https://api.spotify.com/v1/search",
              headers={"Authorization": f"Bearer {token}"},
              params={"q": f"{titulo_original} soundtrack", "type": "album", "limit": 10})
    if not r:
        return None
    palabras = ("soundtrack", "score", "motion picture", "banda sonora")
    for album in r.json()["albums"]["items"]:
        nombre = album["name"].lower()
        # Filtro: el álbum debe contener el título y parecer una banda sonora
        if titulo_original.lower() in nombre and any(w in nombre for w in palabras):
            return {"album": album["name"],
                    "artista": album["artists"][0]["name"],
                    "enlace": album["external_urls"]["spotify"]}
    return None
 

def filmaffinity(titulo, anyo):
    r = pedir(f"{FILMAFFINITY}/search.php",
              params={"stext": titulo, "stype": "title"}, headers=CABECERAS)
    if r is None:
        return None
    sopa = BeautifulSoup(r.text, "html.parser")
 
    # Si hay varios resultados, nos quedamos con el primero y entramos en su ficha
    if sopa.find(id="movie-rat-avg") is None:
        enlace = sopa.select_one(".mc-title a")
        if enlace is None:
            return None
        time.sleep(1)                               # pausa de cortesía con el servidor
        r = pedir(urljoin(FILMAFFINITY + "/", enlace["href"]), headers=CABECERAS)
        if r is None:
            return None
        sopa = BeautifulSoup(r.text, "html.parser")
 
    nota = sopa.find(id="movie-rat-avg")
    if nota is None:
        return None
    valor = nota.get("content") or nota.get_text(strip=True).replace(",", ".")
    votos = sopa.find(itemprop="ratingCount")
    info = sopa.find("dl", class_="movie-info")
    # Comprobación de correspondencia: el año de TMDb (+-1) debe aparecer en la ficha
    anios = {str(anyo + d) for d in (-1, 0, 1)} if anyo else set()
    texto_info = info.get_text() if info else ""
    return {"nota": valor,
            "votos": votos.get("content") if votos else "N/A",
            "url": r.url,
            "anyo_ok": any(a in texto_info for a in anios)}


def texto_filmaffinity(fa):
    """Texto a mostrar: la nota solo si la película encontrada coincide en año."""
    if not fa:
        return "no disponible"
    if fa["anyo_ok"]:
        return fa["nota"]
    return "no verificada (el año no coincide, puede ser otra película)"
 
 

def main():
    if not TMDB_API_KEY or not OMDB_API_KEY:
        print("Faltan las claves de TMDb y OMDb. Copia claves_ejemplo.py como claves.py y rellénalo.")
        return
 
    print("Buscar por:  1) título   2) género   3) director")
    modo = {"1": "titulo", "2": "genero", "3": "director"}.get(input("Opción: ").strip())
    if modo is None:
        print("Opción no válida.")
        return
    texto = input("Texto a buscar: ").strip()
 
    
    ids, director = buscar(modo, texto)
    if not ids:
        print("No se han encontrado películas.")
        return
    print(f"\nTMDb devuelve {len(ids)} películas. Consultando fichas y notas de IMDb...")
 
    
    brutas = []
    for n, id_tmdb in enumerate(ids, 1):
        p = ficha_tmdb(id_tmdb)
        if not p:
            continue
        if p["imdb_id"]:
            o = nota_omdb(p["imdb_id"])
            p["nota_imdb"], p["votos_imdb"] = o["nota"], o["votos"]
        else:
            p["nota_imdb"] = p["votos_imdb"] = "N/A"
        brutas.append(p)
        print(f"\r  {n}/{len(ids)}", end="", flush=True)
 
    
    if MOSTRAR_FILTRADO:
        print("\n\n=== ANTES DEL FILTRADO (5 primeros registros, tal como llegan) ===")
        for p in brutas[:5]:
            print(f"  {p['titulo']}: TMDb={p['nota_tmdb']!r} ({p['votos_tmdb']!r} votos) | "
                  f"IMDb={p['nota_imdb']!r} ({p['votos_imdb']!r} votos)")
    ranking, motivos = filtrar(brutas, director, texto if modo == "titulo" else None)
    if MOSTRAR_FILTRADO:
        print(f"\n=== DESPUÉS DEL FILTRADO: {len(brutas)} -> {len(ranking)} películas ===")
        for motivo, cuantas in motivos.items():
            print(f"  descartadas por {motivo}: {cuantas}")
    if not ranking:
        print("No queda ninguna película tras el filtrado.")
        return
 
    
    print("\n=== RANKING (media de TMDb e IMDb) ===")
    print(f"{'#':>3}  {'Título':<35} {'Año':>4}  {'TMDb':>5} {'IMDb':>5} {'Dif':>5}")
    for n, p in enumerate(ranking, 1):
        print(f"{n:>3}  {p['titulo'][:35]:<35} {p['anyo'] or '':>4}  "
              f"{p['nota_tmdb']:>5} {p['nota_imdb']:>5} {p['dif']:>5}")
 
    
    print(f"\n=== DETALLE DE LAS {min(DETALLE, len(ranking))} PRIMERAS ===")
    token = token_spotify()
    for n, p in enumerate(ranking[:DETALLE], 1):
        fa = filmaffinity(p["titulo"], p["anyo"])
        bso = banda_sonora(token, p["titulo_original"])
        print(f"\n{n}. {p['titulo']} ({p['anyo']}) - {', '.join(p['directores']) or 'director desconocido'}")
        print(f"   Géneros: {', '.join(p['generos'])}")
        print(f"   TMDb {p['nota_tmdb']} | IMDb {p['nota_imdb']} | "
              f"Filmaffinity {texto_filmaffinity(fa)}")
        print(f"   Plataformas (España): {', '.join(p['plataformas']) or 'no disponible'}")
        if bso:
            print(f"   Banda sonora: {bso['album']} - {bso['artista']} - {bso['enlace']}")
        else:
            print("   Banda sonora: no encontrada")
        time.sleep(1)
 
    print("\nDatos de plataformas: JustWatch (vía TMDb).")
 
 
if __name__ == "__main__":
    main()